"""Shared engine helpers: opening, limit enforcement, metadata copy."""
from __future__ import annotations

import io
import os
import re
import secrets
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import pikepdf
import pikepdf.codec  # noqa: F401  registers the "pdfdoc" codec

from ..config import Settings
from ..errors import PdfUserError

# Pools of threads that libraries start on import (OpenBLAS and OpenMP, through NumPy
# when it is installed, as the optional scan extra does) would let a worker spend its
# CPU-time limit several times faster than the clock, and be killed for it.
_ONE_THREAD = {name: "1" for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                      "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
                                      "NUMEXPR_NUM_THREADS")}


def worker_env() -> dict[str, str]:
    """The environment for Paperboy's worker processes: this one, single-threaded."""
    return {**os.environ, **_ONE_THREAD}


def open_with_password(source: str | io.BytesIO, password: str | None) -> pikepdf.Pdf:
    """``pikepdf.open`` that also accepts non-ASCII passwords for RC4/AES-128 files.

    Revisions 2-4 store passwords in PDFDocEncoding, but pikepdf sends a str as
    UTF-8, which only matches AES-256 (revision 6). On a mismatch, retry with the
    PDFDocEncoding bytes. Raises pikepdf.PasswordError if neither form opens it.
    """
    try:
        return _with_size(pikepdf.open(source, password=password or ""))
    except pikepdf.PasswordError:
        if not password or password.isascii():
            raise
        try:
            legacy = password.encode("pdfdoc")
        except UnicodeEncodeError:  # not expressible in PDFDocEncoding at all
            raise pikepdf.PasswordError("invalid password") from None
        if isinstance(source, io.BytesIO):
            source.seek(0)
        pdf = pikepdf.open(source, password=legacy)
        if pdf.encryption.R >= 5:  # AES-256 uses UTF-8; don't accept a mis-encoded alias
            pdf.close()
            raise pikepdf.PasswordError("invalid password") from None
        return _with_size(pdf)


def _with_size(pdf: pikepdf.Pdf) -> pikepdf.Pdf:
    """Give a trailer without /Size one, so saving writes a valid file.

    qpdf rebuilds a damaged file whose trailer was lost, but the trailer it makes has no
    /Size, and qpdf 12 then saves it without one: the copy is damaged too. With any
    /Size present, the writer puts in the right value."""
    if "/Size" not in pdf.trailer:
        pdf.trailer.Size = 0
    return pdf


# A badly damaged file can produce thousands of warnings; the first ones say enough.
MAX_PROBLEMS = 100
# What qpdf has warned about each document open_pdf has open, by id(): qpdf hands its
# warnings over only once, and more than one part of a call asks.
_WARNED: dict[int, list[str]] = {}
# Those of them that open_pdf has open which qpdf repaired opening (reading the file's
# index and page tree): not just a stream it later found damaged.
_REPAIRED: set[int] = set()


def warnings_of(pdf: pikepdf.Pdf) -> list[str]:
    """Every warning qpdf has given about *pdf* (what it repaired, reading it), however
    often this is asked while open_pdf has it open (once otherwise)."""
    new = [str(w) for w in pdf.get_warnings()]
    if id(pdf) not in _WARNED:
        return new
    _WARNED[id(pdf)] += new
    return list(_WARNED[id(pdf)])


def pdf_problems(pdf: pikepdf.Pdf) -> list[str]:
    """What qpdf found wrong reading an open document: the warnings it gave while
    opening it (qpdf silently rebuilds a damaged index, say) and its syntax check.
    At most MAX_PROBLEMS, each cut to 500 characters."""
    check = getattr(pdf, "check_pdf_syntax", None) or pdf.check  # renamed in pikepdf 9
    found = [*warnings_of(pdf), *(str(problem) for problem in check())]
    return [problem[:500] for problem in found[:MAX_PROBLEMS]]


def problems_reading(path: Path, password: str | None) -> list[str]:
    """pdf_problems for a file just written; one that won't open is a problem too."""
    try:
        with open_with_password(str(path), password) as pdf:
            return pdf_problems(pdf)
    except pikepdf.PdfError as exc:
        return [str(exc)]


