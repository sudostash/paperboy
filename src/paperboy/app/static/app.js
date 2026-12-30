/* Paperboy's app page: the menu of tools, a form for each built from the catalog Python
   sends (catalog.py), and the result of a run. Everything it shows is set as text, never
   as HTML. Python is reached through window.pywebview.api (api.py). */
"use strict";

(function () {
  const POPULAR = ["batch_process", "images_to_pdf", "merge_pdfs", "split_pdf", "optimize_pdf",
                   "rotate_pages", "convert_to_pdf", "redact_pdf", "encrypt_pdf",
                   "ocr_pdf"];
  const METADATA = [["title", "Title"], ["author", "Author"], ["subject", "Subject"],
                    ["keywords", "Keywords"], ["creator", "Created with"],
                    ["producer", "Made by"]];
  const LONG_TEXT = 280;          // characters from which a text result gets its own box
  const MAX_TABLE_ROWS = 300;
  const MAX_LIST = 30;
  // What a saved workflow keeps besides its steps (Python's saved.OPTIONS).
  const SAVED_OPTIONS = ["folder", "recursive", "output_dir", "stop_on_error", "overwrite", "name_pattern"];
  const STOPPING = "Stopping after this step…";
  const WATCH_EVERY_MS = 2000;     // how often watched folders are asked what's new
  const PROGRESS_EVERY_MS = 700;  // how often a running workflow is asked how far it's got

  let api = null;
  let catalog = null;
  let current = null;             // the screen showing: {screen, widgets, ...}
  let viewing = null;             // a page that isn't a tool's, when one shows: "saved"
  let dropTarget = null;          // the field a file is being dragged over
  let uid = 0;

  // --- small helpers ---------------------------------------------------------------------

  function h(tag, attrs, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, v);
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }
  const id = (base) => `${base}-${++uid}`;
  const basename = (p) => String(p).split(/[\\/]/).pop();
  const dirname = (p) => {
    const s = String(p);
    const i = Math.max(s.lastIndexOf("/"), s.lastIndexOf("\\"));
    return i > 0 ? s.slice(0, i) : s;
  };
  const sep = (p) => (String(p).includes("\\") && !String(p).includes("/") ? "\\" : "/");
  const humanize = (key) => {
    const s = String(key).replace(/_/g, " ");
    return s.charAt(0).toUpperCase() + s.slice(1);
  };
  function size(bytes) {
    if (bytes < 1024) return `${bytes} bytes`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }
  function accepts(field, path) {
    if (!field.accept) return true;
    const p = String(path).toLowerCase();
    return field.accept.extensions.some((e) => p.endsWith(e));
  }

  // --- the menu -----------------------------------------------------------------------

  function renderMenu(filter) {
    const menu = document.getElementById("menu");
    menu.replaceChildren();
    const words = (filter || "").toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const group of catalog.groups) {
      const screens = catalog.screens.filter((s) => s.group === group).filter((s) => {
        const hay = `${s.title} ${s.summary} ${s.keywords} ${s.tool}`.toLowerCase();
        return words.every((w) => hay.includes(w));
      });
      if (!screens.length) continue;
      menu.append(h("h2", { text: group }));
      for (const s of screens) {
        menu.append(h("button", {
          type: "button", "data-tool": s.tool, text: s.title,
          "aria-current": current && current.screen.tool === s.tool ? "page" : null,
          onclick: () => show(s.tool),
        }));
        shown++;
      }
    }
    // Saved workflows aren't a tool, so they have a place of their own under Workflows.
    if (words.every((w) => "my saved workflows run again".includes(w))) {
      const first = menu.querySelector("button[data-tool=batch_process]");
      const mine = h("button", { type: "button", "data-view": "saved", text: menuName(),
                                 "aria-current": viewing === "saved" ? "page" : null, onclick: showSaved });
      if (first) first.after(mine);
      else menu.append(h("h2", { text: "Workflows" }), mine);
      shown++;
    }
    if (!shown) menu.append(h("p", { class: "empty", text: "No tool matches." }));
  }

  function welcome() {
    current = null;
    viewing = null;
    leaveUpdate();
    renderMenu(document.getElementById("search").value);
    const tiles = POPULAR.map((t) => catalog.screens.find((s) => s.tool === t))
      .filter(Boolean)
      .map((s) => h("button", { type: "button", onclick: () => show(s.tool) },
                    h("strong", { text: s.title }), h("span", { text: s.summary })));
    document.getElementById("screen").replaceChildren(
      h("div", { class: "welcome" },
        h("h1", { text: "What would you like to do?" }),
        h("p", { text: "Choose a tool on the left, or one of these. Your files stay on " +
                       "this computer, and the originals are never changed: every tool " +
                       "saves a new file." }),
        h("div", { class: "tiles" }, tiles)));
  }

  // --- fields ---------------------------------------------------------------------------
  // Each widget is {field, el, get() -> value | undefined, error(msg), and optionally
  // files() (the paths it holds), add(paths) (it takes dropped files), changed(fn)}.

  function fieldShell(field, control, forId) {
    const label = field.kind === "toggle" ? null
      : h(forId ? "label" : "div", { class: `label${field.required ? " required" : ""}`,
                                     for: forId, text: field.label });
    const err = h("div", { class: "error", role: "alert", id: id("error"), hidden: true });
    const help = field.help && field.kind !== "toggle"
      ? h("div", { class: "help", id: id("help"), text: field.help }) : null;
    const el = h("div", { class: "field", "data-field": field.name }, label, control, help, err);
    // The input says what its help and its error are, for screen readers.
    const input = forId ? control.querySelector(`#${forId}`) || control : null;
    if (input) input.setAttribute("aria-describedby", [help && help.id, err.id].filter(Boolean).join(" "));
    return {
      el,
      error(msg) {
        err.hidden = !msg;
        err.textContent = msg || "";
        if (input) input.toggleAttribute("aria-invalid", !!msg);
      },
    };
  }

  function listeners() {
    const fns = [];
    return { on: (fn) => fns.push(fn), fire: (...a) => fns.forEach((fn) => fn(...a)) };
  }

  function fileCard(info, field, extra) {
    const thumb = h("div", { class: "thumb", "aria-hidden": "true",
                             text: info.kind === "pdf" ? "PDF" : "" });
    const details = [];
    if (info.error) details.push(info.error);
    else {
      if (info.pages !== null && info.pages !== undefined)
        details.push(`${info.pages} page${info.pages === 1 ? "" : "s"}`);
      details.push(size(info.size));
      if (info.encrypted) details.push(info.pages === null
        ? "locked: type its password below" : "password protected");
    }
    const card = h("li", { class: "file" }, extra.before || null, thumb,
      h("div", { class: "meta" },
        h("div", { class: "name", title: info.path, text: info.name || basename(info.path) }),
        h("div", { class: `detail${info.error ? " bad" : ""}`, text: details.join(" · ") }),
        restrictedNote(info)),
      extra.after || null);
    if (!info.error && !info.pending) loadThumb(thumb, info, null);
    return card;
  }

  // What a PDF's permissions stop the tools doing (file_info's "restrictions"), said as
  // soon as it's chosen, with the ways round it, rather than when a tool refuses it.
  function restrictedNote(info) {
    const r = info.restrictions;
    if (info.error || !Array.isArray(r) || !r.length) return null;
    const list = r.length === 1 ? r[0] : `${r.slice(0, -1).join(", ")} or ${r[r.length - 1]}`;
    return h("div", { class: "restricted", role: "note" },
      h("strong", { text: "This PDF is restricted. " }),
      `Whoever made it doesn't allow ${list}, so tools that do that will refuse it. ` +
      "If you know its owner password, type it in the password box. If it's your own " +
      "document (a statement, say), open it in Preview, choose File → Print, then PDF → " +
      "Save as PDF, and use that copy.");
  }

  // Previews are made a few at a time, and each once: a list redrawn reuses them.
  const THUMBS_AT_ONCE = 3;
  const thumbQueue = [];
  let thumbsRunning = 0;

  function loadThumb(box, info, password) {
    const show = (url) => { if (url) box.replaceChildren(h("img", { src: url, alt: "" })); };
    if (info.thumb && !password) { show(info.thumb); return; }
    thumbQueue.push(() => api.thumbnail(info.path, password).then((url) => {
      if (url) info.thumb = url;
      show(url);
    }).catch(() => {}));
    pumpThumbs();
  }

  function pumpThumbs() {
    while (thumbsRunning < THUMBS_AT_ONCE && thumbQueue.length) {
      thumbsRunning++;
      thumbQueue.shift()().finally(() => { thumbsRunning--; pumpThumbs(); });
    }
  }

  function fileWidget(field) {
    const inputId = id("file");
    const changes = listeners();
    let info = null;
    const zone = h("div", { class: "drop", "data-drop": field.name });
    const shell = fieldShell(field, zone, null);
    function render() {
      if (!info) {
        zone.replaceChildren(
          h("div", { text: `Drop ${field.accept ? field.accept.one : "a file"} here` }),
          h("button", { type: "button", class: "btn", id: inputId,
                        onclick: choose, text: "Choose…" }));
        return;
      }
      const card = fileCard(info, field, {
        after: h("div", { class: "row" },
          h("button", { type: "button", class: "btn small", onclick: choose, text: "Change…" }),
          h("button", { type: "button", class: "icon-btn", "aria-label": `Remove ${info.name}`,
                        title: "Remove", onclick: () => set(null), text: "✕" })),
      });
      zone.replaceChildren(h("ul", { class: "files" }, card));
    }
    async function set(path) {
      shell.error(null);
      if (!path) { info = null; render(); changes.fire(); return; }
      if (!accepts(field, path)) {
        shell.error(`Choose ${field.accept.one} (${field.accept.extensions.join(", ")})`);
        return;
      }
      const reading = { path, name: basename(path), size: 0, pages: null, kind: "", pending: true };
      info = reading;
      render();
      changes.fire();                 // what was read from the last file no longer holds
      const got = await api.file_info(path);
      if (info !== reading) return;   // another file was chosen meanwhile
      info = got.error ? { path, name: basename(path), error: got.error } : got;
      render();
      changes.fire();
    }
    async function choose() {
      const paths = await api.choose_files(acceptKey(field), false).catch(() => []);
      if (Array.isArray(paths) && paths.length) set(paths[0]);
    }
    render();
    return {
      field, el: shell.el, error: shell.error, changed: changes.on,
      get() {
        if (info && info.pending) throw new Error("Still reading this file; try again in a moment");
        return info ? info.path : undefined;
      },
      files: () => (info && !info.error && !info.pending ? [info] : []),
      add: (paths) => set(paths[0]),
      set: (path) => { if (typeof path === "string" && path) set(path); },
      refreshThumb: (password) => {
        const box = zone.querySelector(".thumb");
        if (box && info) loadThumb(box, info, password);
      },
      async recheck(password) {
        // The password typed may be the owner's, which lifts the restrictions.
        const was = info;
        if (!was || was.error || was.pending || was.kind !== "pdf" || !was.encrypted) return;
        const got = await api.file_info(was.path, password || null).catch(() => null);
        if (info !== was || !got || got.error) return;   // another file was chosen meanwhile
        info = { ...was, restrictions: got.restrictions };
        const thumb = zone.querySelector(".thumb");
        render();
        const box = zone.querySelector(".thumb");
        if (thumb && box) box.replaceWith(thumb);      // keep the preview already made
      },
    };
  }

  const acceptKey = (field) => (field.accept ? field.accept.key : "");

  function filesWidget(field) {
    const changes = listeners();
    let items = [];               // file infos, in order
    let dragFrom = null;
    const list = h("ul", { class: "files", "aria-label": field.label });
    const zone = h("div", { class: "drop", "data-drop": field.name },
      h("div", { text: `Drop ${field.accept ? field.accept.many : "files"} here` }),
      h("button", { type: "button", class: "btn", onclick: choose, text: "Add files…" }));
    const shell = fieldShell(field, h("div", {}, list, zone), null);

    function move(from, to) {
      if (to < 0 || to >= items.length || from === to) return;
      const [it] = items.splice(from, 1);
      items.splice(to, 0, it);
      render();
      changes.fire();
      const btn = list.children[to] && list.children[to].querySelector(".grip");
      if (btn) btn.focus();
    }
    function render() {
      list.replaceChildren(...items.map((info, i) => {
        const card = fileCard(info, field, {
          before: h("span", { class: "num", text: `${i + 1}` }),
          after: h("div", { class: "row" },
            h("button", { type: "button", class: "icon-btn", "aria-label": `Move ${info.name} up`,
                          title: "Move up", disabled: i === 0, onclick: () => move(i, i - 1),
                          text: "↑" }),
            h("button", { type: "button", class: "icon-btn",
                          "aria-label": `Move ${info.name} down`, title: "Move down",
                          disabled: i === items.length - 1, onclick: () => move(i, i + 1),
                          text: "↓" }),
            h("button", { type: "button", class: "icon-btn", "aria-label": `Remove ${info.name}`,
                          title: "Remove", onclick: () => { items.splice(i, 1); render(); changes.fire(); },
                          text: "✕" })),
        });
        const grip = h("span", { class: "grip", "aria-hidden": "true", text: "⠿" });
        card.prepend(grip);
        card.draggable = true;
        card.addEventListener("dragstart", (e) => {
          dragFrom = i;
          card.classList.add("dragging");
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", String(i));
        });
        card.addEventListener("dragend", () => { dragFrom = null; card.classList.remove("dragging"); });
        card.addEventListener("dragover", (e) => {
          if (dragFrom === null) return;
          e.preventDefault();
          card.classList.add("target");
        });
        card.addEventListener("dragleave", () => card.classList.remove("target"));
        card.addEventListener("drop", (e) => {
          if (dragFrom === null) return;
          e.preventDefault();
          card.classList.remove("target");
          move(dragFrom, i);
        });
        return card;
      }));
    }
    async function add(paths) {
      shell.error(null);
      const bad = paths.filter((p) => !accepts(field, p));
      if (bad.length) shell.error(`Not ${field.accept.many}: ${bad.map(basename).join(", ")}`);
      const good = paths.filter((p) => accepts(field, p) && !items.some((it) => it.path === p));
      // Keep the order they came in: the Finder gives them sorted by name.
      good.sort((a, b) => basename(a).localeCompare(basename(b), undefined, { numeric: true }));
      const placeholders = good.map((p) => ({ path: p, name: basename(p), size: 0, pages: null,
                                              pending: true }));
      items.push(...placeholders);
      render();
      const infos = await Promise.all(good.map((p) => api.file_info(p)));
      infos.forEach((got, n) => {
        const at = items.indexOf(placeholders[n]);
        if (at >= 0) items[at] = got.error ? { path: good[n], name: basename(good[n]), error: got.error } : got;
      });
      render();
      changes.fire();
    }
    async function choose() {
      const paths = await api.choose_files(acceptKey(field), true).catch(() => []);
      if (Array.isArray(paths) && paths.length) add(paths);
    }
    return {
      field, el: shell.el, error: shell.error, changed: changes.on,
      get: () => (items.length ? items.map((it) => it.path) : undefined),
      files: () => items.filter((it) => !it.error),
      add,
    };
  }

  function saveWidget(field, screen) {
    const inputId = id("save");
    let touched = false;
    const input = h("input", { class: "input", id: inputId, type: "text", spellcheck: "false",
                               placeholder: field.required ? "" : "Next to the original",
                               oninput: () => { touched = true; } });
    const shell = fieldShell(field, h("div", { class: "row" }, input,
      h("button", { type: "button", class: "btn", onclick: choose, text: "Choose…" })), inputId);
    function firstInput() {
      for (const w of current.widgets) {
        if (w.files && w.files().length) return w.files()[0].path;
      }
      return "";
    }
    async function choose() {
      const near = input.value || firstInput();
      const picked = await api.choose_save(input.value ? basename(input.value) : (field.of || suggestion()), near)
        .catch(() => null);
      if (typeof picked === "string" && picked) { input.value = picked; touched = true; }
    }
    function suggestion() {
      const first = firstInput();
      if (!first) return "result.pdf";
      const stem = basename(first).replace(/\.[^.]+$/, "");
      const ext = screen.tool === "export_markdown" ? ".md" : ".pdf";
      return `${stem}_${screen.action.toLowerCase().replace(/[^a-z]+/g, "-").replace(/-$/, "")}${ext}`;
    }
    return {
      field, el: shell.el, error: shell.error,
      get: () => (input.value.trim() ? input.value.trim() : undefined),
      // A required output gets a name next to the first input, until the user picks one.
      suggest: () => {
        if (!field.required || touched) return;
        const first = firstInput();
        input.value = first ? dirname(first) + sep(first) + (field.of || suggestion()) : "";
      },
    };
  }

  function folderWidget(field) {
    const inputId = id("folder");
    const input = h("input", { class: "input", id: inputId, type: "text", spellcheck: "false",
                               placeholder: field.placeholder || "A new folder next to the original" });
    const shell = fieldShell(field, h("div", { class: "row" }, input,
      h("button", { type: "button", class: "btn", text: "Choose…", onclick: async () => {
        const picked = await api.choose_folder().catch(() => null);
        if (typeof picked === "string" && picked) input.value = picked;
      } })), inputId);
    return { field, el: shell.el, error: shell.error,
             set: (v) => { if (typeof v === "string") input.value = v; },
             get: () => (input.value.trim() ? input.value.trim() : undefined) };
  }

  function textWidget(field, type) {
    const inputId = id(field.name);
    const attrs = { class: "input", id: inputId, placeholder: field.placeholder || null,
                    spellcheck: "false", autocomplete: "off" };
    let input;
    if (type === "longtext" || type === "lines") {
      input = h("textarea", attrs);
    } else {
      input = h("input", Object.assign(attrs, { type: type === "number" || type === "integer" ? "number" : "text",
                                                min: field.min, max: field.max,
                                                step: type === "integer" ? 1 : (field.step || "any") }));
      if (type === "number" || type === "integer" || type === "pages") input.classList.add("short");
      if (type === "pages") input.style.maxWidth = "320px";
    }
    if (field.default !== undefined && type !== "lines") input.value = field.default;
    const shell = fieldShell(field, input, inputId);
    return {
      field, el: shell.el, error: shell.error, input,
      set(v) {
        if (v === null || v === undefined) return;
        input.value = Array.isArray(v) ? v.join(type === "lines" ? "\n" : ", ") : String(v);
      },
      get() {
        const raw = input.value;
        if (type === "lines") {
          const lines = raw.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
          return lines.length ? lines : undefined;
        }
        if (!raw.trim()) return undefined;
        if (type === "number") {
          const n = Number(raw);
          if (!Number.isFinite(n)) throw new Error("Enter a number");
          return n;
        }
        if (type === "integer") {
          const n = Number(raw);
          if (!Number.isInteger(n)) throw new Error("Enter a whole number");
          return n;
        }
        return type === "longtext" ? raw : raw.trim();
      },
    };
  }

  function integersWidget(field) {
    const w = textWidget(field, "text");
    return Object.assign(w, {
      get() {
        const raw = w.input.value.trim();
        if (!raw) return undefined;
        const nums = raw.split(/[\s,;]+/).filter(Boolean).map(Number);
        if (nums.some((n) => !Number.isInteger(n) || n < 0)) throw new Error("Enter page numbers separated by commas");
        return nums;
      },
    });
  }

  function toggleWidget(field) {
    const inputId = id(field.name);
    const box = h("input", { type: "checkbox", id: inputId });
    box.checked = field.default === true;
    const label = h("label", { class: "check", for: inputId }, box,
      h("span", {}, field.label, field.help ? h("div", { class: "help", text: field.help }) : null));
    const shell = fieldShell(field, label, null);
    // Sent only when it differs from the tool's default, so the tool's own default holds.
    return { field, el: shell.el, error: shell.error, box,
             set: (v) => { box.checked = v === true; },
             get: () => (box.checked === (field.default === true) ? undefined : box.checked) };
  }

  function choiceWidget(field) {
    const inputId = id(field.name);
    const select = h("select", { class: "input short", id: inputId });
    select.style.maxWidth = "320px";
    const hasDefault = field.default !== undefined;
    if (!hasDefault) select.append(h("option", { value: "", text: field.required ? "Choose…" : "—" }));
    field.options.forEach((o, i) => {
      const opt = h("option", { value: String(i), text: o.label });
      if (hasDefault && o.value === field.default) opt.selected = true;
      select.append(opt);
    });
    const shell = fieldShell(field, select, inputId);
    return {
      field, el: shell.el, error: shell.error, select,
      set(v) {                        // a value this version doesn't offer leaves the choice as it is
        const i = field.options.findIndex((o) => o.value === v);
        if (i >= 0) select.value = String(i);
      },
      get() {
        if (select.value === "") return undefined;
        const v = field.options[Number(select.value)].value;
        return hasDefault && v === field.default ? undefined : v;
      },
    };
  }

  function checksWidget(field) {
    const boxes = field.options.map((o) => {
      const boxId = id(field.name);
      const box = h("input", { type: "checkbox", id: boxId, value: o.value });
      return { box, el: h("label", { class: "check", for: boxId }, box, h("span", { text: o.label })) };
    });
    const shell = fieldShell(field, h("div", { class: "checks", role: "group",
                                                "aria-label": field.label },
                                         boxes.map((b) => b.el)), null);
    return { field, el: shell.el, error: shell.error,
             get() {
               const on = field.options.filter((o, i) => boxes[i].box.checked).map((o) => o.value);
               return on.length ? on : undefined;
             },
             set(value) { for (const { box } of boxes) box.checked = value.includes(box.value); } };
  }

  function passwordWidget(field, linked) {
    const inputId = id("password");
    const input = h("input", { class: "input", id: inputId, type: "password",
                               autocomplete: "off", spellcheck: "false" });
    input.style.maxWidth = "320px";
    const shell = fieldShell(field, input, inputId);
    function update() {
      const locked = linked && linked.files().some((f) => f.encrypted);
      // Under "More options" it's there for whoever opens them (a workflow's folder of PDFs
      // isn't read until it runs).
      shell.el.hidden = !(field.required || field.advanced || locked);
    }
    if (linked) {
      linked.changed(update);
      input.addEventListener("change", () => {
        if (linked.refreshThumb) linked.refreshThumb(input.value);
        if (linked.recheck) linked.recheck(input.value);
      });
    }
    update();
    return { field, el: shell.el, error: shell.error, input,
             get: () => (!shell.el.hidden && input.value ? input.value : undefined) };
  }

  function newPasswordWidget(field) {
    const a = id("pw"), b = id("pw");
    const first = h("input", { class: "input", id: a, type: "password", autocomplete: "new-password" });
    const again = h("input", { class: "input", id: b, type: "password", autocomplete: "new-password",
                               "aria-label": `${field.label}, again` });
    const shell = fieldShell(field, h("div", { class: "row" }, first, again), a);
    again.placeholder = "Type it again";
    return { field, el: shell.el, error: shell.error,
             get() {
               if (!first.value && !again.value) return undefined;
               if (first.value !== again.value) throw new Error("The two passwords are different");
               return first.value;
             } };
  }

  function marginsWidget(field) {
    const sides = ["Top", "Right", "Bottom", "Left"].map((side) => {
      const boxId = id("margin");
      const input = h("input", { class: "input", id: boxId, type: "number", min: 0, step: "any", value: "0" });
      return { input, el: h("div", {}, h("label", { for: boxId, text: side }), input) };
    });
    const shell = fieldShell(field, h("div", { class: "margins" }, sides.map((s) => s.el)), null);
    return { field, el: shell.el, error: shell.error,
             set(v) {
               if (Array.isArray(v) && v.length === sides.length) {
                 sides.forEach((s, i) => { s.input.value = String(v[i]); });
               }
             },
             get() {
               const nums = sides.map((s) => Number(s.input.value || 0));
               if (nums.some((n) => !Number.isFinite(n) || n < 0)) throw new Error("Margins are numbers, 0 or more");
               return nums.every((n) => n === 0) ? undefined : nums;
             } };
  }

  function rowsWidget(field) {
    const body = h("tbody");
    const rows = [];
    function addRow() {
      const cells = field.columns.map((col) => {
        let w;
        if (col.kind === "choice") w = choiceWidget(Object.assign({}, col, { required: false }));
        else w = textWidget(col, col.kind === "integer" ? "integer" : "text");
        const control = w.select || w.input;
        control.setAttribute("aria-label", col.label);
        control.classList.remove("short");
        return { col, w, control };
      });
      const tr = h("tr", {}, cells.map((c) => h("td", {}, c.control)),
        h("td", {}, h("button", { type: "button", class: "icon-btn", "aria-label": "Remove this row",
                                  title: "Remove", onclick: () => {
                                    rows.splice(rows.indexOf(row), 1);
                                    tr.remove();
                                    if (!rows.length) addRow();
                                  }, text: "✕" })));
      const row = { tr, cells };
      rows.push(row);
      body.append(tr);
      const firstControl = cells[0].control;
      return firstControl;
    }
    const table = h("table", { class: "rows" },
      h("thead", {}, h("tr", {}, field.columns.map((c) => h("th", { title: c.help || null, text: c.label })),
                       h("th", {}))), body);
    addRow();
    const shell = fieldShell(field, h("div", {}, table,
      h("button", { type: "button", class: "btn small", text: "+ Add a row",
                    onclick: () => addRow().focus() })), null);
    return { field, el: shell.el, error: shell.error,
             set(list) {
               if (!Array.isArray(list)) return;
               rows.length = 0;
               body.replaceChildren();
               for (const item of list.length ? list : [{}]) {
                 addRow();
                 const row = rows[rows.length - 1];
                 for (const c of row.cells) if (item && item[c.col.name] !== undefined) c.w.set(item[c.col.name]);
               }
             },
             get() {
               const out = [];
               for (const row of rows) {
                 const obj = {};
                 for (const c of row.cells) {
                   const v = c.w.get();
                   if (v !== undefined) obj[c.col.name] = v;
                 }
                 if (!Object.keys(obj).length) continue;
                 for (const c of row.cells) {
                   if (c.col.required && obj[c.col.name] === undefined) {
                     // A row's choice keeps its first option unless changed.
                     if (c.col.kind === "choice") obj[c.col.name] = c.col.options[0].value;
                     else throw new Error(`Each row needs ${c.col.label.toLowerCase()}`);
                   }
                 }
                 out.push(obj);
               }
               return out.length || field.empty ? out : undefined;
             } };
  }

  function metadataWidget(field, linked, password) {
    let original = {};
    let reading = 0;                  // only the latest reading of the file counts
    const inputs = METADATA.map(([key, label]) => {
      const boxId = id(key);
      const input = h("input", { class: "input", id: boxId, type: "text" });
      return { key, input, el: h("div", { class: "field" }, h("label", { for: boxId, text: label }), input) };
    });
    const shell = fieldShell(field, h("div", {}, inputs.map((i) => i.el)), null);
    async function load() {
      const f = linked && linked.files()[0];
      const mine = ++reading;
      original = {};
      inputs.forEach((i) => { i.input.value = ""; });
      if (!f) return;
      const reply = await api.run("get_metadata", { input_path: f.path,
                                                    password: password && password.get() || null });
      if (mine !== reading || reply.error || !reply.result) return;
      const meta = reply.result.metadata || {};
      for (const i of inputs) {
        const v = meta[i.key];
        if (typeof v === "string") { i.input.value = v; original[i.key] = v; }
      }
    }
    if (linked) linked.changed(load);   // a workflow's step has no file to read
    return { field, el: shell.el, error: shell.error,
             set(v) {
               if (!v || typeof v !== "object") return;
               for (const i of inputs) if (typeof v[i.key] === "string") i.input.value = v[i.key];
             },
             get() {
               const out = {};
               for (const i of inputs) {
                 if (i.input.value !== (original[i.key] || "")) out[i.key] = i.input.value;
               }
               return Object.keys(out).length ? out : undefined;
             } };
  }

  function formValuesWidget(field, linked, password) {
    const box = h("div", {}, h("p", { class: "muted", text: "Choose a PDF to see its fields." }));
    const shell = fieldShell(field, box, null);
    let controls = [];
    let reading = 0;                  // only the latest reading of the file counts
    async function load() {
      const mine = ++reading;
      controls = [];
      const f = linked.files()[0];
      if (!f) { box.replaceChildren(h("p", { class: "muted", text: "Choose a PDF to see its fields." })); return; }
      box.replaceChildren(h("p", { class: "muted", text: "Reading the form…" }));
      const reply = await api.form_fields(f.path, password && password.get() || null);
      if (mine !== reading) return;
      const built = [];
      if (reply.error) { box.replaceChildren(h("p", { class: "error", text: reply.error })); return; }
      const fields = reply.result.fields.filter((x) => x.type !== "signature" && x.type !== "button" && x.type !== "other");
      if (!fields.length) { box.replaceChildren(h("p", { class: "muted", text: "This PDF has no fields to fill in." })); return; }
      box.replaceChildren(...fields.map((ff) => {
        const ctlId = id("ff");
        let control, read;
        if (ff.type === "checkbox") {
          control = h("input", { type: "checkbox", id: ctlId });
          control.checked = !!ff.value && ff.value !== "Off";
          read = () => control.checked;
          const was = control.checked;
          built.push({ name: ff.name, changed: () => control.checked !== was, read });
          return h("div", { class: "field" }, h("label", { class: "check", for: ctlId }, control,
                                                h("span", { text: ff.name })));
        }
        if (ff.type === "radio" || ff.type === "choice") {
          control = h("select", { class: "input", id: ctlId, disabled: ff.read_only });
          if (ff.type === "radio") control.append(h("option", { value: "Off", text: "(none)" }));
          ff.options.forEach((o, i) => control.append(h("option", { value: o, text: ff.option_labels[i] || o })));
          if (ff.value) control.value = ff.value;
        } else {
          control = h("input", { class: "input", id: ctlId, type: "text", disabled: ff.read_only,
                                 maxlength: ff.max_length || null });
          control.value = ff.value || "";
        }
        const was = control.value;
        read = () => control.value;
        built.push({ name: ff.name, changed: () => control.value !== was, read });
        return h("div", { class: "field" },
          h("label", { for: ctlId, class: ff.required ? "required" : null, text: ff.name }), control,
          ff.page ? h("div", { class: "help", text: `Page ${ff.page}` }) : null);
      }));
      controls = built;
    }
    linked.changed(load);
    if (password) password.input.addEventListener("change", load);
    return { field, el: shell.el, error: shell.error,
             get() {
               // A field may be named anything, "__proto__" included.
               const out = Object.create(null);
               for (const c of controls) if (c.changed()) out[c.name] = c.read();
               return Object.keys(out).length ? out : undefined;
             } };
  }

  // A PDF's pages, one under another, to scroll through: each is shown when it's
  // scrolled near, as a picture with "place", which takes a point of it (fractions
  // across and down) to the page's own coordinates. *paint(n, slot, view)* draws what a
  // widget puts on page n; *setUp(n, frame)* readies a page's frame for it.
  const LETTER = 612 / 792;       // a page's shape (width / height) until one is shown

  function pageView(password, { paint, setUp, label, load }) {
    // *load(n)*: gets a page's picture, if not from the PDF's path.
    let file = null;                  // the PDF shown: {path, pages}
    let gen = 0;                      // the file or password changed: older replies are dropped
    let views = new Map();            // page → page_view reply, for this file and password
    let slots = [];                   // slots[n - 1]: page n's {el, frame, label}
    let queue = [], loading = false;  // pages to show, one at a time
    let watch = null;                 // shows the pages scrolled near
    let shape = LETTER;               // the last page shown's, for the pages not yet shown
    let current = 1;                  // the page in the middle of the view

    const where = h("span", { class: "area-where", "aria-live": "polite" });
    const pane = h("div", { class: "pageview", tabindex: "0", role: "region",
                            "aria-label": label || "The PDF's pages: scroll to move between them" });

    function repaint(n) {
      const slot = slots[n - 1];
      if (slot) paint(n, slot, views.get(n));
    }

    function steady(change) {
      // Make *change* to the pages' sizes without moving the page being looked at.
      const anchor = slots[current - 1];
      const before = anchor ? anchor.el.offsetTop - pane.scrollTop : 0;
      change();
      if (anchor) pane.scrollTop = anchor.el.offsetTop - before;
    }

    function go(n) {
      const slot = slots[n - 1];
      if (slot) pane.scrollTop = slot.el.offsetTop;
      else current = n;               // not laid out yet (a locked PDF): go there once it is
      spot();
    }

    function spot() {
      // The page under the line 40% down the view (pages are in order, so a search).
      if (!slots.length) return;
      const line = pane.scrollTop + pane.clientHeight * 0.4;
      let lo = 0, hi = slots.length - 1;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (slots[mid].el.offsetTop <= line) lo = mid; else hi = mid - 1;
      }
      current = lo + 1;
      where.textContent = `Page ${current} of ${slots.length}`;
    }
    let spotting = false;
    pane.addEventListener("scroll", () => {
      if (spotting) return;
      spotting = true;
      requestAnimationFrame(() => { spotting = false; spot(); });
    });

    function want(n) {
      if (views.has(n) || queue.includes(n)) return;
      queue.push(n);
      if (!loading) next();
    }

    async function next() {
      // Show the waiting page nearest the one being looked at.
      if (!queue.length) { loading = false; return; }
      loading = true;
      queue.sort((a, b) => Math.abs(a - current) - Math.abs(b - current));
      const n = queue.shift(), mine = gen;
      const view = await (load ? load(n) : api.page_view(file.path, n, password && password.get() || null))
        .catch(() => ({ error: "Paperboy couldn't show this page" }));
      if (mine !== gen) return;        // a new file or password started its own
      views.set(n, view);
      show(n, view);
      next();
    }

    function show(n, view) {
      const slot = slots[n - 1];
      if (view.error) {
        slot.frame.replaceChildren(h("p", { class: "error pageview-note", text: view.error }));
        return;
      }
      steady(() => {
        if (Math.abs(view.width / view.height - shape) > 0.001) {
          shape = view.width / view.height;
          slots.forEach((s, i) => { if (!views.has(i + 1)) s.frame.style.aspectRatio = String(shape); });
        }
        // Sized from the reply, not the picture, which takes a moment to decode.
        slot.frame.style.aspectRatio = `${view.width} / ${view.height}`;
        slot.frame.classList.remove("waiting");
        slot.frame.replaceChildren(h("img", { src: view.image, alt: `Page ${n}`, draggable: "false" }));
      });
      repaint(n);
    }

    function lay(pages) {
      // A place for every page, shown when it is scrolled near.
      slots = [];
      for (let n = 1; n <= pages; n++) {
        const label = h("div", { class: "pagelabel", text: `Page ${n}` });
        const frame = h("div", { class: "pageframe waiting" });
        frame.style.aspectRatio = String(shape);
        if (setUp) setUp(n, frame);
        const el = h("section", { class: "pageslot", "data-page": n }, label, frame);
        slots.push({ el, frame, label });
      }
      pane.replaceChildren(...slots.map((s) => s.el));
      watch = new IntersectionObserver((seen) => {
        seen.forEach((s) => { if (s.isIntersecting) want(Number(s.target.dataset.page)); });
      }, { root: pane, rootMargin: "100% 0px" });
      slots.forEach((s) => watch.observe(s.el));
      slots.forEach((_, i) => repaint(i + 1));
      views.forEach((view, n) => show(n, view));
      go(Math.min(current, pages));
    }

    async function open() {
      // Lay out the pages; a locked PDF's count comes with its first page.
      const mine = ++gen;
      if (watch) watch.disconnect();
      queue = []; loading = false; views = new Map(); slots = [];
      if (file.pages) return lay(file.pages);
      pane.replaceChildren(h("p", { class: "muted pageview-note", text: "Showing the page…" }));
      const view = await (load ? load(1) : api.page_view(file.path, 1, password && password.get() || null))
        .catch(() => ({ error: "Paperboy couldn't show this page" }));
      if (mine !== gen) return;
      if (view.error) { pane.replaceChildren(h("p", { class: "error pageview-note", text: view.error })); return; }
      file.pages = view.pages;
      shape = view.width / view.height;
      views.set(1, view);
      lay(file.pages);
    }

    return {
      pane, where, go, repaint,
      view: (n) => views.get(n),
      generation: () => gen,
      pages: () => slots.length,
      file: () => file,
      show(f) {
        // Show the PDF *f* ({path, pages}), or nothing.
        current = 1;
        shape = LETTER;
        file = f;
        where.textContent = "";
        if (!file) { gen++; if (watch) watch.disconnect(); return; }
        open();
      },
      reopen() { if (file) open(); },   // the password changed: the pages are the same
      repaintAll() { slots.forEach((_, i) => repaint(i + 1)); },
    };
  }

  // Where a rect of a page ([x0, y0, x1, y1] in its own coordinates) is on its picture,
  // as fractions [u0, v0, u1, v1]: *place*, turned around.
  function onPicture([a, b, c, d, e, f], [x0, y0, x1, y1]) {
    const det = a * d - b * c;
    const uv = ([x, y]) => [(d * (x - e) - c * (y - f)) / det, (a * (y - f) - b * (x - e)) / det];
    const p = [uv([x0, y0]), uv([x1, y1])];
    return [Math.min(p[0][0], p[1][0]), Math.min(p[0][1], p[1][1]),
            Math.max(p[0][0], p[1][0]), Math.max(p[0][1], p[1][1])];
  }

  function placeBox(el, [u0, v0, u1, v1]) {
    Object.assign(el.style, { left: `${u0 * 100}%`, top: `${v0 * 100}%`,
                              width: `${(u1 - u0) * 100}%`, height: `${(v1 - v0) * 100}%` });
  }

  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : word.endsWith("x") ? "es" : "s"}`;

  // Boxes drawn on a PDF's pages (Redact's areas). A box is kept as fractions of its
  // page's picture, with the page's place, and sent as a rect.
  const MIN_BOX = 0.004;          // smaller than this (a click) isn't a box

  function areasWidget(field, linked, password) {
    const box = h("div", { class: "areas" });
    const shell = fieldShell(field, box, null);
    const drawn = new Map();          // page → {place, boxes: [[u0, v0, u1, v1]]}
    const count = h("span", { class: "area-count", "aria-live": "polite" });
    const clear = h("button", { type: "button", class: "btn small", text: "Clear all",
                                onclick: () => { drawn.clear(); pages.repaintAll(); summary(); } });

    const boxes = (n) => (drawn.get(n) ? drawn.get(n).boxes.length : 0);

    function summary() {
      // How many boxes, and on which pages: each a button that scrolls to its page.
      const shown = [...drawn.keys()].filter((k) => boxes(k)).sort((a, b) => a - b);
      const n = shown.reduce((sum, k) => sum + boxes(k), 0);
      count.replaceChildren();
      if (n) {
        count.append(`${plural(n, "box")} on page${shown.length === 1 ? "" : "s"} `);
        shown.forEach((k, i) => {
          if (i) count.append(", ");
          count.append(h("button", { type: "button", class: "linkish", text: String(k),
                                     "aria-label": `Go to page ${k}`, onclick: () => pages.go(k) }));
        });
      }
      clear.hidden = !n;
    }

    function paint(n, slot) {
      // Page n's boxes, each with a button that removes it, and its label.
      slot.frame.querySelectorAll(".area").forEach((el) => el.remove());
      const mine = drawn.get(n);
      (mine ? mine.boxes : []).forEach((b, i) => {
        const el = h("div", { class: "area" },
          h("button", { type: "button", class: "area-remove", text: "✕",
                        "aria-label": `Remove box ${i + 1} on page ${n}`, title: "Remove",
                        onpointerdown: (e) => e.stopPropagation(),
                        onclick: () => { mine.boxes.splice(i, 1); pages.repaint(n); } }));
        placeBox(el, b);
        slot.frame.append(el);
      });
      const k = boxes(n);
      slot.label.textContent = k ? `Page ${n} · ${plural(k, "box")}` : `Page ${n}`;
      summary();
    }

    function at(frame, e) {
      const r = frame.querySelector("img").getBoundingClientRect();
      return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
              Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))];
    }

    function drawOn(n, frame) {
      frame.addEventListener("pointerdown", (e) => {
        const view = pages.view(n);
        if (e.button !== 0 || !view || view.error || !frame.querySelector("img")) return;
        e.preventDefault();
        const mine = pages.generation(), start = at(frame, e);
        const el = h("div", { class: "area drawing" });
        frame.append(el);
        frame.setPointerCapture(e.pointerId);
        const rect = (end) => [Math.min(start[0], end[0]), Math.min(start[1], end[1]),
                               Math.max(start[0], end[0]), Math.max(start[1], end[1])];
        let last = start;
        const move = (ev) => { last = at(frame, ev); placeBox(el, rect(last)); };
        const up = (ev) => {
          frame.removeEventListener("pointermove", move);
          frame.removeEventListener("pointerup", up);
          frame.removeEventListener("pointercancel", up);
          el.remove();
          if (mine !== pages.generation()) return;   // the file or password changed while drawing
          // A box stays on the page it was started on, cut at its edge.
          const b = rect(ev.type === "pointercancel" ? last : at(frame, ev));
          if (b[2] - b[0] < MIN_BOX || b[3] - b[1] < MIN_BOX) return;
          if (!drawn.has(n)) drawn.set(n, { place: view.place, boxes: [] });
          drawn.get(n).boxes.push(b);
          pages.repaint(n);
        };
        placeBox(el, rect(start));
        frame.addEventListener("pointermove", move);
        frame.addEventListener("pointerup", up);
        frame.addEventListener("pointercancel", up);
      });
    }

    const pages = pageView(password, { paint, setUp: drawOn });
    const bar = h("div", { class: "area-bar" }, pages.where, count, clear);

    function load() {
      const f = linked.files()[0];
      drawn.clear();
      const file = f && f.kind === "pdf" ? { path: f.path, pages: f.pages } : null;
      if (!file) {
        pages.show(null);
        box.replaceChildren(h("p", { class: "muted", text: "Choose a PDF to see its pages here." }));
        return;
      }
      summary();
      box.replaceChildren(h("p", { class: "help area-how",
        text: "Scroll through the pages and drag a box over anything: it's removed from the file, " +
              "not just covered. Cover whole words (a box can start in the gap before one): a box " +
              "that cuts through letters turns its page " +
              "into a picture, whose text can't be selected." }), bar, pages.pane);
      pages.show(file);               // once on the screen, where the pages can be measured
    }
    linked.changed(load);
    if (password) password.input.addEventListener("change", () => pages.reopen());
    load();

    return { field, el: shell.el, error: shell.error,
             get() {
               const file = pages.file();
               if (drawn.size && (!file || linked.get() !== file.path)) {
                 throw new Error("The PDF changed after the boxes were drawn; draw them again");
               }
               const out = [];
               [...drawn.keys()].sort((a, b) => a - b).forEach((n) => {
                 const { place: [a, b, c, d, e, f], boxes } = drawn.get(n);
                 for (const [u0, v0, u1, v1] of boxes) {
                   const p = [[u0, v0], [u1, v1]].map(([u, v]) => [a * u + c * v + e, b * u + d * v + f]);
                   // Rounded outward, so a box is never smaller than the one drawn.
                   const lo = (x) => Math.floor(x * 100) / 100, hi = (x) => Math.ceil(x * 100) / 100;
                   out.push({ page: n, rect: [lo(Math.min(p[0][0], p[1][0])), lo(Math.min(p[0][1], p[1][1])),
                                              hi(Math.max(p[0][0], p[1][0])), hi(Math.max(p[0][1], p[1][1]))] });
                 }
               });
               return out.length ? out : undefined;
             } };
  }

  // --- choosing pages by sight -----------------------------------------------------------
  // A grid of a PDF's pages beside a pages field, kept in step with what's typed there:
  // "pick" selects pages (Delete, Extract, Rotate), "order" puts them in a new order
  // (Rearrange), "split" cuts between them (Split). Pictures come a batch at a time, as
  // the grid is scrolled near them.
  const GRID_BATCH = 12;          // pages asked for at once (the engine's limit)
  const GRID_MAX = 500;           // pages shown; a longer PDF's pages are typed

  // "1-3, 7, 9-" as page numbers of *total* (null if it isn't plain enough to show).
  function parsePages(text, total, ordered) {
    const out = [];
    for (const raw of String(text).split(",")) {
      const part = raw.trim().toLowerCase();
      if (!part) continue;
      const num = (t) => (t === "last" ? total : /^\d+$/.test(t) ? Number(t) : NaN);
      const m = part.match(/^([^-\s]+)\s*-\s*([^-\s]*)$/);
      let a, b;
      if (m) { a = num(m[1]); b = m[2] === "" ? total : num(m[2]); } else { a = b = num(part); }
      if (!Number.isInteger(a) || !Number.isInteger(b) || a < 1 || b < 1 || a > total || b > total) return null;
      const step = a <= b ? 1 : -1;
      if (!ordered && step < 0) [a, b] = [b, a];
      for (let n = a; ; n += a <= b ? 1 : -1) { out.push(n); if (n === b) break; }
    }
    return out;
  }

  // Page numbers as text: runs of three or more written as ranges ("5-1" going down).
  function pagesText(nums) {
    const parts = [];
    for (let i = 0; i < nums.length;) {
      let j = i;
      const step = nums[i + 1] - nums[i];
      if (step === 1 || step === -1) while (j + 1 < nums.length && nums[j + 1] - nums[j] === step) j++;
      if (j - i >= 2) { parts.push(`${nums[i]}-${nums[j]}`); i = j + 1; } else { parts.push(String(nums[i])); i++; }
    }
    return parts.join(", ");
  }

  function pageGridWidget(field, linked, password, built) {
    const base = textWidget(field, field.kind === "pages" ? "pages" : "text");
    const mode = field.grid;
    const degrees = mode === "rotate" ? built.find((w) => w.field.name === "degrees") : null;
    const grid = h("div", { class: `pagegrid ${mode}`, role: "group",
                            "aria-label": "The PDF's pages" });
    const note = h("p", { class: "help pagegrid-how" });
    const box = h("div", { class: "pagegrid-box" }, note, grid);
    base.input.after(box);
    let file = null, total = 0, gen = 0;
    let thumbs = new Map();           // page → {image, width, height}
    let asked = new Set();            // batches asked for (their first pages)
    let watch = null;
    let picked = new Set();           // pick and rotate: the pages chosen
    let order = [];                   // order: the new order; pages not in it are left out
    let cuts = new Set();             // split: pages a part ends after
    let anchor = null;                // pick: the last page clicked, for shift-click
    let dragging = null;

    const HOW = {
      pick: "Click pages to choose them (Shift-click for a run of pages), or type them above.",
      rotate: "Click the pages to turn, or leave them all unchosen to turn every page.",
      order: "Drag pages into the new order, or use the arrows. ✕ leaves a page out.",
      split: "Click between two pages to cut there. With no cuts, each page becomes a file.",
    };

    function write() {
      // The grid's choice, into the field (as typed).
      let text = "";
      if (mode === "pick" || mode === "rotate") text = pagesText([...picked].sort((a, b) => a - b));
      else if (mode === "order") text = order.length === total && order.every((n, i) => n === i + 1) ? "" : pagesText(order);
      else if (mode === "split") {
        const ends = [...cuts].filter((n) => n < total).sort((a, b) => a - b);
        let start = 1;
        const parts = [];
        for (const e of ends) { parts.push(start === e ? String(e) : `${start}-${e}`); start = e + 1; }
        if (ends.length) parts.push(start === total ? String(total) : `${start}-${total}`);
        text = parts.join("; ");
      }
      base.input.value = text;
      base.input.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function read() {
      // What's typed, into the grid, if it's plain enough to show.
      if (!total) return;
      const text = base.input.value.trim();
      if (mode === "split") {
        const ranges = text ? text.split(";").map((r) => parsePages(r, total, false)) : [];
        if (ranges.some((r) => !r || !r.length)) return;
        cuts = new Set(ranges.slice(0, -1).map((r) => r[r.length - 1]));
      } else if (mode === "order") {
        const got = text ? parsePages(text, total, true) : [...Array(total)].map((_, i) => i + 1);
        if (!got) return;
        order = got;
      } else {
        const got = text ? parsePages(text, total, false) : [];
        if (!got) return;
        picked = new Set(got);
      }
      draw();
    }
    base.input.addEventListener("input", (e) => { if (!e.isTrusted) return; read(); });

    function picture(n) {
      const t = thumbs.get(n);
      const frame = h("div", { class: "pagegrid-pic" });
      if (t && t.image) {
        const img = h("img", { src: t.image, alt: "", draggable: "false" });
        frame.append(img);
        frame.style.aspectRatio = `${t.width} / ${t.height}`;
      } else if (t) {
        frame.append(h("span", { class: "muted", text: "Nothing to show" }));
      }
      if (mode === "rotate" && degrees && (picked.has(n) || !picked.size)) {
        const chosen = degrees.select && degrees.select.value !== ""
          ? degrees.field.options[Number(degrees.select.value)] : null;
        const turn = chosen ? Number(chosen.value) || 0 : 0;
        const fit = turn % 180 && t && t.width && t.height
          ? Math.min(t.width, t.height) / Math.max(t.width, t.height) : 1;   // turned, it fits
        frame.style.transform = turn ? `rotate(${turn}deg) scale(${fit})` : "";
      }
      return frame;
    }

    function card(n, position) {
      const label = h("span", { class: "pagegrid-num", text: String(n) });
      if (mode === "pick" || mode === "rotate") {
        return h("button", { type: "button", class: "pagegrid-page", "data-page": n,
                             "aria-pressed": picked.has(n) ? "true" : "false",
                             "aria-label": `Page ${n}`,
                             onclick: (e) => choose(n, e.shiftKey) }, picture(n), label);
      }
      if (mode === "split") {
        const parts = [h("div", { class: "pagegrid-page", "data-page": n }, picture(n), label)];
        if (n < total) {
          parts.push(h("button", { type: "button", class: "pagegrid-cut", "data-after": n,
                                   "aria-pressed": cuts.has(n) ? "true" : "false",
                                   "aria-label": `Cut after page ${n}`, title: "Cut here",
                                   onclick: () => { if (cuts.has(n)) cuts.delete(n); else cuts.add(n); write(); draw(); } },
                         h("span", { text: "✂" })));
        } else {
          parts.push(h("span", { class: "pagegrid-cut", "aria-hidden": "true" }));   // lined up
        }
        return h("div", { class: "pagegrid-cell" }, parts);
      }
      // order: a page in the new order (at *position*), or one left out
      if (position === null) {
        return h("div", { class: "pagegrid-page out", "data-page": n }, picture(n), label,
          h("button", { type: "button", class: "btn small", text: "Add back",
                        "aria-label": `Add page ${n} back, at the end`,
                        onclick: () => { order.push(n); write(); draw(); } }));
      }
      const move = (to) => { const [x] = order.splice(position, 1); order.splice(to, 0, x); write(); draw(); };
      const el = h("div", { class: "pagegrid-page", "data-page": n, "data-position": position,
                            draggable: "true" },
        picture(n), label,
        h("div", { class: "pagegrid-tools" },
          h("button", { type: "button", class: "icon-btn", text: "◀", title: "Earlier",
                        "aria-label": `Move page ${n} earlier`, disabled: position === 0,
                        onclick: () => move(position - 1) }),
          h("button", { type: "button", class: "icon-btn", text: "▶", title: "Later",
                        "aria-label": `Move page ${n} later`, disabled: position === order.length - 1,
                        onclick: () => move(position + 1) }),
          h("button", { type: "button", class: "icon-btn", text: "✕", title: "Leave out",
                        "aria-label": `Leave page ${n} out`,
                        onclick: () => { order.splice(position, 1); write(); draw(); } })));
      el.addEventListener("dragstart", (e) => { dragging = position; e.dataTransfer.effectAllowed = "move";
                                                el.classList.add("dragging"); });
      el.addEventListener("dragend", () => { dragging = null; el.classList.remove("dragging"); });
      el.addEventListener("dragover", (e) => { if (dragging !== null) { e.preventDefault(); el.classList.add("target"); } });
      el.addEventListener("dragleave", () => el.classList.remove("target"));
      el.addEventListener("drop", (e) => {
        e.preventDefault();
        el.classList.remove("target");
        if (dragging === null || dragging === position) return;
        const [x] = order.splice(dragging, 1);
        order.splice(position, 0, x);
        dragging = null;
        write(); draw();
      });
      return el;
    }

    function choose(n, run) {
      if (run && anchor !== null) {
        const on = !picked.has(n);
        const [a, b] = anchor < n ? [anchor, n] : [n, anchor];
        for (let k = a; k <= b; k++) { if (on) picked.add(k); else picked.delete(k); }
      } else if (picked.has(n)) picked.delete(n); else picked.add(n);
      anchor = n;
      write(); draw();
    }

    function draw() {
      if (!total) return;
      const top = grid.scrollTop;
      let cards;
      if (mode === "order") {
        const left = [];
        for (let n = 1; n <= total; n++) if (!order.includes(n)) left.push(n);
        cards = order.map((n, i) => card(n, i)).concat(left.length
          ? [h("p", { class: "pagegrid-left muted", text: `Left out (${left.length}):` }), ...left.map((n) => card(n, null))]
          : []);
      } else {
        cards = [...Array(total)].map((_, i) => card(i + 1, i));
      }
      grid.replaceChildren(...cards);
      grid.scrollTop = top;
      summary();
      watchCards();
    }

    function summary() {
      if (mode === "pick") note.textContent = picked.size ? `${picked.size} of ${total} pages chosen. ${HOW.pick}` : HOW.pick;
      else if (mode === "rotate") note.textContent = picked.size ? `${picked.size} of ${total} pages to turn. ${HOW.rotate}` : HOW.rotate;
      else if (mode === "split") note.textContent = cuts.size ? `${cuts.size + 1} files. ${HOW.split}` : HOW.split;
      else note.textContent = order.length < total ? `${order.length} of ${total} pages kept. ${HOW.order}` : HOW.order;
    }

    function watchCards() {
      if (watch) watch.disconnect();
      watch = new IntersectionObserver((seen) => {
        seen.forEach((s) => { if (s.isIntersecting) want(Number(s.target.dataset.page)); });
      }, { root: grid, rootMargin: "200px" });
      grid.querySelectorAll("[data-page]").forEach((el) => { if (!thumbs.has(Number(el.dataset.page))) watch.observe(el); });
    }

    async function want(n) {
      const first = Math.floor((n - 1) / GRID_BATCH) * GRID_BATCH + 1;
      if (asked.has(first) || !file) return;
      asked.add(first);
      const mine = gen;
      const reply = await api.page_thumbnails(file.path, first, GRID_BATCH, password && password.get() || null)
        .catch(() => ({ error: "Paperboy couldn't show this PDF's pages" }));
      if (mine !== gen) return;
      if (reply.error) { asked.delete(first); note.textContent = reply.error; return; }
      for (const t of reply.thumbs) thumbs.set(t.page, t);
      for (const t of reply.thumbs) {
        grid.querySelectorAll(`[data-page="${t.page}"] .pagegrid-pic`).forEach((old) => {
          const fresh = picture(t.page);
          old.replaceWith(fresh);
        });
      }
    }

    async function load() {
      const f = linked.files()[0];
      // Pages chosen for another PDF don't hold for this one (those typed before any was
      // chosen do).
      if (file && (!f || f.path !== file.path)) {
        base.input.value = "";
        base.input.dispatchEvent(new Event("input", { bubbles: true }));
      }
      gen++;
      thumbs = new Map(); asked = new Set(); picked = new Set(); order = []; cuts = new Set(); anchor = null;
      if (watch) watch.disconnect();
      file = f && f.kind === "pdf" ? f : null;
      total = 0;
      grid.replaceChildren();
      box.hidden = !file;
      if (!file) return;
      const mine = gen;
      let pages = file.pages;
      if (!pages) {
        note.textContent = "Type the password to see the pages.";
        const reply = await api.page_thumbnails(file.path, 1, GRID_BATCH, password && password.get() || null)
          .catch(() => ({ error: "Paperboy couldn't show this PDF's pages" }));
        if (mine !== gen) return;
        if (reply.error) { note.textContent = reply.error; return; }
        pages = reply.pages;
        asked.add(1);
        for (const t of reply.thumbs) thumbs.set(t.page, t);
      }
      if (pages > GRID_MAX) { note.textContent = `This PDF has ${pages} pages: type them above.`; return; }
      total = pages;
      order = [...Array(total)].map((_, i) => i + 1);
      read();
      draw();
    }
    linked.changed(load);
    if (password) password.input.addEventListener("change", load);
    if (degrees) degrees.el.addEventListener("change", draw);
    box.hidden = true;
    load();
    return base;
  }

  // Items found in a PDF, listed with a box to tick and marked where they are on its pages;
  // clicking either changes it. *counted()* is called after each change; *load*: see
  // pageView. set(search) shows a search: {findings, ticked: Set of ids}, or null for none.
  function foundItems(password, counted, load) {
    let search = null;
    const all = h("button", { type: "button", class: "btn small", text: "Tick all",
                              onclick: () => tickAll(true) });
    const none = h("button", { type: "button", class: "btn small", text: "Untick all",
                               onclick: () => tickAll(false) });
    const list = h("ul", { class: "found-list" });
    const tools = h("div", { class: "found-tools" }, all, none);

    function paint(n, slot, view) {
      slot.frame.querySelectorAll(".found").forEach((el) => el.remove());
      const here = search ? search.findings.filter((f) => f.page === n) : [];
      if (!view || view.error) return;
      for (const f of here) {
        for (const r of f.rects) {
          const el = h("button", { type: "button", class: "found", "data-id": f.id,
                                   "aria-pressed": search.ticked.has(f.id) ? "true" : "false",
                                   "aria-label": `${f.label}: ${f.text}`, title: f.text,
                                   onclick: () => tick(f.id, !search.ticked.has(f.id)) });
          placeBox(el, onPicture(view.place, r));
          slot.frame.append(el);
        }
      }
      const k = here.length;
      slot.label.textContent = k ? `Page ${n} · ${plural(k, "item")}` : `Page ${n}`;
    }
    const pages = pageView(password, { paint, load, label: "The PDF's pages, with what was found marked" });

    function tick(id, on) {
      if (on) search.ticked.add(id); else search.ticked.delete(id);
      const input = list.querySelector(`input[data-id="${id}"]`);
      if (input) input.checked = on;
      const f = search.findings.find((x) => x.id === id);
      if (f) pages.repaint(f.page);
      counted();
    }

    function tickAll(on) {
      search.findings.forEach((f) => { if (on) search.ticked.add(f.id); else search.ticked.delete(f.id); });
      list.querySelectorAll("input").forEach((i) => { i.checked = on; });
      pages.repaintAll();
      counted();
    }

    function listed() {
      list.replaceChildren(...search.findings.map((f) => {
        const boxId = id("found");
        const input = h("input", { type: "checkbox", id: boxId, "data-id": f.id,
                                   onchange: () => tick(f.id, input.checked) });
        input.checked = search.ticked.has(f.id);
        return h("li", {},
          h("label", { class: "check", for: boxId }, input,
            h("span", { class: "found-text", text: f.text }),
            h("span", { class: "muted", text: ` · ${f.label}` })),
          h("button", { type: "button", class: "linkish", text: `page ${f.page}`,
                        "aria-label": `Show it on page ${f.page}`, onclick: () => pages.go(f.page) }));
      }));
    }

    return { list, tools, pages, set(found) {
      search = found;
      if (search) listed(); else list.replaceChildren();
      pages.repaintAll();
    } };
  }

  // Review personal data's search and its results: Find asks Python to look (with the
  // screen's kinds, texts and pages), then each item found is listed, ticked, and shown
  // where it is on its page; clicking either unticks it. Sent: the search's token and
  // the ids left ticked (Python keeps what was found, see api.py).
  function findingsWidget(field, linked, password, built) {
    const box = h("div", { class: "findings" });
    const shell = fieldShell(field, box, null);
    const asked = ["kinds", "texts", "pages"].map((n) => built.find((w) => w.field.name === n))
      .filter(Boolean);
    let search = null;                // {token, path, findings, ticked: Set of ids}
    let looking = 0;                  // only the latest search counts

    const status = h("p", { class: "find-status", role: "status" });
    const find = h("button", { type: "button", class: "btn", text: "Find personal data", onclick: look });
    const items = foundItems(password, counted);
    const { list, tools, pages } = items;

    function counted() {
      if (!search) return;
      const n = search.findings.length, k = search.ticked.size;
      tools.hidden = !n;
      status.className = "find-status";
      const w = search.without;
      const scans = !w.length ? ""
        : w.length === 1 ? ` Page ${w[0]} has no text to search (a scan): make its text searchable first.`
        : ` Pages ${w.join(", ")} have no text to search (scans): make their text searchable first.`;
      status.textContent = (!n ? "Nothing was found." + (w.length ? "" : " Add names, addresses or " +
                                 "account numbers under \"Also look for\" to find those too.")
                               : `${plural(n, "item")} found; ${k} to be removed.`) + scans;
    }

    function forget(why) {
      // What was found no longer holds (another file, password or search): find again.
      looking++;
      search = null;
      items.set(null);
      tools.hidden = true;
      status.className = "find-status";
      status.textContent = why || "";
      find.disabled = false;
    }

    async function look() {
      const f = linked.files()[0];
      if (!f) { status.className = "find-status error"; status.textContent = "Choose a PDF first."; return; }
      const args = { input_path: f.path, password: password && password.get() || null };
      for (const w of asked) {
        let v;
        try { v = w.get(); } catch (e) { w.error(e.message); return; }
        w.error(null);
        if (v !== undefined) args[w.field.name] = v;
      }
      forget("Looking through the pages…");
      const mine = looking;
      find.disabled = true;
      const reply = await api.find_personal_data(args)
        .catch(() => ({ error: "Paperboy couldn't look for personal data in this PDF" }));
      if (mine !== looking) return;
      find.disabled = false;
      find.textContent = "Find again";
      if (reply.error) { status.className = "find-status error"; status.textContent = reply.error; return; }
      const r = reply.result;
      search = { token: r.review, path: f.path, findings: r.findings,
                 ticked: new Set(r.findings.map((x) => x.id)), without: r.pages_without_text || [] };
      items.set(search);
      counted();
      if (r.findings.length) pages.go(r.findings[0].page);
    }

    function load() {
      const f = linked.files()[0];
      const file = f && f.kind === "pdf" ? { path: f.path, pages: f.pages } : null;
      forget();
      find.textContent = "Find personal data";
      if (!file) {
        pages.show(null);
        box.replaceChildren(h("p", { class: "muted", text: "Choose a PDF, then look for personal data in it." }));
        return;
      }
      box.replaceChildren(h("div", { class: "find-bar" }, find, status), tools, list,
                          h("div", { class: "area-bar" }, pages.where), pages.pane);
      pages.show(file);               // once on the screen, where the pages can be measured
    }
    linked.changed(load);
    // Also while a search runs: forget() drops its reply.
    if (password) password.input.addEventListener("change", () => {
      pages.reopen();
      if (search || find.disabled) forget("The password changed: find again.");
    });
    for (const w of asked) {
      const stale = () => { if (search || find.disabled) forget("What to look for changed: find again."); };
      w.el.addEventListener("input", stale);
      w.el.addEventListener("change", stale);
    }
    load();

    return { field, el: shell.el, error: shell.error,
             get() {
               if (!search) throw new Error("Click Find personal data first, then choose what to remove");
               if (linked.get() !== search.path) throw new Error("The PDF changed after the search: find again");
               return { token: search.token, approved: [...search.ticked].sort((a, b) => a - b) };
             } };
  }

  // --- a workflow's steps ------------------------------------------------------------
  // Tools to run one after another, each with its own form: the tool's screen less what
  // the workflow gives each PDF (Python's catalog.step_json says which fields).

  function stepsWidget(field) {
    const steps = [];             // {step: the catalog's, widgets, el}
    const list = h("ol", { class: "steps", "aria-label": field.label });
    const pickId = id("step");
    const picker = h("select", { class: "input", id: pickId },
      h("option", { value: "", text: "Choose a tool…" }),
      catalog.groups.map((g) => {
        const tools = catalog.steps.filter((s) => s.group === g);
        return tools.length ? h("optgroup", { label: g },
          tools.map((s) => h("option", { value: s.tool, text: s.title }))) : null;
      }));
    const addBtn = h("button", { type: "button", class: "btn", text: "Add step", onclick: () => {
      if (!picker.value) { picker.focus(); return; }
      add(picker.value);
      picker.value = "";
    } });
    const shell = fieldShell(field, h("div", {}, list,
      h("div", { class: "row step-add" }, picker, addBtn)), pickId);

    function add(tool) {
      const step = catalog.steps.find((s) => s.tool === tool);
      if (!step || steps.length >= field.max) return null;
      const widgets = [];
      for (const f of step.fields) widgets.push(buildWidget(f, null, widgets));
      const main = widgets.filter((w) => !w.field.advanced).map((w) => w.el);
      const more = widgets.filter((w) => w.field.advanced).map((w) => w.el);
      const entry = { step, widgets, el: null };
      entry.el = h("li", { class: "step", "data-step": tool },
        h("div", { class: "step-head" },
          h("span", { class: "num" }),
          h("div", { class: "step-title" }, h("strong", { text: step.title }),
            h("span", { class: "muted", text: step.summary })),
          h("div", { class: "row" },
            h("button", { type: "button", class: "icon-btn up", title: "Move up",
                          "aria-label": `Move ${step.title} up`, text: "↑",
                          onclick: () => move(entry, -1) }),
            h("button", { type: "button", class: "icon-btn down", title: "Move down",
                          "aria-label": `Move ${step.title} down`, text: "↓",
                          onclick: () => move(entry, 1) }),
            h("button", { type: "button", class: "icon-btn remove", title: "Remove",
                          "aria-label": `Remove ${step.title}`, text: "✕",
                          onclick: () => { steps.splice(steps.indexOf(entry), 1); render(); } }))),
        h("div", { class: "step-body" },
          step.needs ? h("p", { class: "needs", text: `Needs ${step.needs}.` }) : null,
          step.password ? h("p", { class: "muted", text: "It uses the password under More " +
                                                            "options, below the steps." }) : null,
          main.length || more.length || step.password ? main
            : h("p", { class: "muted", text: "Nothing to choose: it runs as it is." }),
          more.length ? h("details", { class: "more" }, h("summary", { text: "More options" }), more) : null));
      steps.push(entry);
      render();
      shell.error(null);
      return entry;
    }
    function move(entry, by) {
      const from = steps.indexOf(entry), to = from + by;
      if (to < 0 || to >= steps.length) return;
      steps.splice(from, 1);
      steps.splice(to, 0, entry);
      render();
      entry.el.querySelector(by < 0 ? ".up" : ".down").focus();
    }
    function render() {
      list.replaceChildren(...steps.map((s) => s.el));
      steps.forEach((s, i) => {
        s.el.querySelector(".num").textContent = `${i + 1}`;
        s.el.querySelector(".up").disabled = i === 0;
        s.el.querySelector(".down").disabled = i === steps.length - 1;
      });
      addBtn.disabled = steps.length >= field.max;
      picker.disabled = addBtn.disabled;
    }
    render();
    return { field, el: shell.el, error: shell.error,
             // Steps as saved: those this version has no form for are left out.
             // With *open*, what's set under More options is shown.
             set(saved, open) {
               steps.length = 0;
               let left = 0;
               for (const item of Array.isArray(saved) ? saved : []) {
                 const entry = item && add(item.tool);
                 if (!entry) { left++; continue; }
                 const args = item.args || {};
                 for (const w of entry.widgets) if (w.set && args[w.field.name] !== undefined) {
                   w.set(args[w.field.name]);
                   const more = open && w.el.closest("details");
                   if (more) more.open = true;
                 }
               }
               render();
               return left;
             },
             get() {
               if (!steps.length) throw new Error("Add a step: choose a tool, then Add step");
               let ok = true;
               const out = steps.map(({ step, widgets }) => {
                 const args = {};
                 for (const w of widgets) {
                   w.error(null);
                   let v;
                   try { v = w.get(); } catch (e) { w.error(e.message); ok = false; continue; }
                   if (v === undefined) {
                     if (w.field.required && !w.el.hidden) { w.error("Required"); ok = false; }
                     continue;
                   }
                   args[w.field.name] = v;
                 }
                 return { tool: step.tool, args };
               });
               if (!ok) throw new Error("Check the steps above");
               const early = steps.slice(0, -1).find((s) => s.step.last);
               if (early) throw new Error(`${early.step.title} must be the last step`);
               return out;
             } };
  }

  function buildWidget(field, screen, built) {
    const linked = field.of ? built.find((w) => w.field.name === field.of) : null;
    const password = built.find((w) => w.field.kind === "password" && w.field.of === field.of);
    if (field.grid) return pageGridWidget(field, linked, password, built);
    switch (field.kind) {
      case "file": return fileWidget(field);
      case "files": return filesWidget(field);
      case "save": return saveWidget(field, screen);
      case "folder": return folderWidget(field);
      case "pages": case "text": case "longtext": case "number": case "integer": case "lines":
        return textWidget(field, field.kind);
      case "integers": return integersWidget(field);
      case "toggle": return toggleWidget(field);
      case "choice": return choiceWidget(field);
      case "checks": return checksWidget(field);
      case "password": return passwordWidget(field, linked);
      case "newpassword": return newPasswordWidget(field);
      case "margins": return marginsWidget(field);
      case "rows": return rowsWidget(field);
      case "metadata": return metadataWidget(field, built.find((w) => w.field.name === "input_path"),
                                              built.find((w) => w.field.name === "password"));
      case "areas": return areasWidget(field, linked,
                                       built.find((w) => w.field.kind === "password" && w.field.of === field.of) || password);
      case "findings": return findingsWidget(field, linked,
                                             built.find((w) => w.field.kind === "password" && w.field.of === field.of) || password,
                                             built);
      case "steps": return stepsWidget(field);
      case "formvalues": return formValuesWidget(field, linked,
                                                 built.find((w) => w.field.kind === "password" && w.field.of === field.of) || password);
      default: throw new Error(`Unknown field kind ${field.kind}`);
    }
  }

  // --- a tool's screen ----------------------------------------------------------------

  function show(tool, preset) {
    const screen = catalog.screens.find((s) => s.tool === tool);
    if (!screen) return;
    viewing = null;
    const widgets = [];
    // Passwords go after the files they open, but are built first where a field reads them.
    const reads = (f) => ["formvalues", "metadata", "areas", "findings"].includes(f.kind) || !!f.grid;
    const order = screen.fields.slice().sort((a, b) => reads(a) - reads(b));
    for (const f of order) widgets.push(buildWidget(f, screen, widgets));
    widgets.sort((a, b) => screen.fields.indexOf(a.field) - screen.fields.indexOf(b.field));
    current = { screen, widgets, saved: null };
    leaveUpdate();
    const left = preset ? applySaved(widgets, preset) : 0;
    renderMenu(document.getElementById("search").value);

    const main = widgets.filter((w) => !w.field.advanced).map((w) => w.el);
    const more = widgets.filter((w) => w.field.advanced).map((w) => w.el);
    const replaceId = id("replace");
    const replace = h("input", { type: "checkbox", id: replaceId });
    if (preset && preset.options.overwrite) replace.checked = true;
    const runBtn = h("button", { type: "button", class: "btn primary", text: screen.action, onclick: run });
    const status = h("div", { class: "status", "aria-live": "polite" });
    current.replace = replace;
    current.runBtn = runBtn;
    current.status = status;
    for (const w of widgets) if (w.changed) w.changed(() => widgets.forEach((x) => x.suggest && x.suggest()));

    document.getElementById("screen").replaceChildren(...[
      h("h1", { text: screen.title }),
      h("p", { class: "summary", text: screen.summary }),
      screen.needs ? h("p", { class: "needs", text: `Needs ${screen.needs}.` }) : null,
      preset ? savedNotice(preset, left) : null,
      h("div", { class: "card" }, main,
        more.length ? h("details", { class: "more" }, h("summary", { text: "More options" }), more) : null),
      tool === "batch_process" ? savePanel(preset ? preset.name : "") : null,
      h("div", { class: "actions" },
        screen.replaceable ? h("label", { class: "check", for: replaceId }, replace,
                               h("span", { text: "Replace files that already exist" })) : null,
        tool === "batch_process" ? h("button", { type: "button", class: "btn", "data-try": "",
          text: "Try it on one PDF", title: "Run the steps on the first PDF, without saving it in your folder",
          onclick: () => run({ tried: [] }) }) : null,
        runBtn),
      status].filter(Boolean));
    if (preset && preset.shared && preset.options.stop_on_error) {
      widgets.find((w) => w.field.name === "stop_on_error").el.closest("details").open = true;
    }
    // The screen takes the focus, so a screen reader starts at its title and Tab goes on
    // to its first field.
    const mainEl = document.getElementById("main");
    mainEl.scrollTop = 0;
    mainEl.focus({ preventScroll: true });
  }

  // --- saved workflows --------------------------------------------------------------------
  // A workflow's steps and options, kept on this computer by name (Python's saved.py).
  // Opening one fills the builder in; passwords and chosen PDFs aren't kept.

  // What a saved workflow holds, put into the builder's widgets; returns how many of its
  // steps this version has no form for.
  function applySaved(widgets, wf) {
    let left = 0;
    for (const w of widgets) {
      const name = w.field.name;
      if (name === "steps") left = w.set(wf.steps, wf.shared);
      else if (SAVED_OPTIONS.includes(name)
               && wf.options[name] !== undefined) w.set(wf.options[name]);
    }
    if (current && wf.id) current.saved = { id: wf.id, name: wf.name };   // a starter isn't saved
    return left;
  }

  function savedNotice(wf, left) {
    if (wf.shared) {
      return h("div", { class: "callout info", role: "note", "data-shared-notice": "" },
        h("strong", { text: `“${wf.name}”, from a shared file. ` }),
        "Nothing has been saved or run. Look over its steps and what's typed in them first, then choose the PDFs or a " +
        "folder, and use Try it on one PDF. Save workflow keeps it under My workflows." +
        (wf.retype.length ? ` Type a password for ${wf.retype.join(" and ")}: passwords aren't shared.` : "") +
        (wf.pictures.length ? ` Choose a picture, or type a text, for ${wf.pictures.join(" and ")}: pictures aren't shared.` : ""),
        // In full: a box in the form may show only the start of it.
        h("p", {}, h("strong", { text: "What was typed into it, in full:" })), typedList(wf.holds));
    }
    if (!wf.id) {
      return h("div", { class: "callout info", role: "note", "data-starter-notice": "" },
        h("strong", { text: `${wf.name}. ` }), wf.about,
        " Choose the PDFs or a folder, change what you like, then Run workflow; Save workflow keeps it under My workflows.");
    }
    const typed = wf.retype.length ? ` Type again the password for ${wf.retype.join(" and ")}: passwords aren't saved.` : "";
    const lost = left ? ` ${left} of its steps can't be run by this version of Paperboy and were left out.` : "";
    return h("div", { class: `callout ${left || wf.problem ? "warn" : "info"}`, role: "note", "data-saved-notice": "" },
      h("strong", { text: `Saved workflow “${wf.name}”. ` }),
      "Change what you like, then Save to keep the changes, or Run workflow." +
      (wf.options.output_dir ? "" : ` Its results go in ${resultsFolder(wf)}.`) + typed + lost);
  }

  // Where a saved workflow's results go unless it names a folder: one of its own.
  function resultsFolder(wf) { return `processed/${wf.results}, beside its PDFs`; }

  function savePanel(suggested) {
    const nameId = id("workflow-name");
    const name = h("input", { class: "input", id: nameId, type: "text", maxlength: "80",
                              autocomplete: "off", value: current.saved ? current.saved.name : suggested });
    const say = h("div", { class: "save-status", role: "status", "aria-live": "polite" });
    async function save(replace) {
      const args = collect();
      if (!args) { say.textContent = ""; return; }
      const options = {};
      for (const key of SAVED_OPTIONS) {
        if (args[key] !== undefined) options[key] = args[key];
      }
      const buttons = [saveBtn, newBtn];
      const here = current;                // the screen this panel is on
      say.className = "save-status";
      say.textContent = "";
      buttons.forEach((b) => { b.disabled = true; });
      const reply = await api.save_workflow(name.value, args.steps, options, replace).catch(() => ({ error: "Paperboy couldn't save it" }));
      buttons.forEach((b) => { b.disabled = false; });
      if (current !== here) return;        // the user moved on: what's shown now isn't this
      if (reply.error) {
        say.className = "save-status bad";
        say.textContent = reply.error;
        return;
      }
      current.saved = { id: reply.saved.id, name: reply.saved.name };
      name.value = reply.saved.name;
      refresh();
      say.className = "save-status";
      say.replaceChildren(`Saved as “${reply.saved.name}”. `,
        reply.saved.options.output_dir ? "" : `Its results go in ${resultsFolder(reply.saved)}. `,
        h("button", { type: "button", class: "link", text: "See My workflows", onclick: showSaved }),
        reply.saved.retype.length ? ` Passwords aren't saved: you'll type the one for ${reply.saved.retype.join(" and ")} each time.` : "");
    }
    // Once a workflow is saved (or was opened), Save keeps changes to it; Save as new keeps another.
    const saveBtn = h("button", { type: "button", class: "btn", "data-save": "",
                                  onclick: () => save(current.saved ? current.saved.id : null) });
    const newBtn = h("button", { type: "button", class: "btn", "data-save-new": "", text: "Save as new",
                                 onclick: () => save(null) });
    function refresh() {
      saveBtn.textContent = current.saved ? "Save changes" : "Save workflow";
      newBtn.hidden = !current.saved;
    }
    refresh();
    return h("div", { class: "save-panel" },
      h("label", { class: "label", for: nameId, text: "Save these steps to run again" }),
      h("div", { class: "row" }, name, saveBtn, newBtn),
      h("div", { class: "help", text: "Kept on this computer: the steps and their options, and the folder " +
                                      "if you chose one. Passwords and PDFs you picked one by one aren't." }),
      say);
  }

  // The list of saved workflows.
  async function showSaved() {
    viewing = "saved";
    current = null;
    leaveUpdate();
    renderMenu(document.getElementById("search").value);
    const screen = document.getElementById("screen");
    const reply = await api.saved_workflows().catch(() => null);
    if (viewing !== "saved") return;       // the user moved on
    const title = (tool) => (catalog.steps.find((s) => s.tool === tool) || { title: tool }).title;
    const body = !reply || reply.error
      ? h("div", { class: "callout bad", text: reply && reply.error || "Paperboy couldn't read the saved workflows" })
      : reply.workflows.length ? h("ul", { class: "workflow-list" }, reply.workflows.map((wf) => savedCard(wf, title, reply)))
      : h("div", { class: "callout info" },
          h("p", { text: "Nothing is saved yet. Start from one below, or build your own; give it a name under its steps and choose Save workflow, and it will be here to run again." }),
          h("button", { type: "button", class: "btn primary", text: "Build a workflow", onclick: () => show("batch_process") }));
    screen.replaceChildren(h("div", { "data-page": "saved" },
      h("h1", { text: "My workflows" }),
      h("p", { class: "summary", text: "Workflows you saved, to run again on a folder of PDFs without building them again." }),
      sharedOpener(),
      body,
      reply && !reply.error && reply.workflows.length && reply.notify !== null ? notifyBox(reply.notify) : null,
      reply && reply.unreadable ? h("p", { class: "muted", text: reply.unreadable === 1
        ? "1 file in that folder couldn't be read as a workflow and was left as it is."
        : `${reply.unreadable} files in that folder couldn't be read as workflows and were left as they are.` }) : null,
      starters(title),
      reply && reply.folder ? h("p", { class: "muted", text: `Kept in ${reply.folder}` }) : null));
    const main = document.getElementById("main");
    main.scrollTop = 0;
    main.focus({ preventScroll: true });
  }

  // Open a workflow someone shared: it fills in the builder, and isn't saved or run.
  function sharedOpener() {
    const said = h("span", { class: "bad", role: "alert" });
    const btn = h("button", { type: "button", class: "btn small", "data-open-shared": "", text: "Open a shared workflow…",
                              onclick: async () => {
      said.textContent = "";
      btn.disabled = true;
      const got = await api.open_shared_workflow().catch(() => ({ error: "Paperboy couldn't open it" }));
      btn.disabled = false;
      if (viewing !== "saved") return;       // the user moved on
      if (got.error) said.textContent = got.error;
      else if (got.workflow) {
        try {
          show("batch_process", { ...got.workflow, shared: true });
        } catch (e) {                        // never half shown
          await showSaved();
          const place = document.querySelector(".shared-opener .bad");
          if (place) place.textContent = "This workflow couldn't be shown, so it wasn't opened";
        }
      }
    } });
    return h("div", { class: "row shared-opener" }, btn, said);
  }

  function typedList(holds) {
    return h("ul", { class: "typed", "data-share-holds": "", tabindex: "0", "aria-label": "What was typed" },
      holds.map((x) => h("li", { text: `${x.step}: ${x.texts.join(", ")}` })));
  }

  // What a file of this workflow would hold, looked over before it's saved.
  async function sharePanel(wf, place) {
    const got = await api.workflow_to_share(wf.id).catch(() => ({ error: "Paperboy couldn't share it" }));
    const said = h("div", { role: "status", "aria-live": "polite" });
    const close = h("button", { type: "button", class: "btn small", text: "Close", onclick: () => {
      place.replaceChildren();
      const back = place.closest(".workflow-card").querySelector("[data-share]");
      if (back) back.focus();
    } });
    const say = (cls, ...what) => { said.className = cls; said.replaceChildren(...what); };
    if (got.error) {
      place.replaceChildren(h("div", { class: "callout warn small", "data-share-panel": "" }, h("p", { text: got.error }), close));
      close.focus();
      return;
    }
    const save = h("button", { type: "button", class: "btn primary small", "data-share-save": "", text: "Save the file…", onclick: async () => {
      save.disabled = true;
      const made = await api.share_workflow(wf.id).catch(() => ({ error: "Paperboy couldn't save the file" }));
      save.disabled = false;
      if (made.error) say("bad", made.error);
      else if (made.shared) {
        say("", `Saved as ${basename(made.shared)}. In Paperboy, it opens from My workflows. `,
          h("button", { type: "button", class: "link", text: "Show in Finder", onclick: () => api.reveal(made.shared) }));
      }
    } });
    const panel = h("div", { class: "callout info small", "data-share-panel": "", role: "group", tabindex: "-1", "aria-label": `Share ${wf.name}` },
      h("p", { text: "The file holds the steps and their options, for someone else to open in Paperboy. Your folders and passwords aren't in it." +
                     (got.pictures ? " Neither is the picture a step uses: they choose one of their own." : "") }),
      got.holds.length ? [h("p", {}, h("strong", { text: "It does hold what you typed. Check it's all right to share:" })),
        typedList(got.holds)] : null,
      h("div", { class: "row" }, save, close), said);
    place.replaceChildren(panel);
    panel.focus();                           // before its list, not past it at the button
  }

  // Whether a watched folder's news is also shown as a notification by the system.
  function notifyBox(on) {
    const said = h("span", { class: "bad", role: "alert" });
    const box = h("input", { type: "checkbox", id: "notify", checked: on, onchange: async () => {
      const got = await api.notify_me(box.checked).catch(() => ({ error: "Paperboy couldn't save that" }));
      said.textContent = got.error || "";
      if (got.error) box.checked = !box.checked;
    } });
    return h("label", { class: "check", for: "notify", "data-notify": "" }, box,
      h("span", { text: "Notify me when a watched folder’s new PDFs are done, or one fails" }), said);
  }

  // Workflows to start from (Python's catalog.STARTERS): opened filled in, not saved.
  function starters(title) {
    return h("section", { "data-starters": "", "aria-labelledby": "starters-title" },
      h("h2", { id: "starters-title", class: "list-title", text: "Start from one of these" }),
      h("ul", { class: "workflow-list" }, catalog.starters.map((s) =>
        h("li", { class: "workflow-card", "data-starter": s.name },
          h("div", { class: "workflow-main" }, h("strong", { text: s.name }),
            h("div", { class: "muted" }, s.steps.map((x) => title(x.tool)).join(" → ")),
            h("div", { class: "muted", text: s.about })),
          h("button", { type: "button", class: "btn small", text: "Use", "aria-label": `Use ${s.name}`,
                        onclick: () => show("batch_process", { ...s, options: {}, retype: [] }) })))));
  }

  // --- watched folders (Python's watch.py) --------------------------------------------------

  let watched = {};                // by workflow id, as Python last said
  let watchTimer = null;

  function menuName() {
    const n = Object.values(watched).filter((w) => w.watching).length;
    return n ? `My workflows (watching ${n})` : "My workflows";
  }

  // Keep asking while any folder is watched, wherever in the app the user is.
  function keepWatching(now) {
    if (!now || now.error) return;
    watched = now;
    const item = document.querySelector("#menu button[data-view=saved]");
    if (item) item.textContent = menuName();
    for (const card of document.querySelectorAll("[data-watch-status]")) card.show();
    const any = Object.values(watched).some((w) => w.watching);
    if (any && !watchTimer) {
      watchTimer = setInterval(async () => keepWatching(await api.watching().catch(() => null)), WATCH_EVERY_MS);
    } else if (!any && watchTimer) {
      clearInterval(watchTimer);
      watchTimer = null;
    }
  }

  // The button that turns watching on and off, and what it has done: [button, status].
  function watchWidget(wf) {
    const button = h("button", { type: "button", class: "btn small", "data-watch": "", onclick: async () => {
      button.disabled = true;
      const on = !(watched[wf.id] && watched[wf.id].watching);
      const got = await api.watch_workflow(wf.id, on).catch(() => ({ error: "Paperboy couldn't watch it" }));
      button.disabled = false;
      if (got.watching) keepWatching(got.watching);
      if (got.error) { status.replaceChildren(h("div", { class: "bad", text: got.error })); shown = null; }
    } });
    const status = h("div", { "data-watch-status": "", role: "status" });
    let shown = null;
    status.show = () => {
      const w = watched[wf.id], on = Boolean(w && w.watching);
      const now = JSON.stringify(w || null);
      if (now === shown) return;                 // so what's open in it stays open
      shown = now;
      button.textContent = on ? "Stop watching" : "Watch folder";
      button.setAttribute("aria-label", `${on ? "Stop watching" : "Watch"} the folder of ${wf.name}`);
      const open = status.querySelector("details[open]");
      const files = w ? w.files : [];
      const count = (s) => files.filter((f) => f.status === s).length;
      const said = !on ? null : w.running ? "Watching: running on a new PDF…"
        : files.length ? `Watching: ${count("done")} of ${files.length} new ${files.length === 1 ? "PDF" : "PDFs"} done`
        : "Watching: PDFs you add to the folder are run on their own while Paperboy is open, now and each time you open it.";
      status.replaceChildren(...[
        said ? h("div", { class: "watching", text: said }) : null,
        w && w.error ? h("div", { class: "bad", text: w.error }) : null,
        w && w.unfinished.length ? h("div", { class: "muted", "data-unfinished": "", text: `Waiting for ${w.unfinished.map(basename).join(", ")}: ${w.unfinished.length === 1 ? "it looks" : "they look"} unfinished, as a file still being copied does. If not, Run now runs ${w.unfinished.length === 1 ? "it" : "them"}.` }) : null,
        files.length ? h("details", { open: Boolean(open) }, h("summary", { text: "What it did" }),
          workflowResult({ output_dir: w.output_dir, files, watched: true, done: count("done"),
                           no_matches: count("no_matches"), failed: count("failed"), not_run: 0 })) : null,
      ].filter(Boolean));
    };
    status.show();
    return [button, status];
  }

  function savedCard(wf, title, reply) {
    const where = wf.options.folder
      ? `${wf.options.folder}${wf.options.recursive ? " and its subfolders" : ""}` : null;
    const card = h("li", { class: "workflow-card", "data-saved": wf.name });
    const sharing = h("div", { class: "sharing" });
    function ask() {                         // deleting asks first, in place
      const sure = h("span", { class: "row" },
        h("span", { text: `Delete “${wf.name}”?` }),
        h("button", { type: "button", class: "btn small danger", "data-confirm-delete": "", text: "Delete",
                      onclick: async () => {
                        const got = await api.delete_workflow(wf.id).catch(() => ({ error: "Paperboy couldn't delete it" }));
                        if (got.error) { note.textContent = got.error; note.className = "bad"; actions.replaceChildren(...buttons); return; }
                        showSaved();
                      } }),
        h("button", { type: "button", class: "btn small", text: "Keep it", onclick: () => actions.replaceChildren(...buttons) }));
      actions.replaceChildren(sure);
      sure.querySelector("button").focus();
    }
    // One that can run by itself, and replaces nothing, can watch its folder; one that
    // stopped by itself says why.
    const [watch, watchStatus] = wf.quick && !wf.options.overwrite && !wf.reviews || watched[wf.id] ? watchWidget(wf) : [null, null];
    const buttons = [
      !wf.problem && wf.quick ? h("button", { type: "button", class: "btn primary small", "data-run": "",
                                              text: "Run now", "aria-label": `Run ${wf.name} now`,
                                              onclick: () => { show("batch_process", wf); run(); } }) : null,
      watch,
      h("button", { type: "button", class: "btn small", "data-open": "", text: "Open",
                    "aria-label": `Open ${wf.name}`, onclick: () => show("batch_process", wf) }),
      h("button", { type: "button", class: "btn small", "data-share": "", text: "Share",
                    "aria-label": `Share ${wf.name}`, onclick: () => sharePanel(wf, sharing) }),
      h("button", { type: "button", class: "btn small", "data-delete": "", text: "Delete",
                    "aria-label": `Delete ${wf.name}`, onclick: ask }),
    ].filter(Boolean);
    const actions = h("div", { class: "row" }, buttons);
    const note = h("div", { class: wf.problem ? "bad" : "muted",
                            text: wf.problem || (wf.retype.length ? `You'll type the password for ${wf.retype.join(" and ")} when you run it.`
                                                 : where ? "" : "Choose its PDFs when you run it.") });
    card.append(h("div", { class: "workflow-main" },
      h("strong", { text: wf.name }),
      h("div", { class: "muted" }, wf.steps.map((s) => title(s.tool)).join(" → ")),
      where ? h("div", { class: "muted", text: `Runs on ${where}${!wf.options.overwrite ? ": only the PDFs it hasn't done yet" : wf.options.output_dir ? "" : ", replacing the results of earlier runs"}` }) : null,
      wf.options.output_dir ? h("div", { class: "muted", "data-saves-into": "",
                                         text: `Saves into ${wf.options.output_dir}${wf.options.overwrite ? ", replacing files already there: open it to run" : ""}` })
        : h("div", { class: "muted", "data-saves-into": "", text: `Saves into ${resultsFolder(wf)}` }),
      wf.options.name_pattern ? h("div", { class: "muted", text: `Names results ${wf.options.name_pattern}` }) : null,
      wf.reviews ? h("div", { class: "muted", "data-reviews": "", text: "Asks you what to redact in each PDF, so it can't watch a folder" }) : null,
      note.textContent ? note : null),
      actions, watchStatus || "", sharing);
    return card;
  }

  function collect() {
    const args = {};
    let ok = true;
    for (const w of current.widgets) {
      w.error(null);
      let v;
      try { v = w.get(); } catch (e) { w.error(e.message); ok = false; continue; }
      if (v === undefined) {
        if (w.field.required && !w.el.hidden) { w.error("Required"); ok = false; }
        continue;
      }
      args[w.field.name] = v;
    }
    if (current.screen.replaceable && current.replace.checked) args.overwrite = true;
    if (!ok) {
      const err = document.querySelector("#screen .error:not([hidden])");
      if (err) {
        const details = err.closest("details");
        if (details) details.open = true;
        err.closest(".field").scrollIntoView({ block: "center" });
      }
    }
    return ok ? args : null;
  }

  // Run what's on the screen; with *again* ({result, only}), only the PDFs of an earlier
  // result that weren't done, with the form as it is now (a password corrected, say).
  async function run(again) {
    if (!current || current.runBtn.disabled) return;   // one run at a time
    const args = collect();
    if (!args) return;
    if (again && again.only) args.only = again.only;
    if (again && again.tried) args.tried = again.tried;
    const { screen, runBtn, status } = current;
    if (current.saved) args.workflow = current.saved.id;   // its results go in its own folder
    const here = current;
    runBtn.disabled = true;
    status.replaceChildren(h("div", { class: "working" }, h("span", { class: "spinner", "aria-hidden": "true" }),
                             h("span", { text: "Working…" })));
    const watch = screen.tool === "batch_process" ? watchProgress(status) : null;
    let reply;
    try { reply = await api.run(screen.tool, args); }
    catch (e) { reply = { error: "Paperboy couldn't run this tool" }; }
    if (watch) clearInterval(watch);
    if (current !== here) return;          // the user moved on to another tool
    runBtn.disabled = false;
    if (again && again.tried && reply.result) {
      status.replaceChildren(trialResult(reply.result, again.tried, args));
      status.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    if (screen.tool === "batch_process" && reply.result) reply.result.ran = JSON.stringify(args.steps);
    if (again && again.only && reply.result) reply.result = combined(again.result, reply.result);
    status.replaceChildren(reply.error ? failure(reply.error) : success(reply.result, screen));
    if (again && again.only && reply.error) status.append(workflowResult(again.result));   // still so
    status.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  // A workflow says how far it has got: "3 of 12: name.pdf", with a bar.
  function watchProgress(status) {
    const bar = h("progress", { max: "1", value: "0", "aria-label": "Workflow progress" });
    const text = h("span", { text: "Starting…" });
    const stop = h("button", { type: "button", class: "btn small", "data-stop": "", text: "Stop",
      onclick: async () => {
        stop.disabled = true;
        text.textContent = STOPPING;
        const r = await api.stop_workflow().catch(() => null);
        if (!r || !r.stopping) stop.disabled = false;
      } });
    status.replaceChildren(h("div", { class: "working workflow" },
      h("span", { class: "spinner", "aria-hidden": "true" }), text, bar, stop));
    const review = h("div", { "aria-live": "off" });               // what a Redact step found, while it asks
    status.append(review);
    let asking = false, reviewing = null;
    return setInterval(async () => {
      if (asking) return;
      asking = true;
      const p = await api.workflow_progress().catch(() => null);
      if (p && p.review && !text.isConnected) {
        if (!p.stopping) await api.stop_workflow().catch(() => null);   // nobody is left to ask
      } else if (p && p.review && p.review !== reviewing && !p.stopping) {
        reviewing = p.review;
        const panel = await reviewPanel(p.review, p.message).catch(() => null);
        if (panel) { review.replaceChildren(panel); panel.focus(); panel.scrollIntoView({ block: "start" }); }
        else reviewing = null;                 // asked for again at the next look
      } else if (p && !p.review || p && p.stopping) {
        reviewing = null;
        review.replaceChildren();
      }
      asking = false;
      if (!p || !p.total || !text.isConnected) return;
      text.textContent = p.stopping ? STOPPING : p.done < p.total ? p.message : "Finishing…";
      bar.max = p.total;
      bar.value = p.done;
    }, PROGRESS_EVERY_MS);
  }

  // What a workflow's Redact step found in the PDF it's on (Python's reviewer.py): the user
  // unticks what should stay, adds what it doesn't recognise, and goes on.
  async function reviewPanel(token, name) {
    const reply = await api.workflow_review(token);
    if (reply.error) return null;              // answered or stopped meanwhile
    const r = reply.result;
    const search = { findings: r.findings, ticked: new Set(r.findings.map((f) => f.id)) };
    const status = h("p", { class: "find-status", role: "status" });
    const items = foundItems(null, counted, (n) => api.workflow_review_page(token, n));
    const wordId = id("review-word");
    const word = h("input", { class: "input", id: wordId, type: "text", maxlength: "200", autocomplete: "off",
                              placeholder: "A name, an address, an account number",
                              onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } } });
    const addBtn = h("button", { type: "button", class: "btn", "data-review-add": "", text: "Find it too", onclick: add });
    const said = h("div", { class: "help", role: "status" });
    const keep = h("button", { type: "button", class: "btn", "data-review-skip": "", text: "Skip this PDF",
                               title: "Remove nothing and save no copy of it", onclick: () => go(null) });
    const goBtn = h("button", { type: "button", class: "btn primary", "data-review-go": "", onclick: async () => {
      // A word typed but not looked for yet is looked for first, and shown.
      if (word.value.trim() && word.value !== lookedFor) { await add(); return; }
      go([...search.ticked].sort((a, b) => a - b));
    } });
    let lookedFor = "";

    function counted() {
      const n = search.findings.length, k = search.ticked.size, w = r.pages_without_text;
      items.tools.hidden = !n;
      goBtn.textContent = k ? `Remove ${plural(k, "item")} and go on`
        : r.more ? "Keep these and go on" : "Save no copy and go on";
      keep.hidden = !k && !r.more;
      status.textContent = (r.more ? "Taking those out brought more to light. " : "") +
        (n ? `${plural(n, "item")} found; ${k} to be removed.` : "Nothing was found.") +
        (w.length ? ` ${w.length === 1 ? `Page ${w[0]} has` : `Pages ${w.slice(0, 10).join(", ")}${w.length > 10 ? " and more" : ""} have`} ` +
                    "no text to search (a scan?)." : "");
    }

    function busy(on) { [word, addBtn, keep, goBtn].forEach((el) => { el.disabled = on; }); }

    async function add() {
      if (!word.value.trim()) { word.focus(); return; }
      busy(true);
      said.className = "help";
      said.textContent = "Looking…";
      lookedFor = word.value;
      const got = await api.workflow_review_add(token, word.value).catch(() => ({ error: "Paperboy couldn't look for it" }));
      busy(false);
      if (got.error) { said.className = "help bad"; said.textContent = got.error; word.focus(); return; }
      const found = got.result.findings;
      said.textContent = found.length ? `Found in ${plural(found.length, "more place")}. The PDFs after this one are searched for it too.`
        : got.result.listed.length ? "It's part of what's in the list, which is ticked."
        : got.result.places ? "It's being removed already." : "It isn't in the text of the pages searched here. The PDFs after this one are searched for it too.";
      for (const f of found) { search.findings.push(f); search.ticked.add(f.id); }
      got.result.listed.forEach((n) => search.ticked.add(n));      // asked for, so it goes
      items.set(search);
      counted();
      if (found.length) { word.value = ""; items.pages.go(found[0].page); }
      word.focus();
    }

    async function go(approved) {
      busy(true);
      const got = await api.workflow_review_done(token, approved).catch(() => ({ error: "Paperboy couldn't go on" }));
      if (got.error) { busy(false); said.className = "help bad"; said.textContent = got.error; }
      else panel.replaceChildren(h("p", { class: "muted", text: "Going on…" }));
    }

    const panel = h("section", { class: "card findings", "data-review": "", tabindex: "-1", "aria-label": `Check what goes from ${name}` },
      h("h2", { text: `Check what goes from ${name.replace(/^\d+ of \d+: /, "")}` }),
      h("p", { class: "muted", text: "Untick what should stay. What you remove also goes from the PDF's title, " +
        "bookmarks, comments and form values, with anything else of these kinds there; a comment or form field goes whole if part of it does. Leaving this screen stops the workflow." }),
      h("div", { class: "find-bar" }, status), items.tools, items.list,
      h("div", { class: "field" }, h("label", { class: "label", for: wordId, text: "Remove something else too" }),
        h("div", { class: "row" }, word, addBtn), said),
      h("div", { class: "area-bar" }, items.pages.where), items.pages.pane,
      h("div", { class: "actions" }, keep, goBtn));
    items.set(search);
    counted();
    // Once it's on the screen, where the pages can be measured.
    requestAnimationFrame(() => {
      items.pages.show({ path: token, pages: null });
      if (r.findings.length) items.pages.go(r.findings[0].page);
    });
    return panel;
  }

  // --- results --------------------------------------------------------------------------

  function failure(message) {
    return h("div", { class: "callout bad", role: "alert" },
             h("h2", { text: "That didn't work" }), h("div", { text: message }));
  }

  function savedRow(path, isFolder) {
    return h("div", { class: "saved" },
      h("code", { text: path }),
      h("button", { type: "button", class: "btn small", text: isFolder ? "Open folder" : "Open",
                    onclick: () => api.open(path) }),
      h("button", { type: "button", class: "btn small", text: "Show in Finder",
                    onclick: () => api.reveal(path) }));
  }

  // The steps tried on one PDF: its first page before and after, and the copy to open.
  function trialResult(result, tried, args) {
    const f = result.files[0];
    const done = f.status === "done";
    const picture = (path, password, label) => {
      const img = h("img", { alt: `${label}: first page`, hidden: true });
      const none = h("div", { class: "muted", text: "No preview" });
      api.thumbnail(path, password || null).then((src) => {
        if (src) { img.src = src; img.hidden = false; none.remove(); }
      }).catch(() => {});
      return h("figure", {}, img, none, h("figcaption", { text: label }));
    };
    const next = h("button", { type: "button", class: "btn small", "data-try-next": "", text: "Try another PDF",
                               onclick: () => run({ tried: [...tried, f.input] }) });
    const said = f.status === "no_matches" ? noMatches(f) : f.error || "It was stopped";
    const unsure = isUnsure(f);
    return h("div", { class: `callout ${done ? unsure ? "warn" : "good" : f.status === "failed" ? "bad" : "warn"}`, "data-trial": "" },
      h("h2", { text: done ? `Tried on ${basename(f.input)}` : `Tried on ${basename(f.input)}: ${f.status === "failed" ? "it failed" : "no copy was made"}` }),
      done ? h("div", { class: "trial" }, picture(f.input, args.password, "Before"), picture(f.output, args.password, "After")) : h("p", { text: said }),
      stillThere(f),
      h("p", { text: done ? "This copy is temporary, and nothing was saved in your folder. If it looks right, click Run workflow."
                          : "Nothing was saved in your folder." }),
      h("div", { class: "row" },
        done ? h("button", { type: "button", class: "btn small", text: "Open the copy", onclick: () => api.open(f.output) }) : null,
        next));
  }

  // An earlier result with some of its PDFs run again: each PDF as it now stands.
  function combined(before, now) {
    // Each result keeps the folder and the steps of its own run: the form may have
    // changed in between.
    const from = (run) => run.files.map((f) => ({ folder: run.output_dir, ran: run.ran, ...f }));
    const fresh = new Map(from(now).map((f) => [f.input, f]));
    const files = from(before).map((f) => fresh.get(f.input) || f);
    const count = (s) => files.filter((f) => f.status === s).length;
    const folders = [...new Set(files.filter((f) => f.output).map((f) => f.folder))];
    const ran = new Set(files.filter((f) => f.status !== "skipped").map((f) => f.ran));
    return { ...now, files, folders: folders.length ? folders : [now.output_dir], mixed: ran.size > 1, done: count("done"), no_matches: count("no_matches"),
             failed: count("failed"), not_run: count("not_run"), skipped: count("skipped") };
  }

  // The button that runs again the PDFs that failed and those not reached.
  function againButton(result) {
    const left = result.files.filter((f) => f.status === "failed" || f.status === "not_run");
    if (!left.length) return null;
    const text = !result.not_run ? `Retry ${left.length} failed`
      : !result.failed ? `Run the other ${left.length}` : `Retry failed and run the rest (${left.length})`;
    return h("div", { class: "again" }, h("button", { type: "button", class: "btn", "data-again": "", text,
      onclick: () => run({ result, only: left.map((f) => f.input) }) }));
  }

  // Why a saved workflow left a PDF out (Python's done.py).
  const LEFT_OUT = {
    done: "Already done",
    changed: "Not run again: this PDF changed after its result was saved",
    steps: "Not run again: its result was saved before the workflow's steps changed",
    other: "Not run: another file is where its result goes",
  };

  // A PDF a redaction found nothing in, and which step that was.
  function noMatches(f) {
    const chose = /You (kept everything that was found|skipped this PDF)/.exec(f.error || "");
    if (chose) {
      return `${chose[0]}, so no copy was saved.` +
             (f.earlier_output ? " The copy from an earlier run is still there, as it was." : "");
    }
    const step = /^Step (\d+)/.exec(f.error || "");
    return `No matches for step ${step ? step[1] : 1}: what it looks for isn't in the text of the pages ` +
           "it searched, so no copy was saved." +
           (f.earlier_output ? " The copy from an earlier run is still there, as it was." : "");
  }

  // What a redaction couldn't rule out: words on a scanned page are a picture, and words
  // may be in the file's title or comments when they aren't on its pages.
  function isUnsure(f) {
    return Boolean((f.pages_without_text || []).length || (f.found_in || []).length ||
                   f.attachments_not_searched || f.elsewhere_unchecked);
  }

  function stillThere(f) {
    const scans = f.pages_without_text || [], places = f.found_in || [];
    const attached = f.attachments_not_searched || 0;
    const said = [];
    if (scans.length) {
      const shown = scans.slice(0, 10).join(", ") + (scans.length > 10 ? ` and ${scans.length - 10} more` : "");
      said.push(`${scans.length === 1 ? `Page ${shown} has` : `Pages ${shown} have`} no text to search (a scan?), ` +
        "so what you asked to redact could still be there. Add Make text searchable (OCR) before the redaction, or box them in Redact.");
    }
    if (places.length) said.push(`What you asked to redact is elsewhere in the file: ${places.join(", ")}.`);
    if (f.elsewhere_unchecked) said.push("Its title, bookmarks, comments and form values couldn't be checked.");
    if (attached) {
      said.push(`${attached === 1 ? "Its attached file" : `Its ${attached} attached files`} can't be searched. ` +
        "Remove hidden data takes attachments out.");
    }
    return said.length ? h("div", { class: "callout warn small", "data-still-there": "", text: said.join(" ") }) : null;
  }

  const SHOWN_FILES = 100;     // PDFs of a result listed at first

  // A workflow's results: how many were done, and each PDF's.
  function workflowResult(result) {
    const files = Array.isArray(result.files) ? result.files : [];
    const skipped = files.filter((f) => f.status === "skipped");
    const before = skipped.filter((f) => f.why === "done").length;
    const stale = skipped.length - before;       // a result is there, and not of these
    const n = files.length - skipped.length;
    const said = [n || !skipped.length
      ? `${result.done} of ${n} ${skipped.length ? "new " : ""}${n === 1 ? "PDF" : "PDFs"} done`
      : "Nothing new to run"];
    if (result.no_matches) said.push(`${result.no_matches} with no matches`);
    if (before) said.push(`${before} already done`);
    if (stale) said.push(`${stale} not run again`);
    if (result.failed) said.push(`${result.failed} failed`);
    if (result.not_run) said.push(`${result.not_run} not run`);
    const unsure = files.filter(isUnsure).length;
    // Of many, those to look at come first, and the rest are drawn when asked for.
    // (A watched folder's list is short, and drawn again with each PDF: it stays whole.)
    const many = files.length > SHOWN_FILES && !result.watched;
    const fine = (f) => !isUnsure(f) && (f.status === "done" || (f.status === "skipped" && f.why === "done"));
    const order = many ? [...files.filter((f) => !fine(f)), ...files.filter(fine)] : files;
    const row = (f) => h("tr", { "data-status": f.status },
      h("td", { text: basename(f.input) }),
      h("td", {}, f.status === "no_matches"
        ? h("span", { class: "muted", text: noMatches(f) })
        : f.status === "done"
        ? h("span", {}, h("span", { class: "ok", text: "Saved " }),
            h("button", { type: "button", class: "btn small", text: "Open",
                          "aria-label": `Open the result of ${basename(f.input)}`,
                          onclick: () => api.open(f.output) }))
        : f.status === "skipped"
        ? h("span", {}, h("span", { class: "muted", text: LEFT_OUT[f.why] + " " }),
            f.output ? h("button", { type: "button", class: "btn small", text: "Open",
                                     "aria-label": `Open the earlier result of ${basename(f.input)}`,
                                     onclick: () => api.open(f.output) }) : null)
        : h("span", { class: f.status === "failed" ? "bad" : "muted",
                      text: f.status === "failed" ? f.error || "Failed" : "Not run" }),
        stillThere(f)));
    const body = h("tbody", {}, (many ? order.slice(0, SHOWN_FILES) : order).map(row));
    const more = many ? h("div", { class: "row", "data-more": "" },
      h("span", { class: "muted", text: `${SHOWN_FILES} of ${files.length.toLocaleString()} PDFs are listed, any to look at first.` }),
      h("button", { type: "button", class: "btn small", text: "Show all", onclick: () => {
        const next = body.children.length;
        body.append(...order.slice(next).map(row));
        more.remove();
        const first = body.children[next];
        first.tabIndex = -1;                    // so that a row without a button takes the focus
        (first.querySelector("button") || first).focus();
      } })) : null;
    return h("div", {},
      h("div", { class: `callout ${result.failed || result.not_run || stale || unsure || (result.no_matches && !result.done) ? "warn" : "good"}` },
        h("h2", { text: said.join(", ") }),
        result.stopped ? h("p", { text: `${result.stopped}, so the rest weren't run.` }) : null,
        stale ? h("p", { "data-stale": "", text: `${stale === 1 ? "One PDF's result is" : `${stale} PDFs' results are`} ` +
          "from before something changed (see below). To run " + (stale === 1 ? "it" : "them") +
          ' again, tick "Replace files that already exist": that runs every PDF.' }) : null,
        unsure ? h("p", { "data-unsure": "", text: `Check ${unsure === 1 ? "1 PDF" : `${unsure} PDFs`} before sharing: ` +
          "what you asked to redact could still be in " + (unsure === 1 ? "it" : "them") + " (see below)." }) : null,
        result.done || skipped.length ? [h("div", {}, "Saved in:"),
          ...(result.folders || [result.output_dir]).map((folder) => savedRow(folder, true))] : null,
        result.mixed ? h("p", { "data-mixed": "", text: "The steps were changed between these runs, so the PDFs " +
          "run again had the steps as they are now, and the others didn't." }) : null,
        result.watched ? null : againButton({ ...result, files })),
      h("div", { class: "table-wrap" }, h("table", { class: "result-table workflow-files" },
        h("thead", {}, h("tr", {}, h("th", { text: "PDF" }), h("th", { text: "Result" }))),
        body)), more);
  }

  function success(result, screen) {
    if (screen.tool === "batch_process" && result && typeof result === "object") {
      return workflowResult(result);
    }
    if (result === null || typeof result !== "object") {
      return h("div", { class: "callout good" }, h("h2", { text: "Done" }), h("div", { text: String(result) }));
    }
    const searched = ["pages_searched", "match_count", "matches", "matches_truncated", "pages_without_text"];
    if (screen.tool === "redact_sensitive_data" && result.redaction && typeof result.redaction === "object") {
      // The redaction was of the items found, not a search of its own: its search's figures
      // (and the file, said above) say nothing.
      const redaction = Object.fromEntries(Object.entries(result.redaction)
        .filter(([k]) => !searched.includes(k) && k !== "output"));
      result = { ...result, redaction };
    }
    const head = [];
    if (typeof result.output === "string") head.push(h("div", {}, "Saved as:"), savedRow(result.output, false));
    if (typeof result.output_dir === "string") head.push(h("div", {}, "Saved in:"), savedRow(result.output_dir, true));
    const skip = new Set(["output", "output_dir", "path", "pictures"]);
    if (screen.tool === "redact_pdf" && result.pages_searched === 0) {
      // Only boxes were drawn: nothing was searched, so the search's figures say nothing.
      searched.forEach((k) => skip.add(k));
    }
    const body = details(result, skip);
    const pics = Array.isArray(result.pictures) && result.pictures.length
      ? [h("h3", { text: "What changed" }),
         h("div", { class: "pictures" }, result.pictures.map((src, i) =>
           h("img", { src, alt: `Differences, picture ${i + 1}` })))]
      : [];
    return h("div", {},
      h("div", { class: "callout good" }, h("h2", { text: head.length ? "Done" : "Here's what Paperboy found" }), head),
      h("div", { class: "details" }, body, pics));
  }

  function isScalar(v) { return v === null || ["string", "number", "boolean"].includes(typeof v); }

  function scalarText(v, key) {
    if (v === null) return "—";
    if (typeof v === "boolean") return v ? "Yes" : "No";
    if (typeof v === "number") return /bytes$/.test(key || "") ? size(v) : v.toLocaleString();
    return String(v);
  }

  function details(obj, skip) {
    const dl = h("dl");
    const sections = [];
    for (const [key, v] of Object.entries(obj)) {
      if (skip && skip.has(key)) continue;
      if (typeof v === "string" && (v.length > LONG_TEXT || v.includes("\n"))) {
        sections.push(h("h3", { text: humanize(key) }), textBox(v));
      } else if (isScalar(v)) {
        dl.append(h("dt", { text: humanize(key) }), h("dd", { text: scalarText(v, key) }));
      } else if (Array.isArray(v)) {
        if (!v.length) { dl.append(h("dt", { text: humanize(key) }), h("dd", { class: "muted", text: "None" })); continue; }
        if (v.every(isScalar)) {
          const shown = v.slice(0, MAX_LIST).map((x) => (typeof x === "string" && /[\\/]/.test(x) ? basename(x) : scalarText(x)));
          const more = v.length > MAX_LIST ? ` and ${v.length - MAX_LIST} more` : "";
          dl.append(h("dt", { text: humanize(key) }), h("dd", { text: shown.join(", ") + more }));
        } else {
          sections.push(h("h3", { text: `${humanize(key)} (${v.length})` }), table(v));
        }
      } else {
        sections.push(h("h3", { text: humanize(key) }), details(v));
      }
    }
    return h("div", {}, dl.children.length ? dl : null, sections);
  }

  function table(rows) {
    const cols = [];
    for (const r of rows.slice(0, 50)) {
      if (r && typeof r === "object" && !Array.isArray(r)) {
        for (const k of Object.keys(r)) if (!cols.includes(k)) cols.push(k);
      }
    }
    if (!cols.length) return textBox(JSON.stringify(rows, null, 2));
    const cell = (v, key) => {
      if (isScalar(v)) {
        const s = scalarText(v, key);
        return typeof v === "string" && /[\\/]/.test(v) && key === "file" ? basename(v) : s;
      }
      if (Array.isArray(v) && v.every(isScalar)) return v.map((x) => scalarText(x)).join(", ");
      const s = JSON.stringify(v);
      return s.length > 160 ? s.slice(0, 157) + "…" : s;
    };
    const body = rows.slice(0, MAX_TABLE_ROWS).map((r) =>
      h("tr", {}, cols.map((c) => h("td", { text: cell(r ? r[c] : null, c) }))));
    return h("div", {},
      h("div", { class: "table-wrap" }, h("table", { class: "result-table" },
        h("thead", {}, h("tr", {}, cols.map((c) => h("th", { text: humanize(c) })))),
        h("tbody", {}, body))),
      rows.length > MAX_TABLE_ROWS ? h("p", { class: "muted", text: `Showing the first ${MAX_TABLE_ROWS} of ${rows.length}.` }) : null);
  }

  function textBox(text) {
    const pre = h("pre", { tabindex: "0", text });
    const btn = h("button", { type: "button", class: "btn small", text: "Copy", onclick: () => {
      const done = () => { btn.textContent = "Copied"; setTimeout(() => { btn.textContent = "Copy"; }, 1500); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, () => { selectCopy(pre); done(); });
      } else { selectCopy(pre); done(); }
    } });
    return h("div", { class: "text-out" }, pre, btn);
  }

  function selectCopy(el) {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    try { document.execCommand("copy"); } catch (e) { /* the text stays selected to copy */ }
  }

  // --- files dragged in from the Finder ----------------------------------------------
  // The page learns only names; Python learns the paths and calls paperboy.dropped.

  function takers() {
    return current ? current.widgets.filter((w) => w.add) : [];
  }

  function dropped(paths) {
    document.body.classList.remove("dragging");
    const all = takers();
    if (!all.length) {
      // Dropped on the welcome page: open the tool that takes them.
      const pdfs = paths.every((p) => /\.pdf$/i.test(p));
      const imgs = paths.every((p) => /\.(png|jpe?g|gif|bmp|tiff?|webp)$/i.test(p));
      show(pdfs ? (paths.length > 1 ? "merge_pdfs" : "pdf_info") : imgs ? "images_to_pdf" : "convert_to_pdf");
      if (!takers().length) return;
      return dropped(paths);
    }
    let target = all.find((w) => w.field.name === dropTarget);
    if (!target) target = all.find((w) => w.field.kind === "files") ||
                          all.find((w) => w.files().length === 0) || all[0];
    dropTarget = null;
    target.add(target.field.kind === "files" ? paths : paths.slice(0, 1));
  }

  function watchDrags() {
    let depth = 0;
    const external = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
    document.addEventListener("dragenter", (e) => {
      if (!external(e)) return;
      depth++;
      document.body.classList.add("dragging");
    });
    document.addEventListener("dragleave", (e) => {
      if (!external(e)) return;
      if (--depth <= 0) { depth = 0; document.body.classList.remove("dragging"); }
    });
    document.addEventListener("dragover", (e) => {
      e.preventDefault();               // nothing dropped here may open in the window
      if (!external(e)) return;
      const zone = e.target.closest && e.target.closest("[data-drop]");
      document.querySelectorAll(".drop.over").forEach((z) => z !== zone && z.classList.remove("over"));
      if (zone) { zone.classList.add("over"); dropTarget = zone.getAttribute("data-drop"); }
    });
    document.addEventListener("drop", (e) => {
      e.preventDefault();               // a dropped link or page must not open in the window
      depth = 0;
      document.body.classList.remove("dragging");
      document.querySelectorAll(".drop.over").forEach((z) => z.classList.remove("over"));
    });
  }

  // --- updates --------------------------------------------------------------------------

  // When Paperboy runs from its git checkout and a newer version is on GitHub, a green
  // icon shows at the top right; it opens a screen saying what the update brings, and
  // nothing changes until "Update now" is clicked there (see update.py). Choosing a tool
  // instead leaves the update for later.
  let offer = null;               // what update_check found: {target, count, changes, ...}
  let updateNote = null;          // what the update screen last said: {text, error, done}

  async function lookForUpdate() {
    let found;
    try { found = await api.update_check(); } catch (e) { return; }
    if (!found || found.state !== "available") return;
    offer = found;
    const icon = document.getElementById("update-icon");
    icon.addEventListener("click", showUpdate);
    icon.hidden = false;
    document.body.classList.add("updatable");
  }

  function leaveUpdate() {
    document.getElementById("update-icon").removeAttribute("aria-current");
  }

  function showUpdate() {
    current = null;
    viewing = null;
    renderMenu(document.getElementById("search").value);
    document.getElementById("update-icon").setAttribute("aria-current", "page");
    const short = (commit) => String(commit || "").slice(0, 7);
    const which = (version, commit, date) => [version, short(commit), date]
      .filter(Boolean).join(" · ");
    const more = offer.count - offer.changes.length;
    const status = h("p", { class: "update-status", role: "status" });
    const now = h("button", { type: "button", class: "btn primary", text: "Update now" });
    function say(note) {
      updateNote = note;
      status.className = "update-status" + (note.error ? " error" : "");
      status.textContent = note.text;
      now.disabled = !!(note.busy || note.done);
      now.textContent = note.done ? "Updated" : note.busy ? "Updating…"
        : note.error ? "Try again" : "Update now";
    }
    now.addEventListener("click", async () => {
      say({ text: "Updating Paperboy. This can take a minute.", busy: true });
      const reply = await api.update_apply(offer.target)
        .catch(() => ({ error: "The update didn't finish; Paperboy is as it was" }));
      if (reply.error) say({ text: reply.error, error: true });
      else say({ done: true, text: reply.restarting ? "Updated. Paperboy is restarting…"
        : "Updated. Close Paperboy and open it again to use the new version." });
    });
    if (updateNote) say(updateNote);
    document.getElementById("screen").replaceChildren(h("div", { class: "update-screen" },
      h("h1", { text: "A new version of Paperboy is ready" }),
      h("p", { class: "summary", text: "Nothing changes until you click Update now. To " +
                                       "keep this version for now, choose a tool on the left." }),
      h("dl", { class: "versions" },
        h("dt", { text: "This version" }), h("dd", { text: which(catalog.version, offer.head) }),
        h("dt", { text: "New version" }),
        h("dd", { text: which(offer.version, offer.target, offer.date) })),
      h("h2", { text: `What's new (${offer.count} change${offer.count === 1 ? "" : "s"})` }),
      h("ul", { class: "changes" }, offer.changes.map((c) => h("li", { text: c })),
        more > 0 ? h("li", { class: "muted", text: `and ${more} more` }) : null),
      h("div", { class: "actions" }, now), status));
    document.getElementById("main").focus();
  }

  // The window couldn't open the updated app itself (window.py's restart); *log* holds
  // what the new version printed if it quit as it started.
  function reopenByHand(log) {
    if (!offer) return;
    updateNote = { done: true, error: !!log, text: log
      ? `Updated, but the new version didn't open. Close Paperboy and open it again; if it still won't open, what it said is in ${log}.`
      : "Updated. Close Paperboy and open it again to use the new version." };
    showUpdate();
  }

  // --- start ----------------------------------------------------------------------------

  async function start() {
    api = window.pywebview.api;
    catalog = await api.catalog();
    document.getElementById("version").textContent = `Version ${catalog.version}`;
    const search = document.getElementById("search");
    search.addEventListener("input", () => renderMenu(search.value));
    search.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();             // or the key goes on to what gets the focus
        const first = document.querySelector("#menu button");
        if (first) first.click();
      }
    });
    document.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") { e.preventDefault(); search.focus(); search.select(); }
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && current) { e.preventDefault(); run(); }
    });
    watchDrags();
    welcome();
    keepWatching(await api.watching().catch(() => null));   // those on when it was last open
    lookForUpdate();
  }

  window.paperboy = { dropped, show, welcome, showUpdate, reopenByHand };
  if (window.pywebview && window.pywebview.api && window.pywebview.api.catalog) start();
  else window.addEventListener("pywebviewready", start, { once: true });
})();
