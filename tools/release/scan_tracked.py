"""Offline tracked-source check. It never reads .env/credential files or uploads."""
import json
from pathlib import Path
import subprocess
from common.release_security import scan_text


def main():
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode("utf-8").split("\0")
    findings = []
    for name in filter(None, paths):
        path = Path(name)
        parts = set(path.parts)
        if any(p.startswith(".env") for p in path.parts) or parts & {".aws", "media", "materials"} or path.suffix.lower() in {".db", ".sqlite3", ".sqlite", ".pem", ".key"}:
            findings.append({"path": name, "category": "restricted_file_requires_private_review"})
            continue
        if path.suffix.lower() not in {".py", ".md", ".txt", ".json", ".yaml", ".yml", ".sh", ".mjs"} and path.name not in {"Dockerfile", "Procfile"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            findings.append({"path": name, "category": "unreadable_requires_review"})
            continue
        findings.extend({"path": name, **item} for item in scan_text(text))
    print(json.dumps({"findings": findings, "advisory_scan_performed": False, "release_approved": False}, sort_keys=True))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
