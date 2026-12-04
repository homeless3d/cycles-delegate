#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Adds `SPDX-License-Identifier: Apache-2.0` and a copyright line to project source files that lack
an SPDX line. Idempotent. Usage: tools/add_spdx.py [--check]   (--check only lists offenders)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
COPYRIGHT = "Copyright 2026 The Hou_CyclesDelegate authors"
SLASH = {".cpp", ".h", ".hh"}
HASH = {".py", ".sh"}

def files():
    for sub in ("src", "tools", "tests"):
        for p in (ROOT / sub).rglob("*"):
            if p.is_file() and p.suffix in SLASH | HASH and "out" not in p.parts:
                yield p

def main():
    check = "--check" in sys.argv
    bad = 0
    for p in files():
        text = p.read_text()
        if "SPDX-License-Identifier" in text:
            continue
        bad += 1
        if check:
            print(p.relative_to(ROOT))
            continue
        if p.suffix in SLASH:
            header = f"// SPDX-License-Identifier: Apache-2.0\n// {COPYRIGHT}\n\n"
            p.write_text(header + text)
        else:
            lines = text.splitlines(keepends=True)
            keep = lines[:1] if lines and lines[0].startswith("#!") else []
            rest = lines[len(keep):]
            header = [f"# SPDX-License-Identifier: Apache-2.0\n", f"# {COPYRIGHT}\n"]
            p.write_text("".join(keep + header + rest))
    print(f"{bad} file(s) {'lack' if check else 'updated: lacked'} an SPDX header")
    return 1 if (check and bad) else 0

sys.exit(main())
