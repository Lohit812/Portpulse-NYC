"""Release QA: broken relative links, missing anchors and missing referenced artifacts in Markdown.

    uv run python scripts/check_links.py          # exit code 1 if anything is broken

Checks every tracked-style Markdown file outside .venv, data/ and caches:
  * [text](relative/path#anchor): the target exists; for .md targets the anchor matches a heading;
  * inline code paths such as `reports/research/...md` or `docs/...`: the file or folder exists
    (paths with wildcards, braces, placeholders or <...> are skipped; data/ paths are not checked,
    because raw data are not in Git).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", "data", "__pycache__", ".git", ".pytest_cache", ".ruff_cache", "node_modules"}
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
CODE = re.compile(r"`((?:reports|docs|configs|scripts|src|app|geofences|tests)/[^`\s]+)`")
PREFIXES = ("http://", "https://", "mailto:", "computer://")


def slug(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def anchors(md: Path) -> set[str]:
    out, seen = set(), {}
    for line in md.read_text(errors="ignore").splitlines():
        m = re.match(r"^#{1,6}\s+(.*)", line)
        if m:
            s = slug(m.group(1))
            n = seen.get(s, 0)
            out.add(s if n == 0 else f"{s}-{n}")
            seen[s] = n + 1
    return out


def md_files() -> list[Path]:
    return sorted(p for p in ROOT.rglob("*.md") if not (set(p.relative_to(ROOT).parts) & SKIP_DIRS))


def check() -> list[str]:
    problems = []
    for md in md_files():
        text = md.read_text(errors="ignore")
        rel = md.relative_to(ROOT)
        for target in LINK.findall(text):
            if target.startswith(PREFIXES) or target.startswith("#") and not target[1:]:
                continue
            path, _, anchor = target.partition("#")
            dest = md if not path else (md.parent / path).resolve()
            if not dest.exists():
                problems.append(f"{rel}: broken link -> {target}")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                problems.append(f"{rel}: missing anchor -> {target}")
        for code in CODE.findall(text):
            if any(c in code for c in "*{}<>$|") or "…" in code or "..." in code:
                continue
            p = code.rstrip(".,;:)")
            if not (ROOT / p).exists() and not (ROOT / p.split("::")[0]).exists():
                problems.append(f"{rel}: referenced path does not exist -> `{code}`")
    return problems


if __name__ == "__main__":
    probs = check()
    print("\n".join(probs) if probs else f"OK: {len(md_files())} Markdown files, no broken links or missing paths")
    sys.exit(1 if probs else 0)
