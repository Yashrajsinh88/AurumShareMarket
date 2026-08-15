from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

EXCLUDED_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".next",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "coverage",
    "htmlcov",
    "node_modules",
    "playwright-report",
    "test-results",
}
EXCLUDED_NAMES = {".env", ".env.production"}
EXCLUDED_SUFFIXES = {
    ".cer",
    ".crt",
    ".db",
    ".key",
    ".log",
    ".p12",
    ".pem",
    ".pfx",
    ".pyc",
    ".sqlite",
    ".sqlite3",
    ".tsbuildinfo",
}
PATTERNS = {
    "private_key": re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    "aws_access_key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "github_token": re.compile(r"\bgh[oprsu]_[A-Za-z0-9_]{30,}\b"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "jwt_token": re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
    ),
    "slack_token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
}


def candidate_files(root: Path) -> list[Path]:
    candidates: list[Path] = []
    for directory, child_directories, file_names in os.walk(root):
        child_directories[:] = [
            name for name in child_directories if name not in EXCLUDED_DIRECTORIES
        ]
        for name in file_names:
            path = Path(directory) / name
            if (
                path.name in EXCLUDED_NAMES
                or path.suffix.casefold() in EXCLUDED_SUFFIXES
            ):
                continue
            candidates.append(path)
    return sorted(candidates)


def scan(root: Path) -> tuple[int, list[dict[str, object]]]:
    findings: list[dict[str, object]] = []
    files = candidate_files(root)
    for path in files:
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line_number, line in enumerate(content.splitlines(), start=1):
            for rule, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append(
                        {
                            "path": path.relative_to(root).as_posix(),
                            "line": line_number,
                            "rule": rule,
                        }
                    )
    return len(files), findings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scan source-control candidates without printing matched values."
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.root.resolve()
    file_count, findings = scan(root)
    print(
        json.dumps(
            {
                "status": "CLEAR" if not findings else "FINDINGS",
                "files_scanned": file_count,
                "findings": findings,
                "matched_values": "not_displayed",
            },
            sort_keys=True,
        )
    )
    return 0 if not findings else 2


if __name__ == "__main__":
    raise SystemExit(main())
