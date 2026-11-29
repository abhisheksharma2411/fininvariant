"""Pre-publication safety checks. Exit non-zero on any finding.

1. No tracked path under private/, and no tracked reference/fault patch under benchmark/.
2. No tracked file listed as a held-out bundle in benchmark/test_metadata/commitments.json.
3. A lightweight secret scan of tracked files (high-signal patterns only; CI also runs gitleaks).
4. No personal or corporate e-mail addresses in tracked files except an explicit allowlist.
5. No assistant co-author trailers in commit messages.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_PATTERNS = {
    "aws_access_key": r"AKIA[0-9A-Z]{16}",
    "github_token": r"gh[pousr]_[A-Za-z0-9]{36,}",
    "stripe_live_key": r"(sk|rk)_live_[A-Za-z0-9]{10,}",
    "stripe_test_key": r"sk_test_[A-Za-z0-9]{10,}",
    "private_key": r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----",
    "slack_token": r"xox[baprs]-[A-Za-z0-9-]{10,}",
    "anthropic_key": r"sk-ant-[A-Za-z0-9_-]{20,}",
    "openai_key": r"sk-[A-Za-z0-9]{40,}",
}
EMAIL = re.compile(r"(?<![\\\w])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_ALLOW = {"noreply@github.com"}
EMAIL_ALLOW_FILES = {
    "CODE_OF_CONDUCT.md",
    "LICENSE",
    "LICENSE-DATA",
    "requirements-dev.lock",
    "paper/references.bib",
    "docs/citation_verification.csv",
}


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [p for p in out.stdout.splitlines() if p]


def main() -> int:
    files = tracked()
    problems: list[str] = []
    for f in files:
        if f.startswith("private/"):
            problems.append(f"held-out path tracked: {f}")
        if f.startswith("benchmark/") and f.endswith(".patch"):
            problems.append(f"patch tracked under benchmark/: {f}")
    cpath = ROOT / "benchmark" / "test_metadata" / "commitments.json"
    if cpath.exists():
        held = {b["task_id"] for b in json.loads(cpath.read_text()).get("bundles", [])}
        for f in files:
            parts = Path(f).parts
            if (
                len(parts) > 2
                and parts[0] == "benchmark"
                and parts[1] == "tasks"
                and parts[2] in held
            ):
                problems.append(f"held-out task tracked: {f}")
    for f in files:
        p = ROOT / f
        if not p.is_file() or p.stat().st_size > 2_000_000:
            continue
        try:
            text = p.read_text()
        except UnicodeDecodeError:
            continue
        for name, pat in SECRET_PATTERNS.items():
            if re.search(pat, text):
                problems.append(f"possible {name} in {f}")
        if f not in EMAIL_ALLOW_FILES:
            for m in EMAIL.findall(text):
                if m not in EMAIL_ALLOW and not m.endswith(
                    ("@example.com", "@users.noreply.github.com")
                ):
                    problems.append(f"e-mail address in {f}: {m}")
    log = subprocess.run(
        ["git", "log", "--all", "--format=%B"], cwd=ROOT, capture_output=True, text=True
    ).stdout
    if re.search(r"(?im)^co-authored-by:.*(claude|anthropic)", log):
        problems.append("assistant co-author trailer found in git history")
    for p in problems:
        print("FAIL", p)
    print(
        f"checked {len(files)} tracked files: {'OK' if not problems else f'{len(problems)} problem(s)'}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
