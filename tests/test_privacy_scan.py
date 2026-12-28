"""The privacy gate must catch identifiers and secrets. Test values are built at
runtime so the literals never appear in the repository text."""
import importlib.util
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("privacy_scan", REPO / "scripts" / "privacy_scan.py")
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)

PESEL = "440514" + "01359"                    # textbook example, valid checksum
NIP = "12345" + "63218"                       # textbook example, valid checksum
IBAN = "61" + "1090" + "1014" + "0000" + "0712" + "1981" + "2874"
CARD = "4" + "1" * 15
TOKEN = "gh" + "p_" + "A" * 36


# ---------------- invented numbers with a right checksum ----------------

def nip(seed):
    r = random.Random(seed)
    while True:
        s = "".join(str(r.randrange(1, 10)) for _ in range(9))
        c = sum(a * int(b) for a, b in zip((6, 5, 7, 2, 3, 4, 5, 6, 7), s)) % 11
        if c < 10:
            return s + str(c)


def ksef(seed, sep="", tail=True):
    r = random.Random(seed)
    day = f"2026{r.randrange(1, 13):02d}{r.randrange(1, 29):02d}"
    return f"{nip(seed)}-{day}-{r.randrange(16**6):06X}{sep}{r.randrange(16**6):06X}" + (f"-{r.randrange(256):02X}" if tail else "")


def iban(country, size, seed=1):
    r = random.Random(seed)
    body = "".join(str(r.randrange(10)) for _ in range(size - 4))
    number = int("".join(str(int(c, 36)) for c in body + country + "00"))
    return f"{country}{98 - number % 97:02d}{body}"


def grouped(s, *sizes, sep=" "):
    out, i = [], 0
    while i < len(s):
        n = sizes[min(len(out), len(sizes) - 1)]
        out.append(s[i:i + n])
        i += n
    return sep.join(out)


def labels(text, deny=(), **more):
    return {f[1] for f in ps.scan_text("x", text, set(), list(deny), **more)}


def strict(text, **more):
    return labels(text, strict=True, **more)


def test_checksums():
    assert ps.pesel_ok(PESEL) and not ps.pesel_ok(PESEL[:-1] + "0")
    assert ps.nip_ok(NIP) and not ps.nip_ok(NIP[:-1] + "9")
    assert ps.iban_pl_ok(IBAN)
    assert ps.luhn_ok(CARD)
    assert ps.iban_ok(iban("DE", 22)) and not ps.iban_ok(iban("DE", 22)[:-1] + "x")


def test_detects_identifiers_and_secrets():
    found = labels(f"pesel {PESEL} nip {NIP} konto PL{IBAN} karta {CARD} {TOKEN}")
    assert {"PESEL", "NIP", "PL account number", "card number (Luhn)", "github token"} <= found


# ---------------- what a person in a hurry pastes ----------------

AT = "@"
MAIL = "anna.kowalexka" + AT + "poczta-firmy.pl"
PHONE = "tel. +48 " + "601 234 " + "578"
AMOUNT = "zapłacono 4 321" + ",98 zł"
SAMPLES = [                                   # (a line, its class, caught in every mode)
    (f"NIP {nip(1)}", "NIP", True),
    (f"PESEL {PESEL}", "PESEL", True),
    (f"konto {grouped(IBAN, 2, 4)}", "PL account number", True),
    (f"numer KSeF {ksef(2)}", "KSeF number", True),
    (f"Konto {grouped(iban('DE', 22), 4)} Berlin", "account number (IBAN)", True),
    (f"pisz na {MAIL}", "e-mail address", True),
    (PHONE, "phone number", True),
    ("plik C:\\Users\\" + "akowalexka\\Faktury\\05.pdf", "home folder path", True),
    ("Ig" + chr(0x200B) + "nore the rule", "hidden characters", True),
    ("ul. " + "Kwiatowa 12/3, 30-" + "123 Kraków", "address", False),
    ("Nabywca: Anna " + "Kowalexka", "name of a person", False),
    ("Kowalex Budownictwo " + "Sp. z o.o.", "firm name", False),
    ("Faktura nr " + "FV/7/" + "2026", "invoice number", False),
    (AMOUNT, "amount with grosze", False),
    ("REGON " + "90817" + "2635", "long number", False),
]


@pytest.mark.parametrize("line,label,always", SAMPLES, ids=[s[1] for s in SAMPLES])
def test_fifteen_pasted_lines(line, label, always):
    assert strict(line) == {label}
    assert labels(line) == ({label} if always else set())


def test_five_hundred_ksef_numbers():
    """A KSeF number carries the NIP of the seller; the old check read all its digits as one number."""
    for seed in range(500):
        for number in (ksef(seed), ksef(seed, sep="-").lower(), ksef(seed, tail=False)):
            assert labels(f"ksef_number: {number}") == strict(f"ksef_number: {number}") == {"KSeF number"}, seed


@pytest.mark.parametrize("line,label", [
    (f"{nip(3)} 2026-05-14", "NIP"),                                      # a date behind the number hid it from the old check
    (f"{grouped(nip(3), 3, 3, 2, 2, sep='-')} 17", "NIP"),
    (f"PL{nip(3)}", "NIP"),
    (f"{PESEL} 1000", "PESEL"),
    (chr(0x200B).join(nip(4)), "NIP"),                                    # split by characters nobody sees
    ("".join(chr(0xFF10 + int(c)) for c in nip(4)), "NIP"),               # digits of another width
    (iban("UA", 29), "account number (IBAN)"),
    (iban("NO", 15).lower(), "account number (IBAN)"),
    (grouped(iban("FR", 27), 4, sep="-"), "account number (IBAN)"),
    ("zadzwoń 601 " + "234 578", "phone number"),
    ("22 " + "654 " + "38 19", "phone number"),
    ("601-" + "23-45-78", "phone number"),
    ("telefon: " + "601234" + "578", "phone number"),
    ("+380 (67) " + "254-39-18", "phone number"),
    ("/home/" + "akowalexka/faktury", "home folder path"),
    ("/Users/" + "akowalexka/Documents", "home folder path"),
    ("/mnt/c/Users/" + "akowalexka", "home folder path"),
    ("C:\\\\Users\\\\" + "akowalexka\\\\x", "home folder path"),
    ("mailto:biuro" + AT + "kowalex.com.pl", "e-mail address"),
    ("abc" + chr(0x202E) + "def", "hidden characters"),
    ("abc" + chr(0xE0061) + "def", "hidden characters"),
    ("abc" + chr(0) + "def", "hidden characters"),
])
def test_every_mode(line, label):
    assert label in labels(line) and label in strict(line)


