"""The privacy gate must catch identifiers and secrets. Test values are built at
runtime so the literals never appear in the repository text."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("privacy_scan", Path(__file__).resolve().parent.parent / "scripts" / "privacy_scan.py")
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)

PESEL = "440514" + "01359"                    # textbook example, valid checksum
NIP = "12345" + "63218"                       # textbook example, valid checksum
IBAN = "61" + "1090" + "1014" + "0000" + "0712" + "1981" + "2874"
CARD = "4" + "1" * 15
TOKEN = "gh" + "p_" + "A" * 36


def labels(text, deny=()):
    return {f[1] for f in ps.scan_text("x", text, set(), list(deny))}


def test_checksums():
    assert ps.pesel_ok(PESEL) and not ps.pesel_ok(PESEL[:-1] + "0")
    assert ps.nip_ok(NIP) and not ps.nip_ok(NIP[:-1] + "9")
    assert ps.iban_pl_ok(IBAN)
    assert ps.luhn_ok(CARD)


def test_detects_identifiers_and_secrets():
    found = labels(f"pesel {PESEL} nip {NIP} konto PL{IBAN} karta {CARD} {TOKEN}")
    assert {"PESEL", "NIP", "PL account number", "card number (Luhn)", "github token"} <= found


def _full_scan(monkeypatch, tmp_path, text, *flags):
    """`--all` on a one-file tree, no private denylist, as on a public CI runner."""
    (tmp_path / "a.md").write_text(text, encoding="utf-8")
    monkeypatch.setattr(ps, "ROOT", tmp_path)
    monkeypatch.setattr(ps, "ALLOW", tmp_path / "none.txt")
    monkeypatch.setattr(ps, "tracked_files", lambda: ["a.md"])
    monkeypatch.setattr(ps, "denylist_path", lambda: None)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setattr(ps.sys, "argv", ["privacy_scan.py", "--all", *flags])
    return ps.main()


def test_public_ci_scan_without_denylist(monkeypatch, tmp_path):
    clean = "Invented invoice A1/9/2026, 100.00 PLN"
    assert _full_scan(monkeypatch, tmp_path, clean) == 1                     # owner's push: no list = no check
    assert _full_scan(monkeypatch, tmp_path, clean, "--no-denylist") == 0    # public CI: said out loud, passes
    assert _full_scan(monkeypatch, tmp_path, f"nip {NIP}", "--no-denylist") == 1   # identifiers still block


def test_denylist_and_clean_text():
    assert "private denylist term" in labels("Faktura dla Kowalski", deny=["kowalski"])
    assert labels("Revenue 12345.67 PLN, invoice A1/9/2026, date 2026-09-02") == set()