def require_copy_permission(pdf: pikepdf.Pdf, action: str) -> None:
    """Refuse *action* (getting content out) when the PDF forbids copying.

    Only the owner password lifts that restriction; the user ("open") password,
    or no password for an owner-only file, is not enough.
    """
    if pdf.is_encrypted and not pdf.owner_password_matched and not pdf.allow.extract:
        raise PdfUserError(
            f"This PDF does not allow copying its content; {action} needs its owner password"
        )


@contextmanager
def open_pdf(path: Path | bytes, settings: Settings, password: str | None = None):
    """Open a PDF (a path, or its bytes) with pikepdf, enforcing the page-count cap.

    Raises PdfUserError for a missing/incorrect password or an oversized document.
    """
    source = io.BytesIO(path) if isinstance(path, bytes) else str(path)
    try:
        pdf = open_with_password(source, password)
    except pikepdf.PasswordError:
        if password:
            raise PdfUserError("Incorrect password") from None
        raise PdfUserError("This PDF is password protected; supply its password") from None
    except pikepdf.PdfError as exc:
        # qpdf names an in-memory file by its Python repr, a memory address; drop it.
        detail = re.sub(r"^stream <_io\.BytesIO object at 0x[0-9a-fA-F]+>:?\s*", "",
                        str(exc))
        raise PdfUserError(f"Could not open PDF: {detail}") from exc
    _WARNED[id(pdf)] = []
    try:
        n = len(pdf.pages)
        if warnings_of(pdf):   # opening and reading the page tree: kept for whoever asks
            _REPAIRED.add(id(pdf))
        if n > settings.max_pages:
            raise PdfUserError(
                f"Document has {n} pages, over the {settings.max_pages} page limit"
            )
        yield pdf
    finally:
        _WARNED.pop(id(pdf), None)
        _REPAIRED.discard(id(pdf))
        pdf.close()


@dataclass(frozen=True)
class Protection:
    """How an output derived from protected input(s) is protected."""

    encryption: pikepdf.Encryption | bool = False
    user_password_changed: bool = False

    def report(self, result: dict) -> dict:
        """Add what the caller needs to know about the output's protection.

        All three flags are always present (see :mod:`paperboy.results`).
        """
        encrypted = bool(self.encryption)
        result["password_protected"] = encrypted and bool(self.encryption.user)
        # Opens without a password, but keeps its restrictions.
        result["permissions_restricted"] = encrypted and not self.encryption.user
        result["user_password_changed"] = self.user_password_changed
        return result


def repaired(pdf: pikepdf.Pdf) -> bool:
    """Whether qpdf repaired the document open_pdf has open, reading its index and page
    tree."""
    return id(pdf) in _REPAIRED


def inherit_protection(src: pikepdf.Pdf, password: str | None) -> Protection:
    """Protection for an output derived from *src*.

    Outputs of a protected input stay protected (AES-256, same user password and
    permissions); only decrypt_pdf removes protection. Decided from the open
    document alone, never by reopening its file.
    """
    if not src.is_encrypted:
        return Protection()
    if not src.owner_password_matched:
        # The owner password is unknown; a random one keeps the permissions enforceable.
        user, owner, changed = password or "", secrets.token_urlsafe(32), False
    else:  # opened with the owner password: keep it, so it still lifts the restrictions
        owner = password or ""
        known = KNOWN_USER_PASSWORD.get()
        if src.user_password_matched:  # the same password opens and owns it
            user, changed = password or "", False
        elif src.encryption.R <= 4:  # qpdf recovers the user password, in PDFDocEncoding
            user, changed = src.encryption.user_password.decode("pdfdoc"), False
        elif known is not None:  # a pipeline recovered it from the file it started with
            user, changed = known, False
        else:  # AES-256 cannot be recovered: never fall back to "opens without a password"
            user, changed = password or secrets.token_urlsafe(32), True
    return Protection(pikepdf.Encryption(user=user, owner=owner, R=6, allow=src.allow), changed)