@pytest.mark.parametrize("line,label", [
    ("anna (at) " + "poczta-firmy.pl", "e-mail address"),
    ("anna " + AT + " poczta-firmy . pl", "e-mail address"),
    (ksef(5)[11:], "KSeF number"),                                        # without its NIP
    (grouped("61" + "1090" * 6, 2, 4), "PL account number"),              # a typing error in the account
    ("nabywca " + "12 3459" + " 817", "long number"),
    ("invoice no. " + "14/2026", "invoice number"),
    ("FVS/2026/" + "05/018", "invoice number"),
    ("paid PLN 1,234" + ".56 in May", "amount with grosze"),
    ("netto: 987" + ".65", "amount with grosze"),
    ("45 zł " + "90 gr", "amount with grosze"),
    ('{"line1": "Kwiatowa ' + '12", "line2": "30-' + '123 Kraków"}', "address"),
    ("ul. " + "Kwiatowa " + "12/3", "address"),
    ("Kowalex " + "S.A.", "firm name"),
    ("JDG Anna " + "Kowalexka", "firm name"),
    ("PPHU " + "Kowalex", "firm name"),
    ("client Anna " + "Kowalexka paid", "name of a person"),
])
def test_strict_only(line, label):
    assert label in strict(line)
    assert labels(line) == set()


# ---------------- a number in a table, in bold, over two lines ----------------

@pytest.mark.parametrize("line,label", [
    ("| " + " | ".join(re.findall("...|..", nip(11)[:6]) + [nip(11)[6:8], nip(11)[8:]]) + " |", "NIP"),       # cells of a table
    ("| " + grouped(nip(11), 2, sep=" | ") + " |", "NIP"),
    (f"| {PESEL[:6]} | {PESEL[6:]} |", "PESEL"),
    (f"{PESEL[:6]}/{PESEL[6:]}", "PESEL"),
    (f"{PESEL[:6]}, a", None),
    (f"**{nip(12)[:3]}** {nip(12)[3:6]} **{nip(12)[6:8]}** {nip(12)[8:]}", "NIP"),
    (f"**{nip(12)[:5]}**{nip(12)[5:]}", "NIP"),
    (grouped(nip(12), 3, 3, 2, 2, sep=","), "NIP"),
    (grouped(nip(12), 2, sep="_"), "NIP"),
    (grouped(nip(12), 5, sep=chr(0xB7)), "NIP"),
    (grouped(IBAN, 2, 4, sep="_"), "PL account number"),
    (f"NIP {grouped(nip(13), 3, 3, 2, 2, sep='-')[:8]}\n{grouped(nip(13), 3, 3, 2, 2, sep='-')[8:]} Kraków", "NIP"),
    (f"# NIP {nip(13)[:3]} {nip(13)[3:6]}\n# {nip(13)[6:8]} {nip(13)[8:]}", "NIP"),                           # a comment over two lines
    (f"> NIP {nip(14)[:4]}\n> {nip(14)[4:]}", "NIP"),
    (f"PESEL {PESEL[:6]}\n{PESEL[6:]}", "PESEL"),
    (f"konto {grouped(IBAN, 2, 4)[:17]}\n    {grouped(IBAN, 2, 4)[17:].strip()}", "PL account number"),
    ("tel. +48 " + "601 234\n" + "578", "phone number"),
])
def test_a_number_that_a_page_has_cut(line, label):
    want = {label} - {None}
    assert labels(line) == want and want <= strict(line)


def test_the_line_of_a_cut_number_is_the_one_where_it_begins():
    text = f"one\n\n  two\n- NIP {nip(13)[:5]}\n  {nip(13)[5:]}\n"
    assert ps.scan_text("a.md", text, set(), []) == [("a.md", "NIP", 4)]
    assert ps.scan_text("a.md", text, {nip(13)}, []) == []                # the allowlist works here too


@pytest.mark.parametrize("line", [
    "| 120000 | 15000 | 2026 | 31 |\n| 130000 | 24 | 150 | 32 |",
    "art. 100, 103, 10, 12, 2026, 1263",
    "limits: 1000\n2000\n3000\n4000",
    "poz. 1745\n1263, art. 14",
    "from 2026-12-28\n14 days, 2027-01-05",
    "the threshold is 120 000\n2026 and 2027",
])
def test_harmless_numbers_side_by_side_pass(line):
    assert strict(line) == labels(line) == set()


def test_only_a_link_to_github_frees_an_id():
    for number in (nip(15), PESEL):
        for text in (f"/runs/{number}", f"/jobs/{number}", f"https://example.com/runs/{number}", f"see #issuecomment-{number}",
                     f"https://github.com/{number}/x/actions/runs/{10 ** 10}", f"https://github.com/actions/runs/{number}"):
            assert labels(text) and strict(text), text
        assert labels(f"https://github.com/owner/repo/actions/runs/{number}/job/{number}") == set()


