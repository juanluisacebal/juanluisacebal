#!/usr/bin/env python3
"""Rewrites the deploy badges block of README.md from badges/list.tsv.

The block sits between the <!-- BADGES:START --> and <!-- BADGES:END --> markers.
Exit code 0 always; prints "changed" when README.md was modified.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
START, END = "<!-- BADGES:START -->", "<!-- BADGES:END -->"
OWNER = sys.argv[1] if len(sys.argv) > 1 else "juanluisacebal"
SELF = sys.argv[2] if len(sys.argv) > 2 else "juanluisacebal"

rows = [l.split("\t") for l in (ROOT / "badges/list.tsv").read_text().splitlines() if l.strip()]
if not rows:
    sys.exit("badges/list.tsv is empty: not touching README.md")

lines = [
    f"[![{bid}](https://raw.githubusercontent.com/{OWNER}/{SELF}/output/badges/{bid}.svg)]"
    f"(https://github.com/{OWNER}/{repo}/actions/workflows/{wf})"
    for bid, _label, repo, wf in rows
]

readme = ROOT / "README.md"
text = readme.read_text()
head, sep, rest = text.partition(START)
_, sep2, tail = rest.partition(END)
if not sep or not sep2:
    sys.exit("README.md has no BADGES:START/END markers")

new = head + START + "\n" + "\n".join(lines) + "\n" + END + tail
if new != text:
    readme.write_text(new)
    print("changed")
