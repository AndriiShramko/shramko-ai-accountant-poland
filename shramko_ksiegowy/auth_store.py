"""The taxpayer's authorising data ("dane autoryzujace") for jpk_send, typed once by the taxpayer, kept by Windows.

Who types: the taxpayer, in the window of `python -m shramko_ksiegowy.jpk_send auth set` (identity once, the
income each January). An agent never types, reads, prints or copies these values and never imports this module:
it runs only that command line (`send`, `status`, `auth set`, `auth status`); `send --env prod --prod` shows the
sums of the month in a second window and sends only when the taxpayer presses "Wyslij". Windows DPAPI does not
stop a process of the same Windows user from reading the store: for an agent the rule above is the protection.

Where: one file outside every git worktree, by default ~/.shramko_ksiegowy/auth-data.dpapi (env
SHRAMKO_AUTH_STORE). Its content is encrypted with Windows DPAPI for the current Windows user (CryptProtectData):
nothing to remember, no key in the repository or in a config file; another Windows user or another computer cannot
open it, a copy of the file alone is useless. On a system without DPAPI the store refuses to work: there is no
plain-text fallback.

What: NIP or PESEL, first name, surname, birth date, and per year of sending the income of the PIT return for the
tax year two years before (or 0 when no such return was filed): rulebook `vat.jpk.auth_data_income_year`.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ENTROPY = b"shramko-ksiegowy/jpk-auth-data/v1"      # binds the blob to this program; not a secret
CRYPTPROTECT_UI_FORBIDDEN = 0x1


class StoreError(Exception):
    pass


def store_path() -> Path:
    return Path(os.environ.get("SHRAMKO_AUTH_STORE") or Path.home() / ".shramko_ksiegowy" / "auth-data.dpapi")


def inside_git(path: Path) -> bool:
    p = path.resolve()
    return any((parent / ".git").exists() for parent in [p, *p.parents])


# ---------------------------------------------------------------- DPAPI through ctypes (no pywin32)

def _blob_type():
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    return DATA_BLOB


def _crypt(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise StoreError("the authorising data store needs Windows DPAPI; there is no plain-text fallback")
    import ctypes
    DATA_BLOB = _blob_type()
    crypt32, kernel32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.windll.kernel32
    src_buf = ctypes.create_string_buffer(data, len(data))
    ent_buf = ctypes.create_string_buffer(ENTROPY, len(ENTROPY))
    src = DATA_BLOB(len(data), ctypes.cast(src_buf, ctypes.POINTER(ctypes.c_char)))
    ent = DATA_BLOB(len(ENTROPY), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_char)))
    out = DATA_BLOB()
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(src), "shramko-ksiegowy", ctypes.byref(ent), None, None,
                                      CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(src), None, ctypes.byref(ent), None, None,
                                        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        why = "" if protect else (": the file was made by another Windows user or computer, or the Windows password "
                                  "was reset by an administrator; the taxpayer types the data again (`auth set`)")
        raise StoreError(f"DPAPI {'protect' if protect else 'unprotect'} failed (Windows error "
                         f"{ctypes.get_last_error()}){why}")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)
        ctypes.memset(src_buf, 0, len(data))


def protect(data: bytes) -> bytes:
    return _crypt(data, True)


def unprotect(data: bytes) -> bytes:
    return _crypt(data, False)


# ---------------------------------------------------------------- the store

def save(data: dict, path: Path | None = None):
    path = path or store_path()
    if inside_git(path.parent if not path.exists() else path):
        raise StoreError(f"{path} is inside a git worktree: the store must live outside every repository")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(protect(json.dumps(data, ensure_ascii=False).encode("utf-8")))
    tmp.replace(path)


def load(path: Path | None = None) -> dict:
    path = path or store_path()
    if not path.exists():
        return {}
    return json.loads(unprotect(path.read_bytes()).decode("utf-8"))


def load_for_year(year: int, path: Path | None = None) -> dict:
    """The data jpk_send signs with in this year of sending. Never printed."""
    from .jpk_send import Refused
    data = load(path)
    ident = data.get("identity") or {}
    amount = (data.get("amounts") or {}).get(str(year))
    if not ident or amount is None:
        raise Refused(f"no authorising data for sending in {year}: the taxpayer runs "
                      f"`python -m shramko_ksiegowy.jpk_send auth set` once (income of the PIT return for {year - 2})")
    return {**ident, "amount": amount}


def status(path: Path | None = None) -> dict:
    """What is stored, without a single value."""
    path = path or store_path()
    if not path.exists():
        return {"stored": False, "path": str(path)}
    data = load(path)
    ident = data.get("identity") or {}
    return {"stored": True, "path": str(path), "identifier": "NIP" if ident.get("nip") else "PESEL" if
            ident.get("pesel") else None, "years_with_income": sorted((data.get("amounts") or {}).keys())}


def merge(old: dict, identity: dict, year: int, amount: str) -> dict:
    amounts = dict(old.get("amounts") or {})
    amounts[str(year)] = amount
    return {"identity": identity, "amounts": amounts}


# ---------------------------------------------------------------- windows (tkinter, in Polish: the forms are Polish)

def _tk():
    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError as exc:                          # pragma: no cover - depends on the Python build
        raise StoreError("tkinter is missing in this Python") from exc
    return tk, messagebox


def sending_year(today=None) -> int:
    """The year of the next send: from 26 December it is the next year (the JPK for November was due on the 25th)."""
    import datetime as dt
    today = today or dt.date.today()
    return today.year + 1 if (today.month, today.day) > (12, 25) else today.year


def ask_and_save(path: Path | None = None, year: int | None = None) -> bool:
    """The taxpayer types the data once; checked against SIG-2008 and stored with DPAPI. True when saved."""
    import datetime as dt
    from .jpk_send import auth_xml
    tk, messagebox = _tk()
    path = path or store_path()
    year = year or sending_year()
    old = {}
    try:
        old = load(path)
    except (StoreError, ValueError):
        old = {}
    ident = old.get("identity") or {}

    root = tk.Tk()
    root.title("Dane autoryzujące JPK — zapis na tym komputerze")
    root.attributes("-topmost", True)
    frm = tk.Frame(root, padx=16, pady=12)
    frm.pack(fill="both", expand=True)
    tk.Label(frm, justify="left", wraplength=520, text=(
        "Te dane podpisują plik JPK_V7M zamiast podpisu zaufanego (rozporządzenie MF, Dz.U. 2025 poz. 461, § 2 "
        "ust. 2a). Zostają tylko na tym komputerze, zaszyfrowane przez Windows dla Twojego konta. Program ich nie "
        "pokazuje i nie wysyła nigdzie poza bramką JPK Ministerstwa Finansów.")).grid(row=0, column=0, columnspan=2,
                                                                                    sticky="w", pady=(0, 10))
    kind = tk.StringVar(value="pesel" if ident.get("pesel") else "nip")
    kinds = tk.Frame(frm)
    tk.Radiobutton(kinds, text="NIP", variable=kind, value="nip").pack(side="left")
    tk.Radiobutton(kinds, text="PESEL", variable=kind, value="pesel").pack(side="left")
    tk.Label(frm, text="Identyfikator").grid(row=1, column=0, sticky="w")
    kinds.grid(row=1, column=1, sticky="w")
    # Stored values are never put back on the screen: an empty field keeps what is stored.
    keep = " (puste = bez zmian)" if ident else ""
    rows = [("ident", "NIP albo PESEL" + keep), ("first_name", "Imię (pierwsze)" + keep),
            ("last_name", "Nazwisko" + keep), ("birth_date", "Data urodzenia (RRRR-MM-DD)" + keep),
            ("amount", f"Przychód z zeznania za {year - 2} r. (PIT-36, PIT-28 …); 0 gdy nie składano")]
    entries = {}
    hidden = ("ident", "amount")                        # masked while typed; "Pokaż" shows them to the taxpayer
    for i, (key, label) in enumerate(rows, start=2):
        tk.Label(frm, text=label, wraplength=260, justify="left").grid(row=i, column=0, sticky="w", pady=3)
        e = tk.Entry(frm, width=34, show="•" if key in hidden else "")
        e.grid(row=i, column=1, sticky="w", pady=3)
        entries[key] = e
    reveal = tk.BooleanVar(value=False)
    tk.Checkbutton(frm, text="Pokaż wpisane", variable=reveal, command=lambda: [
        entries[k].config(show="" if reveal.get() else "•") for k in hidden]).grid(
        row=len(rows) + 2, column=1, sticky="w")
    tk.Label(frm, justify="left", wraplength=520, fg="#555", text=(
        f"Kwota służy do wysyłek w roku {year}. W styczniu kolejnego roku program poprosi o kwotę z następnego "
        "zeznania.")).grid(row=len(rows) + 3, column=0, columnspan=2, sticky="w", pady=(8, 8))
    result = {"saved": False}

    def on_save():
        typed = {k: entries[k].get().strip() for k in ("ident", "first_name", "last_name", "birth_date")}
        old_kind = "nip" if ident.get("nip") else "pesel" if ident.get("pesel") else None
        if not typed["ident"] and old_kind == kind.get():
            typed["ident"] = ident[old_kind]
        for k in ("first_name", "last_name", "birth_date"):
            typed[k] = typed[k] or ident.get(k, "")
        identity = {kind.get(): typed["ident"], "first_name": typed["first_name"], "last_name": typed["last_name"],
                    "birth_date": typed["birth_date"]}
        try:
            auth_xml({**identity, "amount": entries["amount"].get().strip()})
            from .jpk_send import amount_text
            save(merge(old, identity, year, amount_text(entries["amount"].get().strip())), path)
        except (ValueError, StoreError) as exc:
            messagebox.showerror("Popraw dane", str(exc), parent=root)
            return
        result["saved"] = True
        root.destroy()

    buttons = tk.Frame(frm)
    tk.Button(buttons, text="Zapisz", width=12, command=on_save).pack(side="left", padx=6)
    tk.Button(buttons, text="Anuluj", width=12, command=root.destroy).pack(side="left", padx=6)
    buttons.grid(row=len(rows) + 4, column=0, columnspan=2, pady=(4, 0))
    root.mainloop()
    return result["saved"]


def confirm_send(summary: dict, file_name: str, env: str) -> bool:
    """The sums of the month and two buttons. True only when the taxpayer pressed "Wyślij".
    Called by jpk_send.send_prod only, between loading the store and sending the bytes these sums come from."""
    from .jpk_send import LABELS
    tk, _ = _tk()
    root = tk.Tk()
    root.title("Wysłać JPK_V7M?")
    root.attributes("-topmost", True)
    frm = tk.Frame(root, padx=18, pady=14)
    frm.pack(fill="both", expand=True)
    banner = "PRODUKCJA — wysyłka do urzędu skarbowego" if env == "prod" else "TEST — bramka testowa MF"
    tk.Label(frm, text=banner, fg="#fff", bg="#b00020" if env == "prod" else "#555", font=("Segoe UI", 12, "bold"),
             padx=8, pady=4).pack(fill="x")
    lines = [f"Plik: {file_name}", f"NIP podatnika w pliku: {summary.get('nip') or '—'}",
             f"Okres: {summary.get('period')}   Cel: {summary.get('purpose')}",
             f"Wiersze sprzedaży: {summary.get('sales_rows')}   zakupu: {summary.get('purchase_rows')}", ""]
    lines += [f"{LABELS[k]} ({k}): {v} zł" for k, v in (summary.get("fields") or {}).items()]
    tk.Label(frm, text="\n".join(lines), justify="left", font=("Segoe UI", 11)).pack(anchor="w", pady=10)
    tk.Label(frm, justify="left", wraplength=460, fg="#555", text=(
        "Plik zostanie podpisany Twoimi danymi autoryzującymi zapisanymi na tym komputerze. Dowodem złożenia jest "
        "UPO: program zapisze je obok pliku.")).pack(anchor="w", pady=(0, 10))
    result = {"send": False}

    def on_send():
        result["send"] = True
        root.destroy()

    buttons = tk.Frame(frm)
    tk.Button(buttons, text="Wyślij", width=14, command=on_send).pack(side="left", padx=6)
    tk.Button(buttons, text="Anuluj", width=14, command=root.destroy).pack(side="left", padx=6)
    buttons.pack()
    root.mainloop()
    return result["send"]