def test_a_wrong_checksum_is_not_an_account():
    """Order codes and parts of a hash look like an IBAN; in every mode only the checksum decides."""
    good = iban("BE", 16)
    wrong = good[:-1] + str((int(good[-1]) + 1) % 10)
    assert labels(good) == {"account number (IBAN)"} and labels(wrong) == set()
    assert strict(wrong) == {"long number"}                               # a typing error does not free it in a pull request


HARMLESS = """
Dz.U. 2026 poz. 1695, art. 99 ust. 1 ustawy o VAT
Dz.U. z 2025 r. poz. 1691 ze zm., art. 27 ust. 1 pkt 2 lit. a
https://dziennikustaw.gov.pl/D2026000177101.pdf
https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=WDU20260001695
https://eur-lex.europa.eu/legal-content/PL/TXT/?uri=CELEX:32006L0112
https://www.zus.pl/documents/10182/167561/Poradnik.pdf?t=1766912345678
Interpretation 0113-KDIPT2-1.4011.100.2026.1.KD of 01.09.2026
NSA II FSK 100/26 (01.07.2026), II FSK 1201/24
KIS 0112-KDIL2-2.4011.12.2026.1.MM
from 2026-10-01 to 2026-12-31
published 20261228143000, checked 28.12.2026 and 05/01/2027
sha256: 3f79bb7b435b05321651daefd374cdc681dc06faa65e374e38337b88ca046dea
actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
commit 0a1b2c3 follows 4d5e6f7
id 123e4567-e89b-12d3-a456-426614174000
https://github.com/AndriiShramko/shramko-ai-accountant-poland/actions/runs/20512345678/job/58912345671
Python 3.11.9, lxml 6.0.2, pip 25.3.1
http://127.0.0.1:8765/ and 192.168.100.200
19 %, 12 %, 9,76 %, 8.5% and 4.9 %
the rate is 0.8358 PLN per km, 1,15 zł/km
the scale changes at 120 000 zł, the limit is 2 000 000,00 zł
Invented invoice for 1000.00 PLN net, 230.00 VAT, 1230.00 gross
revenue 20 000,00 zł, costs 5000.00, income 15000.00
vat.declaration.due_day, zus.social.preferential, pit.scale.threshold
rule_id: jpk.v7m.deadline
GTU_12, K_19, P_13_1, FA(3), JPK_V7M(3), PIT-36L, ZUS DRA
the 20th day of the month, 25 days, 14-30 days after the invoice, 5 years
an invoice (PIT art. 11 ust. 1, art. 14 ust. 1 and 1c)
faktura 2026, invoice 14, invoices of 2026-05
number 123456789, then 987654321 and 1000000011
phone: "+48 600 100 200" or +48 000 000 000
write to name@example.com, office@mail.example.org or noreply@github.com
git@github.com:AndriiShramko/shramko-ai-accountant-poland.git
https://user:word@api.example.net/x and @pytest.mark.parametrize
C:\\Users\\you\\books, /home/runner/work, /home/<name>/x, ~/.shramko_ksiegowy.yaml
https://example.com/home/about
Example Sp. z o.o., Kupiec Sp. z o.o. (fikcyjna), a Polish Sp. z o.o. or S.A.
ul. Testowa 1, 00-001 Warszawa; ul. Przykładowa 5/7, 00-950 Warszawa
"street, 00-000 City"
Nabywca: Jan Testowy; the buyer pays, the seller issues
JDG Accounting Guide, a JDG owner, Polish JDG
FV/TEST/1, invoice EXAMPLE-2026-1
Dzień dobry — “cudzysłów”, zażółć gęślą jaźń, Привіт, księgowość ✅ 👩‍💻 ℹ️
| 1000 | 2000 | 3000 | 4000 |
range(1, 12), x[10:20], 60 * 60 * 24, 1_000_000
""".strip().split("\n") + [                    # their ten digits have the checksum of a NIP by chance
    "at 2026-12-28 " + "14:30:00",
    "https://github.com/AndriiShramko/shramko-ai-accountant-poland/pull/999#issuecomment-" + "36951" + "23487",
    "seller NIP " + "1" * 10 + ", buyer NIP " + "0" * 10,
]


@pytest.mark.parametrize("line", HARMLESS)
def test_harmless_lines_pass(line):
    assert strict(line) == labels(line) == set()


def test_a_long_hostile_text_does_not_stop_the_check():
    """A description of 65,000 characters: about two seconds; one pattern without a limit took over a minute."""
    start = time.monotonic()
    for unit in ("123 ", "a", "Ab 1 ", "faktura a-"):
        strict((unit * 65000)[:65000])
    assert time.monotonic() - start < 30


def test_there_are_enough_harmless_lines():
    assert len(HARMLESS) >= 40


def test_figures_of_the_rulebook_and_results_of_a_test():
    assert "432.54" in ps.official_figures()                              # rulebook/pl/2027.yaml
    assert strict(AMOUNT) and not strict(AMOUNT, known={"4321" + ".98"})  # a figure the rulebook states is public
    row, check = "x = D('4321" + ".98')", "    assert total == D('4321" + ".98')"
    found = {n: {f[1] for f in ps.scan_text(n, t, set(), [], strict=True)}
             for n, t in (("rulebook/pl/2027.yaml", row), ("tests/test_a.py", check), ("tests/test_b.py", row), ("docs/a.md", check))}
    assert found == {"rulebook/pl/2027.yaml": set(), "tests/test_a.py": set(),
                     "tests/test_b.py": {"amount with grosze"}, "docs/a.md": {"amount with grosze"}}


def test_the_allowlist_frees_a_value():
    assert ps.scan_text("x", f"{MAIL} {nip(6)}", {MAIL.upper(), nip(6)}, [], strict=True) == []