# The user password of the document a run_pipeline started from, when known. Each step
# writes AES-256, from which the user password can't be recovered, so later steps opened
# with the owner password need it to keep the original user password.
KNOWN_USER_PASSWORD: ContextVar[str | None] = ContextVar("known_user_password",
                                                         default=None)


def known_user_password(pdf: pikepdf.Pdf, password: str | None) -> str | None:
    """The user password of an open document, if it can be told: the password given if
    it opens the document as a user, or the one qpdf recovers from RC4/AES-128."""
    if not pdf.is_encrypted:
        return None
    if pdf.user_password_matched:
        return password or ""
    if pdf.owner_password_matched and pdf.encryption.R <= 4:
        return pdf.encryption.user_password.decode("pdfdoc")
    return None


def combine_protections(protections: list[Protection]) -> Protection:
    """Protection for a merge: the strictest of its protected inputs.

    Inputs that need different passwords are refused rather than letting one
    input's password (or none) open another input's pages.
    """
    encrypted = [p.encryption for p in protections if p.encryption]
    if not encrypted:
        return Protection()
    users = {e.user for e in encrypted if e.user}
    if len(users) > 1:
        raise PdfUserError(
            "The encrypted inputs have different passwords; decrypt them, or re-encrypt them "
            "with the same password, before merging"
        )
    owners = {e.owner for e in encrypted}
    allow = pikepdf.Permissions(**{
        field: all(getattr(e.allow, field) for e in encrypted)
        for field in pikepdf.Permissions._fields
    })
    return Protection(
        pikepdf.Encryption(
            user=users.pop() if users else "",
            owner=owners.pop() if len(owners) == 1 else secrets.token_urlsafe(32),
            R=6, allow=allow,
        ),
        any(p.user_password_changed for p in protections),
    )


def signature_state(pdf: pikepdf.Pdf) -> tuple[bool, bool]:
    """(digitally signed, has Adobe Reader usage rights).

    Any signature dictionary counts, wherever it is in the file, as does a
    certification (DocMDP) entry. Usage rights (UR3) are a signature too, but one
    that only grants Reader features; callers drop it rather than refuse.
    """
    perms = pdf.Root.get("/Perms")
    perms = perms if isinstance(perms, pikepdf.Dictionary) else None
    ur3 = perms.get("/UR3") if perms is not None else None
    ur3_id = ur3.objgen if isinstance(ur3, pikepdf.Dictionary) and ur3.is_indirect else None
    signed = perms is not None and "/DocMDP" in perms or _signed_field(pdf)
    for obj in pdf.objects:
        if isinstance(obj, pikepdf.Dictionary) and "/ByteRange" in obj and obj.objgen != ur3_id:
            signed = True
            break
    return signed, ur3 is not None


def _signed_field(pdf: pikepdf.Pdf) -> bool:
    """A signature field with a value, even one stored inline (not as its own object)."""
    acro = pdf.Root.get("/AcroForm")
    fields = acro.get("/Fields") if isinstance(acro, pikepdf.Dictionary) else None
    stack = list(fields) if isinstance(fields, pikepdf.Array) else []
    seen: set[tuple[int, int]] = set()
    while stack and len(seen) < 100_000:
        field = stack.pop()
        if not isinstance(field, pikepdf.Dictionary):
            continue
        if field.is_indirect:
            if field.objgen in seen:
                continue
            seen.add(field.objgen)
        if field.get("/FT") == pikepdf.Name.Sig and isinstance(field.get("/V"),
                                                               pikepdf.Dictionary):
            return True
        kids = field.get("/Kids")
        if isinstance(kids, pikepdf.Array):
            stack.extend(kids)
    return False


def _restricted(pdf: pikepdf.Pdf) -> bool:
    """Opened without the owner password, so the file's permissions apply."""
    return pdf.is_encrypted and not pdf.owner_password_matched


