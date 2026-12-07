"""Paperboy.app's program: see paperboy.app.bundle for what it runs."""
import sys

from paperboy.app.bundle import entry

if __name__ == "__main__":
    sys.exit(entry(sys.argv[1:]))
