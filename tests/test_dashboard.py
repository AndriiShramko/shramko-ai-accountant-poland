"""Dashboard: one local page from the ledger, accounts masked, served on 127.0.0.1 only.
Synthetic data only."""
import threading
import urllib.request
from datetime import date

import pytest

from shramko_ksiegowy import dashboard as D
from shramko_ksiegowy import ledger as L
from test_ledger import REGISTER, STATE

# Invented account numbers (not valid Polish IBANs) in an invented secrets note.
TAX_ACC = "11 2222 3333 4444 5555 6666 7701"
ZUS_ACC = "22 3333 4444 5555 6666 7777 8802"
NOTE = f"""# secrets
| Тип | Значение |
|---|---|
| **Mikrorachunek podatkowy** (PIT, VAT) | `{TAX_ACC}` |
| Konto ZUS (NRS) | `{ZUS_ACC}` |
"""


@pytest.fixture
def setup(tmp_path, monkeypatch):
    note = tmp_path / "secrets.md"
    note.write_text(NOTE, encoding="utf-8")
    config = {"secrets_note": str(note), "accounts": {"tax": "Mikrorachunek podatkowy", "zus": "Konto ZUS"}}
    monkeypatch.setenv("SHRAMKO_KSIEGOWY_CONFIG", str(tmp_path / "no-config.yaml"))
    home = tmp_path / "ledger"
    with L.Ledger(home, write=True) as led:
        led.import_register(REGISTER, "2026-09", state=STATE)
        led.run_close("2026-09")
        led.add_payment("2026-03", "pit", "PIT 03 arrears + interest", "401", "2026-10-21", "tax")
        led.add_decision("VAT", "carry-over P_62 from the August UPO?", period="2026-09", due_date="2026-10-23")
    return home, config, tmp_path


def test_masking():
    assert D.mask(TAX_ACC) == "•••• 7701"
    assert D.mask("12") == "••••"


def test_read_accounts_never_returns_the_number(setup):
    _, config, _ = setup
    acc = D.read_accounts(config)
    assert acc["tax"] == {"label": "Mikrorachunek podatkowy", "masked": "•••• 7701"}
    assert acc["zus"]["masked"] == "•••• 8802"
    assert TAX_ACC not in repr(acc) and "1122223333" not in repr(acc).replace(" ", "")


def test_page_content(setup):
    home, config, tmp_path = setup
    path = D.build(tmp_path / "site", home, "en", date(2026, 10, 20), config)
    page = path.read_text(encoding="utf-8")
    for needle in ("Deadlines this month", "How much, where, by when", "2026-09", "PIT advance (skala)",
                   "885", "1 970", "1 381,74", "PIT 03 arrears + interest", "•••• 7701", "•••• 8802",
                   "carry-over P_62 from the August UPO?", "2026-10-26", "in 1 d", "default-src 'none'"):
        assert needle in page, needle
    digits = "".join(c for c in page if c.isdigit())
    for acc in (TAX_ACC, ZUS_ACC):                                       # negative control: no full number
        assert "".join(c for c in acc if c.isdigit()) not in digits
    assert "<script" not in page.lower() and "http://" not in page and "https://" not in page
    assert "<h3>2026-03</h3>" not in page          # a period known only from a payment is not a book period
    assert "PIT 03 arrears + interest 2026-03" not in page   # own label, no period appended


def test_overdue_and_paid_states(setup):
    home, config, tmp_path = setup
    with L.Ledger(home, write=True) as led:
        pid = led.current_payments()[0]["id"]
        led.mark_paid(pid, "2026-10-21")
        led.add_payment("2026-09", "zus", "ZUS 09", "1380.84", "2026-10-20", "zus")
    page = D.build(tmp_path / "site", home, "ru", date(2026, 10, 22), config).read_text(encoding="utf-8")
    assert "оплачено 2026-10-21" in page and "просрочено" in page and "книга #" in page


def test_refuses_output_inside_git(setup):
    home, config, tmp_path = setup
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(L.LedgerError, match="git worktree"):
        D.build(tmp_path / "repo" / "site", home, "en", date(2026, 10, 20), config)


def test_server_is_loopback_only(setup):
    home, config, tmp_path = setup
    site = tmp_path / "site"
    D.build(site, home, "en", date(2026, 10, 20), config)
    server = D.make_server(site, 0)
    assert server.server_address[0] == "127.0.0.1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        body = urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/", timeout=5).read().decode("utf-8")
        assert "How much, where, by when" in body
    finally:
        server.shutdown()
        server.server_close()
