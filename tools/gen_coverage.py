#!/usr/bin/env python3
"""Regenerates the test-scene table of docs/karma_parity.md from tests/scenes/*/.

The feature matrix at the top of the page is written by hand (state, milestone and the scenes that
cover each row). Everything between the BEGIN/END markers is generated: one row per scene directory,
with the description taken from the first comment block of scene.usda (falling back to the header
comment of check.py), and the kind of expectation derived from the wording of those comments.

    python3 tools/gen_coverage.py            # rewrite the generated section
    python3 tools/gen_coverage.py --check    # exit 1 if it is stale, or the matrix and the scenes disagree

--check also fails when a scene named in the matrix does not exist, and when a scene appears in no
matrix row, so a new scene cannot be added (or removed) without touching the page. Needs no Houdini.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "tests" / "scenes"
PAGE = ROOT / "docs" / "karma_parity.md"
BEGIN = "<!-- BEGIN GENERATED SCENES (tools/gen_coverage.py) -->"
END = "<!-- END GENERATED SCENES -->"
SCENE_RE = re.compile(r"(?<![/\w])M\d\d_[A-Za-z0-9_]+(?!\w|\.hip)")


def comment_block(path, skip_header):
    """First contiguous run of comment lines, joined into one sentence-ish string."""
    block = []
    for i, line in enumerate(path.read_text().splitlines()):
        stripped = line.strip()
        if i == 0 and stripped.startswith("#usda"):
            continue
        if stripped.startswith("#"):
            block.append(stripped.lstrip("#").strip())
        elif block:
            break
    text = " ".join(block)
    if skip_header:
        text = re.sub(r"^hython check:\s*", "", text)
    return text


def first_sentence(text, limit=190):
    text = re.sub(r"\s+", " ", text).strip()
    m = re.match(r"(.+?\.)(\s|$)", text)
    out = m.group(1) if m else text
    return (out[: limit - 1] + "…") if len(out) > limit else out


def expectation(*texts):
    """Where the expected values come from, judged from the comments (heuristic, see the page)."""
    blob = " ".join(texts)
    if re.search(r"measured (with|by rendering|against) Karma|Karma[- ]measured|Karma H2\d (measures|writes)|values? (from|measured with) Karma", blob, re.I):
        return "Karma"
    if re.search(r"analytic", blob, re.I):
        return "analytic"
    if "Karma" in blob:
        return "Karma-informed"
    return "assertion"


def scene_rows():
    rows = []
    for d in sorted(p for p in SCENES.iterdir() if p.is_dir()):
        usda = d / "scene.usda"
        check = d / "check.py"
        if not usda.exists():
            continue
        scene_text = comment_block(usda, False)
        check_text = comment_block(check, True) if check.exists() else ""
        desc = first_sentence(scene_text or check_text or "(no comment in scene.usda or check.py)")
        rows.append({
            "name": d.name,
            "milestone": d.name.split("_")[0],
            "desc": desc.replace("|", "\\|"),
            "check": "yes" if check.exists() else "no",
            "basis": expectation(scene_text, check_text),
        })
    return rows


def generated_section(rows):
    out = [BEGIN, "",
           f"{len(rows)} scenes. `Expected values` is derived from the wording of the comments in `scene.usda` / `check.py` "
           "(`Karma` = measured with Karma H21, `analytic` = closed-form value, `Karma-informed` = Karma is mentioned but the "
           "assertion is analytic or coverage, `assertion` = coverage / pixel assertions only). Regenerate with "
           "`python3 tools/gen_coverage.py`.", "",
           "| Scene | Milestone | check.py | Expected values | What it renders |",
           "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| [{r['name']}](../tests/scenes/{r['name']}/) | {r['milestone']} | {r['check']} | {r['basis']} | {r['desc']} |")
    out += ["", END]
    return "\n".join(out)


def main():
    check = "--check" in sys.argv[1:]
    page = PAGE.read_text()
    if BEGIN not in page or END not in page:
        sys.exit(f"{PAGE} lacks the generated-section markers")
    head, rest = page.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    rows = scene_rows()
    new_page = head + generated_section(rows) + tail

    existing = {r["name"] for r in rows}
    in_matrix = set(SCENE_RE.findall(head))
    problems = []
    for name in sorted(in_matrix - existing):
        problems.append(f"matrix names a scene that does not exist: {name}")
    for name in sorted(existing - in_matrix):
        problems.append(f"scene not referenced by any matrix row: {name}")

    if check:
        if new_page != page:
            problems.append("generated section is stale: run python3 tools/gen_coverage.py")
        for p in problems:
            print("FAIL", p)
        if not problems:
            print(f"OK: {len(rows)} scenes, matrix references {len(in_matrix)}")
        sys.exit(1 if problems else 0)

    PAGE.write_text(new_page)
    print(f"wrote {PAGE.relative_to(ROOT)}: {len(rows)} scenes")
    for p in problems:
        print("WARN", p)


if __name__ == "__main__":
    main()
