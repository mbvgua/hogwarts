#!/usr/bin/env python3
"""
compile the application's SCSS into src/static/css/main.css.

The project uses the Dart Sass binary installed globally (via pnpm), not the
libsass Python wheel. The entrypoint is src/static/scss/main.scss, which imports
the partials for components, pages and motion.

usage:
    python -m scripts.styling            # compile once
    python -m scripts.styling --watch    # rebuild on change (Ctrl-C to stop)

The compiled CSS is committed to the repository on purpose, so a fresh clone
runs without needing this script at all.

If Sass is missing, install it globally:
    pnpm add -g sass
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCSS_ENTRY = ROOT / "src" / "static" / "scss" / "main.scss"
CSS_TARGET = ROOT / "src" / "static" / "css" / "main.css"

# pnpm's global bin directory is not always on PATH (for example in a fresh
# shell before `pnpm setup` has been sourced), so fall back to its usual spot.
SASS_FALLBACKS = (
    Path.home() / ".local" / "share" / "pnpm" / "sass",
    Path.home() / ".local" / "bin" / "sass",
)


def find_sass() -> str | None:
    found = shutil.which("sass")
    if found:
        return found

    for candidate in SASS_FALLBACKS:
        if candidate.is_file():
            return str(candidate)

    return None


def compile_once(sass: str) -> int:
    CSS_TARGET.parent.mkdir(parents=True, exist_ok=True)

    if not SCSS_ENTRY.is_file():
        print(f"scss entrypoint not found: {SCSS_ENTRY}", file=sys.stderr)
        return 1

    command = [
        sass,
        str(SCSS_ENTRY),
        str(CSS_TARGET),
        "--no-source-map",
        "--style=compressed",
    ]

    result = subprocess.run(command, cwd=ROOT)
    if result.returncode == 0:
        size = CSS_TARGET.stat().st_size if CSS_TARGET.exists() else 0
        print(f"[ok]   {SCSS_ENTRY.relative_to(ROOT)} -> {CSS_TARGET.relative_to(ROOT)} ({size:,} bytes)")
    else:
        print("[FAIL] sass returned a non-zero exit code", file=sys.stderr)

    return result.returncode


def watch(sass: str) -> int:
    CSS_TARGET.parent.mkdir(parents=True, exist_ok=True)

    if not SCSS_ENTRY.is_file():
        print(f"scss entrypoint not found: {SCSS_ENTRY}", file=sys.stderr)
        return 1

    print(f"watching {SCSS_ENTRY.relative_to(ROOT)}, Ctrl-C to stop")
    command = [
        sass,
        "--no-source-map",
        "--style=compressed",
        "--watch",
        f"{SCSS_ENTRY}:{CSS_TARGET}",
    ]

    try:
        return subprocess.run(command, cwd=ROOT).returncode
    except KeyboardInterrupt:
        print("\nstopped")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="compile the SCSS stylesheets")
    parser.add_argument(
        "--watch", action="store_true", help="rebuild whenever a file changes"
    )
    args = parser.parse_args()

    sass = find_sass()
    if not sass:
        print(
            "Dart Sass was not found on PATH.\n"
            "Install it globally with:\n"
            "    pnpm add -g sass\n",
            file=sys.stderr,
        )
        return 1

    return watch(sass) if args.watch else compile_once(sass)


if __name__ == "__main__":
    raise SystemExit(main())