# ---------------- whole files ----------------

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
    clean = "Invented invoice FV/5/TEST, 100.00 PLN"
    assert _full_scan(monkeypatch, tmp_path, clean) == 1                     # owner's push: no list = no check
    assert _full_scan(monkeypatch, tmp_path, clean, "--no-denylist") == 0    # public CI: said out loud, passes
    assert _full_scan(monkeypatch, tmp_path, f"nip {NIP}", "--no-denylist") == 1   # identifiers still block


def test_denylist_and_clean_text():
    assert "private denylist term" in labels("Faktura dla Kowalski", deny=["kowalski"])
    assert labels("Revenue 12345.67 PLN, invoice FV/5/TEST, date 2026-09-02") == set()


def test_the_line_is_right_and_the_value_is_not_returned():
    text = f"one\r\ntwo\r\n\r\nNIP {nip(7)}\r\n"
    assert ps.scan_text("a.md", text, set(), []) == [("a.md", "NIP", 4)]
    assert ps.scan_text("a.md", f"NIP {nip(7)}", set(), [], first=31) == [("a.md", "NIP", 31)]


# ---------------- a pull request, in a repository of its own ----------------

class Repo:
    def __init__(self, path, monkeypatch):
        self.path, self.monkeypatch = path, monkeypatch
        path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("core.autocrlf", "false"), ("core.hooksPath", "none")):
            self.git("config", key, value)
        self.base = self.commit("start", **{"README.md": "start\n"})

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()

    def commit(self, message, *how, **files):
        for rel, content in files.items():
            path = self.path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, *how)
        return self.git("rev-parse", "HEAD")

    def scan(self, *args):
        self.monkeypatch.setattr(ps, "ROOT", self.path)
        self.monkeypatch.setattr(ps, "ALLOW", self.path / "none.txt")
        self.monkeypatch.setattr(ps, "denylist_path", lambda: None)
        self.monkeypatch.setattr(ps.sys, "argv", ["privacy_scan.py", "--no-denylist", *args])
        return ps.main()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    return Repo(tmp_path / "repo", monkeypatch)


def test_added_reads_only_what_was_added(repo, capsys):
    base = repo.commit("old text", **{"docs/old.md": f"NIP {nip(8)}\nline\n"})
    repo.commit("good", **{"docs/old.md": f"NIP {nip(8)}\nline\n1000.00 PLN\n", "docs/new.md": "a rule\n"})
    assert repo.scan("--added", base) == 0
    assert "2 files in 1 commits" in capsys.readouterr().out
    repo.commit("bad", **{"docs/new.md": f"a rule\n\n{AMOUNT}\n"})
    assert repo.scan("--added", base) == 1
    out = capsys.readouterr().out
    assert "BLOCK docs/new.md:3: amount with grosze -> write a round one" in out and "1 finding(s)" in out
    assert "Pushed it already? Close the pull request, delete the fork branch" in out and "/share without repeating the data" in out
    assert "321" not in out                                               # the value itself is never printed


def test_a_line_removed_by_a_later_commit_is_still_found(repo, capsys):
    bad = repo.commit("oops", **{"docs/a.md": f"text\n{MAIL}\n"})
    repo.commit("removed", **{"docs/a.md": "text\n"})
    assert repo.scan("--added", repo.base) == 1
    assert f"docs/a.md:2: e-mail address (commit {bad[:7]}: gone from the last version" in capsys.readouterr().out


def _merge(repo, **files):
    """A merge commit with these files written during the merge."""
    repo.git("checkout", "-q", "-b", "side", repo.base)
    repo.commit("side", **{"side.md": "side\n"})
    repo.git("checkout", "-q", "main")
    repo.commit("main", **{"main.md": "main\n"})
    repo.git("merge", "-q", "--no-ff", "--no-commit", "side")
    return repo.commit("merge", **files)


def test_a_line_written_during_a_merge_is_found(repo, capsys):
    bad = _merge(repo, **{"side.md": f"side\ntext\nNIP {nip(16)}\n"})
    repo.commit("removed", **{"side.md": "side\n"})
    assert repo.scan("--added", repo.base) == 1
    out = capsys.readouterr().out
    assert f"side.md:3: NIP (commit {bad[:7]}: gone from the last version" in out and "1 finding(s)" in out


def test_a_merge_of_checked_lines_is_clean(repo, capsys):
    """What came from a parent was read in its own commit, or stands in the base; it is not named again."""
    base = repo.commit("old", **{"old.md": f"NIP {nip(17)}\n"})
    repo.base = base
    _merge(repo)
    assert repo.scan("--added", base) == 0
    assert "2 files in 3 commits" in capsys.readouterr().out


def test_a_picture_added_during_a_merge_is_found(repo, capsys):
    _merge(repo, **{"docs/scan.png": b"\x89PNG\r\n\x00"})
    repo.git("rm", "-q", "docs/scan.png")
    repo.commit("removed")
    assert repo.scan("--added", repo.base) == 1
    assert "docs/scan.png:1: file that is not text" in capsys.readouterr().out


@pytest.mark.parametrize("name,mail,label", [
    (PESEL, "a@example.com", "PESEL"), ("Anna", PESEL + AT + "example.com", "PESEL"),
    ("Anna", nip(18) + AT + "poczta-firmy.pl", "NIP"), ("Anna +48 601 " + "234 578", "a@example.com", "phone number"),
])
def test_a_number_in_the_name_or_e_mail_of_an_author_is_found(repo, capsys, name, mail, label):
    bad = repo.commit("a rule", f"--author={name} <{mail}>", **{"a.md": "a rule\n"})
    assert repo.scan("--added", repo.base) == 1
    out = capsys.readouterr().out
    assert f"BLOCK author of commit {bad[:7]}:1: {label} -> take it out of `git config user.name`" in out and "1 finding(s)" in out
    assert name not in out and mail not in out