def restrictions(pdf: pikepdf.Pdf) -> list[str]:
    """What the PDF's permissions stop the tools doing, in words, as the require_*
    checks below refuse it: nothing once it's opened with the owner password."""
    if not _restricted(pdf):
        return []
    allow = pdf.allow
    out = []
    if not allow.modify_other:
        out.append("changes to its pages")
    if not allow.extract:
        out.append("copying its text")
    if not allow.modify_assembly:
        out.append("adding, removing, reordering or rotating pages")
    if not allow.modify_annotation:
        out.append("changes to its comments and links")
    if not (allow.modify_form or allow.modify_annotation):
        out.append("filling in its form")
    return out


def require_modify_permission(pdf: pikepdf.Pdf, action: str = "changing its pages") -> None:
    """Refuse changing the document (page content, document information) when the PDF
    forbids it, unless opened as owner."""
    if _restricted(pdf) and not pdf.allow.modify_other:
        raise PdfUserError(f"This PDF does not allow {action}; that needs its owner password")


def require_assembly_permission(pdf: pikepdf.Pdf, action: str) -> None:
    """Refuse adding, removing, reordering or rotating pages ("document assembly") when
    the PDF forbids it, unless opened as owner."""
    if _restricted(pdf) and not pdf.allow.modify_assembly:
        raise PdfUserError(f"This PDF does not allow {action}; that needs its owner password")


def require_annotation_permission(pdf: pikepdf.Pdf, action: str) -> None:
    """Refuse adding, changing or removing annotations (comments, links, form fields)
    when the PDF forbids it, unless opened as owner."""
    if _restricted(pdf) and not pdf.allow.modify_annotation:
        raise PdfUserError(f"This PDF does not allow {action}; that needs its owner password")


def require_no_restrictions(pdf: pikepdf.Pdf, action: str) -> None:
    """Refuse *action*, which leaves the output without the file's restrictions (or
    lets them be replaced), unless opened as owner or the file restricts nothing."""
    # PDF 2.0 tells readers to ignore the accessibility bit, so it restricts nothing.
    if _restricted(pdf) and not all(pdf.allow._replace(accessibility=True)):
        raise PdfUserError(f"This PDF restricts what can be done with it; {action} needs "
                           "its owner password")


def refuse_signed(pdf: pikepdf.Pdf, action: str) -> bool:
    """Refuse changing a digitally signed PDF, which would invalidate the signature.
    Returns whether it has Reader usage rights, which the caller drops: they break
    once the file changes."""
    signed, usage_rights = signature_state(pdf)
    if signed:
        raise PdfUserError(f"This PDF is digitally signed; {action} would invalidate the "
                           "signature")
    return usage_rights


MAX_SIGNATURE_SCAN = 1_000_000  # dictionaries and arrays checked for copied signatures


def _is_signature(value) -> bool:
    return isinstance(value, pikepdf.Dictionary) and (
        "/ByteRange" in value or value.get("/Type") == pikepdf.Name.Sig)


def _field_type(d: pikepdf.Dictionary):
    """A field's type, its own or inherited from its parents."""
    for _ in range(32):
        if "/FT" in d:
            return d.FT
        d = d.get("/Parent")
        if not isinstance(d, pikepdf.Dictionary):
            return None
    return None


def _direct_container(value) -> bool:
    return isinstance(value, (pikepdf.Dictionary, pikepdf.Array)) and not value.is_indirect


def drop_copied_signatures(pdf: pikepdf.Pdf) -> None:
    """Remove the signatures that came along with copied pages: a new document made
    from a signed PDF's pages isn't signed, and the old signature (with the signer's
    certificate) would only show as broken. Signature fields lose their value and
    their signed appearance, and every other reference to a signature goes too."""
    containers, stack = [], list(pdf.objects)
    while stack:  # the direct ones inside objects too
        if len(containers) >= MAX_SIGNATURE_SCAN:
            raise PdfUserError("The pages hold too many objects to make sure no digital "
                               "signature comes along; nothing was written")
        obj = stack.pop()
        if isinstance(obj, pikepdf.Dictionary):
            containers.append(obj)
            stack.extend(v for _, v in obj.items() if _direct_container(v))
        elif isinstance(obj, pikepdf.Array):
            containers.append(obj)
            stack.extend(v for v in obj if _direct_container(v))
    for c in containers:
        if isinstance(c, pikepdf.Array):
            for i in reversed(range(len(c))):
                if _is_signature(c[i]):
                    del c[i]
            continue
        if "/V" in c and _field_type(c) == pikepdf.Name.Sig:
            for key in ("/Lock", "/SV"):
                if key in c:
                    del c[key]
            kids = c.get("/Kids")
            for widget in [c, *(kids if isinstance(kids, pikepdf.Array) else [])]:
                if isinstance(widget, pikepdf.Dictionary) and "/AP" in widget:
                    del widget["/AP"]  # it shows the signer's name and the date
            del c["/V"]
        for key in [k for k, v in c.items() if _is_signature(v)]:
            del c[key]


