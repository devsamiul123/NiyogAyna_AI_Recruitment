"""Check tracked delivery files without printing sensitive content."""
import re
import hashlib
import subprocess
from pathlib import Path


def check(root):
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode("utf-8").split("\0")
    findings = []
    reviewed_fixtures = {"docs/Darun_Studio_Company_Policy.pdf": "07e88225f8f399edc517d536dc64c3777569902ed2804c5bc9343e5b36ea8a4a"}
    private_extensions = {".pdf", ".docx", ".wav", ".webm", ".mp4", ".dump", ".sql", ".key", ".db"}
    credentials = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\bAIza[A-Za-z0-9_-]{35}\b|\bgsk_[A-Za-z0-9]{40,}\b|\bsk-[A-Za-z0-9_-]{40,}\b")
    for name in filter(None, paths):
        path = root / name
        if name in reviewed_fixtures and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == reviewed_fixtures[name]:
            continue
        if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example") or path.suffix.lower() in private_extensions:
            findings.append((name, "private data or credentials file"))
        if path.is_file():
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if credentials.search(content):
                findings.append((name, "possible embedded credential"))
    return findings


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    findings = check(root)
    for name, reason in findings:
        print(f"{name}: {reason}")
    print(f"Repository privacy check: {len(findings)} finding(s). This is a bounded pattern check, not a complete secret audit.")
    raise SystemExit(bool(findings))