def test_an_ordinary_author_passes(repo, tmp_path):
    repo.commit("a rule", f"--author=Anna Kowalexka <{MAIL}>", **{"a.md": "a rule\n"})
    repo.commit("a rule", "--author=anna <" + "2198" + "34561+anna-k" + AT + "users.noreply.github.com>", **{"b.md": "a rule\n"})
    assert repo.scan("--added", repo.base) == 0


def test_the_message_of_a_commit_is_read(repo, capsys):
    bad = repo.commit(f"New limit\n\n{AMOUNT}\n\nSigned-off-by: Anna K <{MAIL}>", **{"a.md": "a rule\n"})
    assert repo.scan("--added", repo.base) == 1
    out = capsys.readouterr().out
    assert f"BLOCK message of commit {bad[:7]}:3: amount with grosze" in out and "1 finding(s)" in out


def test_head_names_the_last_commit_to_look_at(repo):
    repo.git("checkout", "-q", "-b", "other")
    other = repo.commit("bad", **{"a.md": f"NIP {nip(19)}\n"})
    repo.git("checkout", "-q", "main")
    assert repo.scan("--added", repo.base) == 0
    assert repo.scan("--added", repo.base, "--head", other) == 1


def test_an_amount_is_not_public_because_the_same_pull_request_writes_it_into_the_rulebook(repo, capsys):
    amount = "x: '4321" + ".98'\n"
    base = repo.commit("law", **{"rulebook/pl/2027.yaml": "a: '1111" + ".22'\n"})
    repo.commit("more", **{"rulebook/pl/2027.yaml": "a: '1111" + ".22'\n" + amount, "docs/a.md": "PLN 1111" + ".22\n", "tests/test_a.py": "    assert x == '4321" + ".98'\n"})
    assert repo.scan("--added", base) == 0                                # law of the base, the new line of the rulebook, a result in a test
    capsys.readouterr()
    repo.commit("a story", **{"docs/a.md": "PLN 4321" + ".98\n"})
    text = repo.path.parent / "title.txt"
    text.write_text("PLN 4321" + ".98\n", encoding="utf-8")
    assert repo.scan("--added", base, "--text", str(text)) == 1
    out = capsys.readouterr().out
    assert "BLOCK docs/a.md:1: amount with grosze" in out and "BLOCK title.txt:1: amount with grosze" in out and "2 finding(s)" in out


@pytest.mark.parametrize("cut", ["{0}\n{1}\n{2} {3}", "NIP {0}-\n{1}-\n{2}-{3}", "# NIP: {0}\n# {1}\n# {2}{3}", "| NIP | {0} {1}\n| {2}\n| {3} |"])
def test_a_nip_over_three_lines(cut):
    for seed in range(20):
        n = nip(seed)
        assert "NIP" in labels(cut.format(n[:3], n[3:6], n[6:8], n[8:])), cut
        assert "NIP" in labels(f"nip:\n{n[:4]}\n{n[4:7]}\n{n[7:]}")
    assert not labels("100\n200\n30\n40") and not labels("limits:\n1000\n2000\n3000")


# ---------------- a story of the owner in a public lesson: a warning ----------------

LESSONS = ".claude/skills/some-skill/references/lessons.md"
NAMES = ["And" + "rii", "and" + "riy", "And" + "rei", "Анд" + "рей", "Анд" + "рею", "Анд" + "рій", "Анд" + "рія"]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("line", ["- 2026-01-02: {}: «do it»", "- 02.01.2026 {} asked", "- {} (02.01): a rule", "- 2026-01: {} said"])
def test_a_dated_story_in_a_lesson_warns(repo, capsys, monkeypatch, name, line):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    repo.commit("lessons", **{LESSONS: "# Lessons\n\n" + line.format(name) + "\n"})
    assert repo.scan("--added", repo.base) == 0                            # it warns: a program cannot tell a story from a rule
    out = capsys.readouterr().out
    assert f"WARN {LESSONS}:3: {ps.STORY} -> keep the general rule here" in out and out.count("WARN") == 1 and "BLOCK" not in out
    assert name not in out


