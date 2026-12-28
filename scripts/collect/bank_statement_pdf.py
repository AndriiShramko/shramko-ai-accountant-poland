"""Collect adapter: bank statements that arrive by e-mail as password-protected PDFs.

Input: a Gmail API message in RAW format saved as JSON ({"raw": base64url}).
Output: every attachment saved to --out, encrypted PDFs decrypted and their text
written next to them (.txt). The password is NEVER printed or logged.

Password sources (first that works):
  --password-env NAME      environment variable holding the password
  --secrets-md FILE --match TEXT
                           a private Markdown note; every `backticked` value on
                           lines containing TEXT is tried (lets the owner keep
                           secrets in one note, outside this repository)

Usage:
  python scripts/collect/bank_statement_pdf.py RAW.json --out DIR --secrets-md NOTE.md --match "statement password"
"""
import argparse
import base64
import email
import json
import os
import re
import sys
from email import policy
from pathlib import Path


def candidate_passwords(args):
    out = []
    if args.password_env and os.environ.get(args.password_env):
        out.append(os.environ[args.password_env])
    if args.secrets_md and args.match:
        for line in Path(args.secrets_md).read_text(encoding="utf-8").splitlines():
            if args.match in line:
                out.extend(re.findall(r"`([^`]+)`", line))
    return out


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--password-env")
    ap.add_argument("--secrets-md")
    ap.add_argument("--match")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = json.loads(Path(args.raw_json).read_text(encoding="utf-8"))
    msg = email.message_from_bytes(base64.urlsafe_b64decode(data["raw"]), policy=policy.default)
    print("subject:", msg["subject"])
    saved = []
    for part in msg.walk():
        name = part.get_filename()
        if name:
            path = out / Path(name).name
            path.write_bytes(part.get_payload(decode=True))
            saved.append(path)
            print("saved:", path.name, path.stat().st_size)
    try:
        import pypdf
    except ImportError:
        print("pypdf is not installed: python -m pip install -r requirements.txt")
        return 2
    passwords = candidate_passwords(args)
    for path in saved:
        if path.suffix.lower() != ".pdf":
            continue
        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted and not any(_try(reader, pw) for pw in passwords):
            print("could not decrypt:", path.name)
            continue
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        path.with_suffix(".txt").write_text(text, encoding="utf-8")
        print("text:", path.with_suffix(".txt").name, len(reader.pages), "pages")
    return 0


def _try(reader, pw):
    try:
        return bool(reader.decrypt(pw))
    except Exception:
        return False


if __name__ == "__main__":
    sys.exit(main())