def has_annotations(pdf: pikepdf.Pdf, pages=None) -> bool:
    """Whether any of *pages* (indexes; all by default) lists an annotation."""
    for i in range(len(pdf.pages)) if pages is None else pages:
        annots = pdf.pages[i].obj.get("/Annots")
        if isinstance(annots, pikepdf.Array) and len(annots):
            return True
    return False


def is_encrypted(path: Path) -> bool:
    """True if the PDF is encrypted, without needing its password."""
    try:
        with pikepdf.open(str(path)) as pdf:
            return pdf.is_encrypted
    except pikepdf.PasswordError:
        return True  # needs a user password to open, so it is encrypted


# The document info entries a freshly built PDF inherits.
_INFO_KEYS = ("/Title", "/Author", "/Subject", "/Keywords", "/Creator", "/Producer",
              "/CreationDate", "/ModDate", "/Trapped")


def copy_docinfo(src: pikepdf.Pdf, dst: pikepdf.Pdf) -> None:
    """Carry basic document info to a freshly built PDF: the XMP metadata, and the
    classic Info dictionary entries, which many PDFs use exclusively.

    Best-effort: never fail an operation over metadata."""
    info = src.trailer.get("/Info")  # not src.docinfo, which creates one if missing
    try:
        if isinstance(src.Root.get("/Metadata"), pikepdf.Stream):
            with dst.open_metadata(set_pikepdf_as_editor=False) as dst_meta, \
                    src.open_metadata(set_pikepdf_as_editor=False,
                                      update_docinfo=False) as src_meta:
                for key in src_meta:
                    dst_meta[key] = src_meta[key]
    except Exception:  # noqa: BLE001 - unreadable XMP must not stop the rest
        pass
    if not isinstance(info, pikepdf.Dictionary):
        return
    try:
        for key in _INFO_KEYS:
            value = info.get(key)
            if key in dst.docinfo:  # already set from the XMP
                continue
            if isinstance(value, pikepdf.String):
                dst.docinfo[key] = pikepdf.String(bytes(value))
            elif isinstance(value, pikepdf.Name):
                dst.docinfo[key] = pikepdf.Name(str(value))
    except Exception:  # noqa: BLE001
        pass


def run_qpdf(
    settings: Settings, args: list[str], password: str | None = None, timeout: int = 120
) -> subprocess.CompletedProcess:
    """Run the qpdf CLI and return the completed process.

    The password is sent on stdin (``--password-file=-``), never in argv, so
    other local users cannot read it from the process list. A timeout becomes a
    PdfUserError rather than an internal crash. Output is decoded from bytes:
    text mode would turn a "\r" into a line break and fail on non-UTF-8 output.
    """
    if password and ("\n" in password or "\r" in password):
        # qpdf reads only the first line of the password file and ignores the rest.
        raise PdfUserError("Passwords containing a line break are not supported here")
    cmd = [settings.qpdf_path]
    if password:
        cmd.append("--password-file=-")
    cmd += args
    try:
        proc = subprocess.run(cmd, input=(password or "").encode("utf-8"),
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise PdfUserError(f"qpdf timed out after {timeout}s") from exc
    return subprocess.CompletedProcess(
        proc.args, proc.returncode,
        proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace"),
    )