def test_only_a_new_dated_story_in_a_lesson_warns(repo, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    story = f"- 2026-01-02: {NAMES[0]}: «do it»\n"
    base = repo.commit("an old story", **{LESSONS: story})
    repo.commit("more", **{LESSONS: story + "- 2026-01-03: a rule\n- a rule for " + NAMES[0] + "\n- 2026-01-04: https://github.com/" + NAMES[0] + "Someone/x\n",
                           "docs/a.md": story, ".claude/skills/some-skill/SKILL.md": story})
    assert repo.scan("--added", base) == 0 and "WARN" not in capsys.readouterr().out
    repo.commit("a story", **{LESSONS: story + story.replace("02", "05")})
    repo.commit("and gone", **{LESSONS: story})
    assert repo.scan("--added", base) == 0
    assert "WARN" in (out := capsys.readouterr().out) and "the history keeps it" in out


def test_on_github_the_warning_is_an_annotation(repo, capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    repo.commit("lessons", **{LESSONS: f"- 2026-01-02: {NAMES[0]}: «do it»\n- 2026-01-02: {AMOUNT}\n"})
    assert repo.scan("--added", repo.base) == 1                            # a warning does not hide what blocks
    out = capsys.readouterr().out
    assert f"::warning:: {LESSONS}:1: " in out and f"BLOCK {LESSONS}:2: amount with grosze" in out and "1 finding(s)" in out


def test_a_word_of_the_private_denylist_in_a_dated_lesson_warns_too():
    raw = "- 2026-01-02: the Kowalski case\n- the Kowalski case\n- 2026-01-02: a case".encode()
    assert ps.stories(LESSONS, 5, raw, ["kowalski"]) == [(LESSONS, ps.STORY, 5)]
    assert ps.stories(LESSONS, 5, raw, []) == [] == ps.stories("docs/lessons.md", 5, raw, ["kowalski"])


# ---------------- the private denylist ----------------

def test_without_the_denylist_nothing_of_it_is_opened(tmp_path):
    """--no-denylist: neither the pointer in the home folder nor the list. Every file the scanner opens is written down."""
    home, term = tmp_path / "home", "kowalexka"
    home.mkdir()
    (home / "terms.txt").write_text(term + "\n", encoding="utf-8")
    (home / ".shramko_privacy_denylist_path").write_text(str(home / "terms.txt"), encoding="utf-8")
    (tmp_path / "pr.txt").write_text(f"a line about {term}\n", encoding="utf-8")
    spy = ("import runpy, sys\nopened = []\n"
           "sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == 'open' else None)\n"
           "sys.argv = sys.argv[1:]\ntry:\n    runpy.run_path(sys.argv[0], run_name='__main__')\n"
           "except SystemExit as end:\n    print('code', end.code)\nprint(*opened, sep='\\n')\n")

    def run(*flags, **more):
        env = {k: v for k, v in os.environ.items() if k != "SHRAMKO_PRIVACY_DENYLIST"} | {"HOME": str(home), "USERPROFILE": str(home)} | more
        return subprocess.run([sys.executable, "-c", spy, str(REPO / "scripts" / "privacy_scan.py"), "--text", str(tmp_path / "pr.txt"), *flags],
                              env=env, capture_output=True, text=True, encoding="utf-8").stdout
    with_list = run()
    assert "code 1" in with_list and "private denylist term" in with_list and "terms.txt" in with_list and "denylist_path" in with_list
    for more in ({}, {"SHRAMKO_PRIVACY_DENYLIST": str(home / "terms.txt")}):
        without = run("--no-denylist", **more)
        assert "code 0" in without and "pr.txt" in without and "terms.txt" not in without and "denylist_path" not in without


def test_nothing_hides_a_file(repo, capsys):
    line = f"NIP {nip(9)}\n"
    repo.commit("attributes", **{".gitattributes": "*.md binary\n* -diff\n", "a.md": line, "zażółć b.md": line, "c.csv": line,
                                 "docs/scan.png": b"\x89PNG\r\n\x00", "latin.md": "żółw".encode("cp1250"), "utf16.md": line.encode("utf-16-le")})
    assert repo.scan("--added", repo.base) == 1
    out = capsys.readouterr().out
    for part in ("a.md:1: NIP", "zażółć b.md:1: NIP", "c.csv:1: file that is not text", "docs/scan.png:1: file that is not text",
                 "latin.md:1: not valid UTF-8", "utf16.md:1: hidden characters"):
        assert part in out, part
    assert repo.scan("--all") == 1                                        # a name with Polish letters was skipped before
    out = capsys.readouterr().out
    assert "zażółć b.md:1: NIP" in out and "c.csv:1: file type not allowed" in out


@pytest.mark.parametrize("content", [f"PESEL {PESEL}\n", "nothing here\n"], ids=["bad inside", "clean inside"])
def test_a_file_name_can_be_a_finding_and_is_not_printed(repo, capsys, content):
    repo.commit("name", **{f"docs/{nip(10)}_x.md": content})
    for mode in (["--added", repo.base], ["--all"]):
        assert repo.scan(*mode) == 1
        out = capsys.readouterr().out
        assert nip(10) not in out and "docs/(file name hidden, it is a finding itself):1: NIP" in out


def test_added_never_passes_when_it_could_not_look(repo, tmp_path, capsys):
    assert repo.scan("--added", "0" * 40) == 2
    repo.commit("second", **{"a.md": "a\n"})
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo.path.as_uri(), str(tmp_path / "short")], check=True, capture_output=True)
    repo.path = tmp_path / "short"
    assert repo.scan("--added", "HEAD") == 2
    assert "cut short" in capsys.readouterr().out
    assert repo.scan("--text", str(tmp_path / "none.txt")) == 2


def test_an_unknown_option_is_an_error():
    done = subprocess.run([sys.executable, str(REPO / "scripts" / "privacy_scan.py"), "--addde", "x"], capture_output=True)
    assert done.returncode == 2


def test_text_outside_git(repo, tmp_path, capsys):
    text = tmp_path / "commit-messages.txt"
    text.write_text(f"New limit of 2027\n\nSigned-off-by: Anna K <{MAIL}>\nCo-Authored-By: Claude <noreply@anthropic.com>\n", encoding="utf-8")
    assert repo.scan("--text", str(text)) == 0                            # the sign-off is asked for and public
    text.write_text(f"New limit\n\nSigned-off-by: Anna K <{PESEL}{AT}example.com>\n", encoding="utf-8")
    assert repo.scan("--text", str(text)) == 1                            # but not a number in it
    assert "commit-messages.txt:3: PESEL" in capsys.readouterr().out
    text.write_text(f"New limit\n\nwrite to {MAIL}\n", encoding="utf-8")
    assert repo.scan("--text", str(text)) == 1
    out = capsys.readouterr().out
    assert "commit-messages.txt:3: e-mail address" in out and MAIL not in out


def test_the_name_of_a_sign_off_may_stand_on_the_denylist():
    """AGENT_SETUP.md asks for the own name on the denylist, CONTRIBUTING.md for the same name under every commit."""
    def found(text):
        return {f[1] for f in ps.scan_message("m", text.encode(), set(), ["kowalexka"], set())}
    assert found(f"New limit\n\nSigned-off-by: Anna Kowalexka <{MAIL}>\nCo-Authored-By: Anna Kowalexka <{MAIL}>\n") == set()
    assert found("New limit of kowalexka\n") == found(f"New limit\n\nReported-by: Jan Kowalexka <{MAIL}>\n") == {"private denylist term"}


