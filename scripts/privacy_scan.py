"""Privacy gate: block commits/pushes that would leak a taxpayer's personal data.

Checks the staged diff (default) or given files for:
  * secrets: API keys, OAuth/GitHub tokens, private keys, KSeF tokens, JWTs;
  * Polish identifiers: PESEL (checksum-validated), NIP (checksum-validated),
    Polish IBAN / 26-digit account numbers, payment card numbers (Luhn);
  * a PRIVATE DENYLIST of words (names, clients, addresses, amounts) that lives
    OUTSIDE the repository — path in env SHRAMKO_PRIVACY_DENYLIST (one term per
    line, '#' comments). The list itself is never committed.

Allowlist: values in scripts/privacy_allowlist.txt (public facts the author chose
to publish, e.g. the author's public contact e-mail) are ignored.

Usage:
  python scripts/privacy_scan.py            # scan staged changes (pre-commit)
  python scripts/privacy_scan.py --all      # scan every tracked file (pre-push)
  python scripts/privacy_scan.py --all --no-denylist
                                            # public CI: a runner never holds the private
                                            # list, so only identifiers, secrets and file
                                            # types are checked, and the output says so
Exit code 1 = findings; nothing is printed in full — only a masked preview.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOW = ROOT / "scripts" / "privacy_allowlist.txt"

SECRET_PATTERNS = {
    "github token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b",
    "anthropic/openai key": r"\bsk-(ant-)?[A-Za-z0-9_\-]{20,}\b",
    "aws key": r"\bAKIA[0-9A-Z]{16}\b",
    "google api key": r"\bAIza[0-9A-Za-z_\-]{35}\b",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "jwt": r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b",
    "telegram bot token": r"\b\d{8,10}:AA[A-Za-z0-9_\-]{30,}\b",
    "assignment of secret": r"(?i)\b(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
}


def _digits(s):
    return [int(c) for c in s if c.isdigit()]


def pesel_ok(s):
    d = _digits(s)
    if len(d) != 11:
        return False
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    return (10 - sum(a * b for a, b in zip(w, d)) % 10) % 10 == d[10]


def nip_ok(s):
    d = _digits(s)
    if len(d) != 10:
        return False
    w = [6, 5, 7, 2, 3, 4, 5, 6, 7]
    c = sum(a * b for a, b in zip(w, d)) % 11
    return c != 10 and c == d[9]


def luhn_ok(s):
    d = _digits(s)
    if not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def iban_pl_ok(s):
    d = "".join(c for c in s if c.isdigit())
    if len(d) != 26:
        return False
    rearranged = d[2:] + "2521" + d[:2]          # 'PL' -> 25 21
    return int(rearranged) % 97 == 1


def mask(v):
    v = v.strip()
    return v[:2] + "…" + v[-2:] if len(v) > 6 else "…"


def load_list(path):
    """Plain list (one term per line) or a Markdown file: then only the lines of
    the fenced block opened with ```denylist are read, so the private terms can
    live inside the owner's encrypted/ignored secrets note."""
    if not path or not Path(path).exists():
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if str(path).lower().endswith(".md"):
        block, inside = [], False
        for line in lines:
            if line.strip().startswith("```denylist"):
                inside = True
                continue
            if inside and line.strip().startswith("```"):
                break
            if inside:
                block.append(line)
        lines = block
    out = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def scan_text(name, text, allow, deny):
    findings = []
    low = text.lower()
    for label, pat in SECRET_PATTERNS.items():
        for m in re.finditer(pat, text):
            if m.group(0) not in allow:
                findings.append((name, label, mask(m.group(0))))
    for m in re.finditer(r"(?<![\d])(\d[\d \-]{8,40}\d)(?![\d])", text):
        raw = m.group(1)
        digits = re.sub(r"\D", "", raw)
        if raw in allow or digits in allow:
            continue
        if len(digits) == 11 and pesel_ok(digits):
            findings.append((name, "PESEL", mask(digits)))
        elif len(digits) == 10 and nip_ok(digits):
            findings.append((name, "NIP", mask(digits)))
        elif len(digits) == 26 and iban_pl_ok(digits):
            findings.append((name, "PL account number", mask(digits)))
        elif 13 <= len(digits) <= 19 and luhn_ok(digits):
            findings.append((name, "card number (Luhn)", mask(digits)))
    for term in deny:
        if term.lower() in low:
            findings.append((name, "private denylist term", mask(term)))
    return findings


def staged_files():
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if p]


def tracked_files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if p]


def denylist_path():
    """Env var first; otherwise a one-line pointer file in the user's home
    (~/.shramko_privacy_denylist_path, UTF-8) — survives shells that mangle
    non-ASCII environment values."""
    p = os.environ.get("SHRAMKO_PRIVACY_DENYLIST")
    if p and Path(p).exists():
        return p
    pointer = Path.home() / ".shramko_privacy_denylist_path"
    if pointer.exists():
        return pointer.read_text(encoding="utf-8").strip()
    return None


# Only these file types may live in the repo. Anything else (pdf, xlsx, sqlite,
# docx, archives, statements) is blocked outright — real documents never belong here.
TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".toml", ".ini", ".cfg", ".xsd",
                 ".cff", ".sh", ".ps1", ".js", ".ts", ".css", ".html", ""}
BINARY_ALLOWED = {".webp", ".png", ".svg"}           # documentation images only (author photo, diagrams)
TEXT_NAMES = {"LICENSE", "LICENSE-docs", "NOTICE", ".gitignore", ".gitattributes", "pre-commit", "pre-push"}


def staged_blob(rel):
    """The staged content (what will actually be committed), not the working file."""
    out = subprocess.run(["git", "show", f":{rel}"], cwd=ROOT, capture_output=True, check=True)
    return out.stdout


def main():
    allow = set(load_list(ALLOW))
    path = denylist_path()
    deny = load_list(path)
    full = "--all" in sys.argv
    files = tracked_files() if full else staged_files()
    findings = []
    for rel in files:
        p = ROOT / rel
        name, suffix = p.name, p.suffix.lower()
        if rel == "scripts/privacy_allowlist.txt":
            continue
        if suffix in BINARY_ALLOWED and rel.startswith("docs/"):
            continue
        if suffix not in TEXT_SUFFIXES and name not in TEXT_NAMES:
            findings.append((rel, f"file type not allowed in the public repo ({suffix or name})", suffix or name))
            continue
        try:
            raw = p.read_bytes() if full else staged_blob(rel)
        except (OSError, subprocess.CalledProcessError):
            continue                                   # deleted in the working tree / index
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            findings.append((rel, "not valid UTF-8 text — cannot be scanned", "bytes"))
            continue
        findings.extend(scan_text(rel, text, allow, deny))
    if not deny and "--no-denylist" in sys.argv:
        print("NOTE: --no-denylist: private term check skipped on purpose; identifiers, secrets "
              "and file types were checked. The owner's pre-push hook runs the full check.", file=sys.stderr)
    elif not deny:
        print("WARNING: private denylist not found or empty — private term check skipped", file=sys.stderr)
        if full or os.environ.get("CI"):
            print("BLOCK: a full scan without the private denylist is not a real check (set SHRAMKO_PRIVACY_DENYLIST)")
            return 1
    for f in findings:
        print(f"BLOCK {f[0]}: {f[1]} [{f[2]}]")
    if findings:
        print(f"{len(findings)} finding(s). Remove them or, if public on purpose, add to scripts/privacy_allowlist.txt.")
        return 1
    print(f"privacy scan clean ({len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
