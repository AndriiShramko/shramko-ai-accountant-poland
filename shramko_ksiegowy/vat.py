"""Monthly VAT (JPK_V7M declaration part) from a document register.

Each register entry carries `vat_treatment` (see rulebook/pl/jpk_v7m_fields.yaml),
`net_pln`, `vat_pln` and `deductible` (bool, for purchases; see `deductible()`).
Declaration amounts are rounded to full złoty.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import yaml

from .money import ZERO, d, full_zloty

FIELDS = yaml.safe_load((Path(__file__).resolve().parent.parent / "rulebook" / "pl" / "jpk_v7m_fields.yaml").read_text(encoding="utf-8"))
# Register field `cost_category`. Accommodation and catering: input VAT is never deducted
# (law rule vat.no_deduction.accommodation_catering, VAT art. 88 ust. 1 pkt 4), except the two cases of
# that point, named per document in `no_deduction_exception`.
COST_CATEGORIES = ("accommodation", "catering", "representation", "other")
NO_DEDUCTION_CATEGORIES = ("accommodation", "catering")
NO_DEDUCTION_EXCEPTIONS = {
    "passenger_meals": "catering",            # lit. b: ready meals for passengers bought by a passenger carrier
    "accommodation_resale": "accommodation",  # lit. c: accommodation bought for resale, taxed under art. 8 ust. 2a
}


# Lines that feed VAT-UE need the customer's or supplier's EU VAT ID: a two-letter prefix (EL for Greece,
# XI for Northern Ireland) and a body of 8-12 characters. Shorter ones, by the table «VAT identification number
# structure» of VIES (questions and answers, Q11, https://ec.europa.eu/taxation_customs/vies/#/faq, read 31.12.2026):
# Romania 2-10 digits, government departments (GD) and health authorities (HA) of Northern Ireland 5 characters.
# PL is not a counterparty of another Member State.
VAT_UE_TREATMENTS = {t for part in ("sales", "reverse_charge_purchases") for t, m in FIELDS[part].items() if "vat_ue" in m}
EU_VAT_PREFIXES = ("AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU", "IE", "IT",
                   "LT", "LU", "LV", "MT", "NL", "PT", "RO", "SE", "SI", "SK", "XI")
_LONG = r"[0-9A-Z+*]{8,12}"
_BODY = {"RO": r"[0-9]{2,10}", "XI": rf"(?:(?:GD|HA)[0-9]{{3}}|{_LONG})"}
EU_VAT_ID = re.compile("^(?:" + "|".join(p + _BODY.get(p, _LONG) for p in EU_VAT_PREFIXES) + ")$")
PREFIX_OF_COUNTRY = {"GR": "EL", "GB": "XI"}


def plain_vat_id(e: dict) -> str:
    return re.sub(r"[\s.\-]", "", str(e.get("counterparty_vat_id") or "")).upper()


def check_eu_vat_id(e: dict) -> tuple[str, str] | None:
    """(prefix, number) of a VAT-UE line, None for any other. Raise when the line has no well-formed EU VAT ID,
    or one whose prefix is not the counterparty country."""
    if e.get("vat_treatment") not in VAT_UE_TREATMENTS:
        return None
    raw, vat_id = e.get("counterparty_vat_id"), plain_vat_id(e)
    if not EU_VAT_ID.match(vat_id):
        raise ValueError(f"{e.get('number')}: {e['vat_treatment']} feeds VAT-UE and needs the counterparty's EU VAT ID "
                         f"(two-letter EU prefix + 8-12 characters, RO + 2-10 digits), got {raw!r}")
    country = str(e.get("counterparty_country") or "").upper()
    if country and PREFIX_OF_COUNTRY.get(country, country) != vat_id[:2]:
        raise ValueError(f"{e.get('number')}: EU VAT ID {raw!r} does not match counterparty_country {country}")
    return vat_id[:2], vat_id[2:]


def deductible(e: dict) -> bool:
    """Is the input VAT of this document deducted? The one place this is decided. A purchase treatment
    (a JPK purchase field) deducts unless `deductible: false`; no_deduction, not_vat, null and sales
    treatments never do, so their VAT is part of the PIT cost. `deductible: true` on such a treatment
    is a contradiction and raises."""
    t, flag = e.get("vat_treatment"), e.get("deductible")
    if flag is not None and not isinstance(flag, bool):
        raise ValueError(f"{e.get('number')}: deductible must be true or false, got {flag!r}")
    if t in FIELDS["purchases"] or t in FIELDS["reverse_charge_purchases"]:
        return flag is not False
    if flag is True:
        raise ValueError(f"{e.get('number')}: vat_treatment {t!r} deducts no input VAT, but deductible is true")
    return False


def check_cost_category(e: dict):
    """Raise when the category is unknown, or when accommodation or catering would deduct VAT."""
    cat, exc = e.get("cost_category"), e.get("no_deduction_exception")
    if cat is not None and cat not in COST_CATEGORIES:
        raise ValueError(f"{e.get('number')}: cost_category must be one of {', '.join(COST_CATEGORIES)}, got {cat!r}")
    if exc is not None:
        if NO_DEDUCTION_EXCEPTIONS.get(exc) is None or NO_DEDUCTION_EXCEPTIONS[exc] != cat:
            raise ValueError(f"{e.get('number')}: no_deduction_exception {exc!r} applies to "
                             + ", ".join(f"{k} ({v})" for k, v in NO_DEDUCTION_EXCEPTIONS.items()) + " only")
        return
    if cat in NO_DEDUCTION_CATEGORIES and deductible(e):
        raise ValueError(f"{e.get('number')}: {cat}: input VAT is not deductible (VAT art. 88 ust. 1 pkt 4, "
                         "vat.no_deduction.accommodation_catering); set vat_treatment no_deduction, or name the "
                         "exception in no_deduction_exception (passenger_meals, accommodation_resale)")


@dataclass
class VatResult:
    fields: dict = field(default_factory=dict)
    vat_ue: list = field(default_factory=list)
    to_pay: Decimal = ZERO
    carry_forward: Decimal = ZERO


def _as_list(x):
    return x if isinstance(x, list) else [x]


def declaration(entries: list[dict], carryover_from_previous=ZERO) -> VatResult:
    raw = defaultdict(lambda: ZERO)
    vat_ue = []
    for e in entries:
        t = e["vat_treatment"]
        net, vat = d(e.get("net_pln", "0")), d(e.get("vat_pln", "0"))
        if t in FIELDS["sales"]:
            m = FIELDS["sales"][t]
            for f in _as_list(m["net"]):
                raw[f] += net
            if "vat" in m:
                raw[m["vat"]] += vat
            if "vat_ue" in m:
                vat_ue.append({"part": m["vat_ue"], "vat_id": e.get("counterparty_vat_id"), "net_pln": net})
        elif t in FIELDS["reverse_charge_purchases"]:
            m = FIELDS["reverse_charge_purchases"][t]
            raw[m["net"]] += net
            raw[m["vat"]] += vat
            if deductible(e):
                raw[m["input"][0]] += net
                raw[m["input"][1]] += vat
            if "vat_ue" in m:
                vat_ue.append({"part": m["vat_ue"], "vat_id": e.get("counterparty_vat_id"), "net_pln": net})
        elif t in FIELDS["purchases"]:
            if deductible(e):
                m = FIELDS["purchases"][t]
                raw[m["net"]] += net
                raw[m["vat"]] += vat
        elif t in ("not_vat", "no_deduction"):
            continue
        else:
            raise ValueError(f"unknown vat_treatment {t!r} in {e.get('number')}")

    fields = {k: full_zloty(v) for k, v in raw.items()}
    output_keys = ["P_16", "P_18", "P_20", "P_24", "P_26", "P_28", "P_30"]
    p38 = sum((fields.get(k, ZERO) for k in output_keys), ZERO)
    p39 = full_zloty(carryover_from_previous)
    p48 = p39 + fields.get("P_41", ZERO) + fields.get("P_43", ZERO)
    fields.update(P_38=p38, P_39=p39, P_48=p48)
    to_pay = max(p38 - p48, ZERO)
    surplus = max(p48 - p38, ZERO)
    fields.update(P_51=to_pay, P_53=surplus, P_62=surplus)
    return VatResult(fields=fields, vat_ue=vat_ue, to_pay=to_pay, carry_forward=surplus)