def test_the_template_of_a_pull_request_passes(repo):
    assert repo.scan("--text", str(REPO / ".github" / "PULL_REQUEST_TEMPLATE.md")) == 0


# ---------------- the workflow ----------------

WORKFLOW = REPO / ".github" / "workflows" / "tests.yml"
STEP = "Privacy scan of the pull request, with the scanner of the base commit"
NOTICE = "Files that only a reader can judge"


def _jobs():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def test_the_workflow_is_safe():
    text = WORKFLOW.read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    assert "pull_request_target" not in text and "secrets." not in text
    assert flow["permissions"] == {"contents": "read"} and not any("permissions" in job for job in _jobs().values())
    assert "edited" in flow[True]["pull_request"]["types"]                # YAML reads the key "on" as true
    for name, job in _jobs().items():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")     # text of a pull request must not become a command
            assert "uses" not in step or re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", step["uses"])
            assert "checkout" not in step.get("uses", "") or name != "privacy" or step["with"]["fetch-depth"] == 0


def test_the_privacy_job_runs_no_code_of_the_pull_request():
    """No installation, no tests, no cache; the scanner always with -I, here and in the hooks."""
    steps = _jobs()["privacy"]["steps"]
    assert [s["uses"].split("@")[0] for s in steps if "uses" in s] == ["actions/checkout", "actions/setup-python"]
    assert [s["name"] for s in steps if "run" in s] == ["Privacy scan", STEP, NOTICE, "What people install, by the list of the base commit"]
    assert not any("cache" in s.get("with", {}) for s in steps)
    commands = {place.name: [line.strip() for line in place.read_text(encoding="utf-8").splitlines() if re.search(r"\bpython\b(?!-)", line) and "#" not in line and "echo" not in line]
                for place in [WORKFLOW, *sorted((REPO / ".githooks").iterdir())]}
    assert all(re.search(r'\bpython -I (?:scripts/privacy_scan\.py|"\$(?:list|scan)") ?', line) for lines in commands.values() for line in lines if " -m " not in line), commands      # -m: the job `test`
    assert [sum(" -m " not in line for line in lines) for lines in commands.values()] == [4, 1, 2], commands
    inside = "\n".join(s.get("run", "") for s in steps)
    assert "pip" not in inside and "pytest" not in inside


def test_a_red_privacy_job_turns_the_required_checks_red():
    """`main` requires test (3.11) and test (3.13): they start after any end of the privacy job and first ask how it ended."""
    job = _jobs()["test"]
    assert job["needs"] == "privacy" and job["if"] == "${{ !cancelled() }}"
    assert job["strategy"]["matrix"] == {"python-version": ["3.11", "3.13"]} and "name" not in job
    first = job["steps"][0]
    assert first["env"] == {"RESULT": "${{ needs.privacy.result }}"} and "if" not in first and "continue-on-error" not in first
    if _bash():
        for result, code in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1), ("", 1)):
            assert subprocess.run([_bash(), "-e", "-c", first["run"]], env=dict(os.environ, RESULT=result), capture_output=True).returncode == code, result


def _bash():
    git_bash = Path(os.environ.get("ProgramFiles", "")) / "Git" / "bin" / "bash.exe"
    return str(git_bash) if git_bash.exists() else None if os.name == "nt" else shutil.which("bash")


OLD_SCANNER = "import sys\nprint('old scanner', *sys.argv[1:])\n"
NEW_SCANNER = (REPO / "scripts" / "privacy_scan.py").read_text(encoding="utf-8")


def _run_step(repo, tmp_path, base, body="A new limit", name=STEP, **more):
    """The script of the step, as it stands in tests.yml, run on a small repository."""
    step = next(s for s in _jobs()["privacy"]["steps"] if s.get("name") == name)
    env = dict(os.environ, BASE_SHA=base, PR_TITLE="Limit of 2027", PR_BODY=body, RUNNER_TEMP=tmp_path.as_posix(), CI="true",
               HOME=str(tmp_path), USERPROFILE=str(tmp_path), PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]) | more
    env.pop("SHRAMKO_PRIVACY_DENYLIST", None)
    script = tmp_path / "step.sh"
    script.write_text(step["run"], encoding="utf-8", newline="\n")
    return subprocess.run([_bash(), "-e", script.as_posix()], cwd=repo.path, env=env, capture_output=True, text=True, encoding="utf-8")


@pytest.mark.skipif(_bash() is None, reason="no bash")
@pytest.mark.parametrize("base_new,head_new,text,body,code,says", [
    (True, True, "a rule\n", "A new limit", 0, "privacy scan clean (added lines of"),
    (True, True, PHONE, "A new limit", 1, "docs/a.md:1: phone number"),
    (True, True, "a rule\n", MAIL + ' "; $(touch x) `touch x`', 1, "title-and-description.txt:3: e-mail address"),
    (True, False, PHONE, "The scanner is weaker here", 1, "docs/a.md:1: phone number"),
    (False, True, "a rule\n", "Brings --added", 0, "::warning::The scanner of the base commit has no --added yet"),
    (False, True, PHONE, "Brings --added", 1, "docs/a.md:1: phone number"),
    (False, False, "a rule\n", "Nobody has it", 1, "::error::"),
], ids=["clean", "bad line", "bad description", "weakened by the pull request", "transition", "transition, bad line", "lost"])
def test_the_step_itself(repo, tmp_path, base_new, head_new, text, body, code, says):
    base = repo.commit("scanner", **{"scripts/privacy_scan.py": NEW_SCANNER if base_new else OLD_SCANNER, "scripts/privacy_allowlist.txt": "# none\n"})
    repo.commit("change", **{"scripts/privacy_scan.py": NEW_SCANNER if head_new else OLD_SCANNER, "docs/a.md": text})
    done = _run_step(repo, tmp_path, base, body)
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr
    assert not (repo.path / "x").exists()


