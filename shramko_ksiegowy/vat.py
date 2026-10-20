"""Monthly VAT (JPK_V7M declaration part) from a document register.

Each register entry carries `vat_treatment` (see rulebook/pl/jpk_v7m_fields.yaml),
`net_pln`, `vat_pln` and `deductible` (bool, for purchases).
Declaration amounts are rounded to full złoty.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import yaml

from .money import ZERO, d, full_zloty

FIELDS = yaml.safe_load((Path(__file__).resolve().parent.parent / "rulebook" / "pl" / "jpk_v7m_fields.yaml").read_text(encoding="utf-8"))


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
            if e.get("deductible", True):
                raw[m["input"][0]] += net
                raw[m["input"][1]] += vat
            if "vat_ue" in m:
                vat_ue.append({"part": m["vat_ue"], "vat_id": e.get("counterparty_vat_id"), "net_pln": net})
        elif t in FIELDS["purchases"]:
            if e.get("deductible", True):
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
