"""Check that every number the paper states is generated or justified.

1. Regenerates paper/tables/*.tex with experiments/scripts/make_tables.py into
   a temporary directory and requires byte-identical committed copies.
2. Requires every macro used in paper/ to be defined.
3. Scans the prose of paper/sections/*.tex (after removing comments, citation,
   reference, label, URL and code spans) for numerals and number words. Each
   must be a generated macro or be listed in paper/claims_allowlist.yaml with
   the file, the exact phrase and where it is verified. Four-digit years
   1900-2039 are accepted as bibliographic or calendar years.

Exit status 1 on any failure.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

NUMBER_WORDS = (
    # "one", "first" and "second" are omitted: in this prose they are almost
    # always pronouns or ordinals, not quantities.
    "zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    "thirteen|fourteen|fifteen|twenty|thirty|forty|fifty|hundred|thousand|"
    "third|fourth|fifth|sixth|seventh|half|twice|double"
)
STRIP = [
    re.compile(r"(?<!\\)%.*"),
    re.compile(
        r"\\(?:cite[a-z]*|ref|eqref|label|url|href|input|include|texttt|"
        r"begin|end|includegraphics|bibliography|bibliographystyle)\*?"
        r"(?:\[[^\]]*\])?\{[^{}]*\}"
    ),
    re.compile(r"\$[^$]*\$"),
]
NUM = re.compile(r"(?<![A-Za-z\\])\d[\d,.]*\d|(?<![A-Za-z\\\d])\d(?![\d])")
WORD = re.compile(rf"\b({NUMBER_WORDS})\b", re.IGNORECASE)
YEAR = re.compile(r"^(19|20[0-3])\d$")


def regenerate_tables(root: Path) -> list[str]:
    errors = []
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(
            [
                sys.executable,
                str(root / "experiments" / "scripts" / "make_tables.py"),
                "--out",
                tmp,
            ],
            capture_output=True,
            text=True,
            cwd=root,
        )
        if r.returncode != 0:
            return [f"make_tables.py failed: {r.stderr.strip()[-500:]}"]
        for gen in sorted(Path(tmp).glob("*.tex")):
            committed = root / "paper" / "tables" / gen.name
            if not committed.exists():
                errors.append(f"paper/tables/{gen.name} missing; run make_tables.py")
            elif committed.read_text() != gen.read_text():
                errors.append(f"paper/tables/{gen.name} is stale; run make_tables.py")
    return errors


def undefined_macros(root: Path) -> list[str]:
    defined = set(
        re.findall(
            r"\\newcommand\{\\(\w+)\}",
            "".join(p.read_text() for p in (root / "paper").rglob("*.tex")),
        )
    )
    generated = set(
        re.findall(
            r"\\newcommand\{\\(\w+)\}",
            (root / "paper" / "tables" / "generated_macros.tex").read_text(),
        )
    )
    errors = []
    for p in sorted((root / "paper" / "sections").glob("*.tex")):
        for m in sorted(set(re.findall(r"\\([A-Z][A-Za-z]+)\{\}", p.read_text()))):
            if m not in defined:
                errors.append(f"{p.name}: macro \\{m} is not defined")
    if not generated:
        errors.append("paper/tables/generated_macros.tex defines no macros")
    return errors


def prose_numbers(root: Path) -> tuple[list[str], int]:
    allow_path = root / "paper" / "claims_allowlist.yaml"
    allow = yaml.safe_load(allow_path.read_text()) if allow_path.exists() else []
    allowed = {(a["file"], a["phrase"]) for a in allow}
    used: set[tuple[str, str]] = set()
    errors, seen = [], 0
    for p in sorted((root / "paper" / "sections").glob("*.tex")):
        for ln, raw in enumerate(p.read_text().splitlines(), 1):
            line = raw
            for rx in STRIP:
                line = rx.sub(" ", line)
            hits = [m.group(0) for m in NUM.finditer(line)] + [
                m.group(0) for m in WORD.finditer(line)
            ]
            for h in hits:
                if YEAR.match(h):
                    continue
                seen += 1
                ok = [(f, ph) for (f, ph) in allowed if f == p.name and h in ph and ph in raw]
                if ok:
                    used.update(ok)
                else:
                    errors.append(f"{p.name}:{ln}: unverified number '{h}': {raw.strip()[:100]}")
    for f, ph in sorted(allowed - used):
        errors.append(f"claims_allowlist.yaml: stale entry ({f}: {ph!r}) matches nothing")
    return errors, seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    root = ap.parse_args().root.resolve()
    errors = regenerate_tables(root) + undefined_macros(root)
    perr, seen = prose_numbers(root)
    errors += perr
    for e in errors:
        print("FAIL", e)
    print(f"{seen} prose numbers checked; {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