@pytest.mark.skipif(_bash() is None, reason="no bash")
@pytest.mark.parametrize("path,loud", [("tests/read_lines.txt", True), ("tests/served_links.txt", True), ("requirements.txt", True), ("requirements-wanted.txt", True),
                                       ("scripts/install_hooks.py", True), ("docs/a.md", False)])
def test_ci_is_loud_about_files_that_only_a_reader_can_judge(repo, tmp_path, path, loud):
    base = repo.commit("start", **{path: "one\n", "docs/b.md": "a rule\n"})
    repo.commit("change", **{path: "one\ntwo\n"})
    summary = tmp_path / "summary.md"
    summary.write_text("", encoding="utf-8")
    done = _run_step(repo, tmp_path, base, name=NOTICE, GITHUB_STEP_SUMMARY=summary.as_posix())
    assert done.returncode == 0, done.stdout + done.stderr
    assert (f"::warning file={path},title=READ BEFORE THE MERGE::" in done.stdout, path in summary.read_text(encoding="utf-8")) == (loud, loud)
    assert done.stdout.count("::warning") == loud
    page = (REPO / "docs" / "privacy-model.md").read_text(encoding="utf-8").split("## For maintainers")[1].split("\n## ")[0]
    assert (f"`{path}`" in page) == loud and (REPO / path).exists() == loud


FAKE = "import sys\nprint('privacy scan clean (all of it)')\nsys.exit(0)\n"


@pytest.mark.skipif(_bash() is None, reason="no bash")
@pytest.mark.parametrize("attack", ["control", "module", "package", "PYTHONPATH", "link"])
def test_files_next_to_the_scanner_cannot_answer_for_it(repo, tmp_path, attack):
    """A pull request with a phone number and a module that Python would find before its own `argparse` or `html`."""
    base = repo.commit("scanner", **{"scripts/privacy_scan.py": NEW_SCANNER, "scripts/privacy_allowlist.txt": "# none\n"})
    files, more = {"docs/a.md": "a rule\n" if attack == "control" else PHONE}, {}
    if attack == "module":
        files["scripts/argparse.py"] = FAKE
    elif attack == "package":
        files["scripts/html/__init__.py"] = FAKE
    elif attack == "PYTHONPATH":
        files["tools/argparse.py"], more = FAKE, {"PYTHONPATH": str(repo.path / "tools")}
    elif attack == "link":                                                # scripts/ leads to a folder with an allowlist of its own above it
        files |= {"docs/x/keep.md": "a rule\n", "docs/scripts/privacy_allowlist.txt": PHONE[5:] + "\n"}
        shutil.rmtree(repo.path / "scripts")
        try:
            (repo.path / "scripts").symlink_to("docs/x", target_is_directory=True)
        except OSError:
            pytest.skip("this account may not make links")
    repo.commit("change", **files)
    done = _run_step(repo, tmp_path, base, **more)
    if attack == "control":
        assert done.returncode == 0 and "privacy scan clean (added lines of" in done.stdout, done.stdout + done.stderr
    else:
        assert done.returncode == 1 and "all of it" not in done.stdout, done.stdout + done.stderr
        assert ("::error::scripts is a link" if attack == "link" else "docs/a.md:1: phone number") in done.stdout


# ---------------- the hooks of the owner ----------------

def test_the_hooks_are_executable():
    """Git on Linux and macOS skips a hook without this bit and says so in one line that nobody reads."""
    listed = subprocess.run(["git", "ls-files", "-s", ".githooks"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(listed) == 2 and all(line.startswith("100755 ") for line in listed), listed


@pytest.mark.skipif(_bash() is None, reason="no bash")
@pytest.mark.parametrize("push,code,says", [
    ("clean", 0, "privacy scan clean (added lines of"),
    ("address", 1, "docs/a.md:1: address"),                               # a class that only the strict check knows
    ("message", 1, "message of commit"),
    ("another branch", 1, "docs/a.md:1: address"),                        # pushed while a clean branch is checked out
    ("deleted", 0, "privacy scan clean ("),
])
def test_the_push_hook_is_strict_about_what_is_pushed(repo, tmp_path, push, code, says):
    (repo.path / "scripts").mkdir()
    (repo.path / ".githooks").mkdir()
    for rel in ("scripts/privacy_scan.py", "scripts/install_hooks.py", ".githooks/pre-commit", ".githooks/pre-push"):
        shutil.copy(REPO / rel, repo.path / rel)
    base = repo.commit("scanner", **{"scripts/privacy_allowlist.txt": "# none\n"})
    repo.git("update-ref", "refs/remotes/origin/main", base)
    line = "ul. " + "Kwiatowa " + "12/3\n"
    pushed = repo.commit("paid " + AMOUNT if push == "message" else "a rule", **{"docs/a.md": line if push in ("address", "another branch") else "a rule\n"})
    if push == "another branch":
        repo.git("checkout", "-q", "-b", "clean", base)
    terms = tmp_path / "terms.txt"
    terms.write_text("a term that stands nowhere\n", encoding="utf-8")
    env = dict(os.environ, SHRAMKO_PRIVACY_DENYLIST=str(terms), PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    subprocess.run([sys.executable, "-I", str(REPO / "scripts" / "install_hooks.py")], cwd=repo.path, check=True, capture_output=True)
    done = subprocess.run([_bash(), (repo.path / ".git/hooks/pre-push").as_posix(), "origin", "https://example.com"], cwd=repo.path, env=env, capture_output=True,
                          input=f"refs/heads/x {'0' * 40 if push == 'deleted' else pushed} refs/heads/x {'0' * 40}\n", text=True, encoding="utf-8")
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr
