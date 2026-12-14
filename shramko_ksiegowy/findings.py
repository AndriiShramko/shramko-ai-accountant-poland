"""Gate on findings before the owner sees them.

A finding is one claim of a review or a recompute: «the bureau did not deduct social
contributions», «23 % on an invoice to a non-EU firm should be NP». The owner is not
an accountant and cannot catch a wrong verdict, so the agent catches it here: a finding
reaches a report only when this check passes.

  python -m shramko_ksiegowy.findings check <findings.yaml> [--no-rerun]

What a finding must carry (YAML or JSON, a list under `findings`):

  id, claim (one sentence), verdict, severity (S1 money, S2 filing, S3 form)
  law           articles or rule ids the verdict rests on (not for verdict `match`)
  evidence      documents read for it: invoice, statement, declaration, letter
  alternatives  other readings checked, each with why it does not hold
  context       where the owner's own history was searched and what was found;
                for a verdict of error: the knowledge base and the mail, and the mail
                with the counterparty when `counterparty` is set. «Nothing found» is
                an answer; a missing search is not.
  money         who paid and who bears the amount, for a verdict of error with amounts
  action        for a verdict of error: `required` (yes, no or choice), `if_nothing`
                (what happens when the owner does nothing: arrears, interest, a penalty,
                or nothing) and `law`. «You can get the money back» read as «you must
                pay it back» once; a fix that is only an option is written as one.
  amounts       each value with its source: `cmd` (an engine command, re-run here,
                the value must appear in its output) or `file` + `path` (a JSON file
                written by the engine, the value must be equal)
  refuted       for S1: an independent check that tried to break the verdict, with
                its result `stands`, `changed` or `fell`; `fell` blocks the finding

Verdicts: error_ours, error_bureau, error_document, error_both, interpretation,
consequence (a computed effect, such as next year's ZUS after a threshold), match,
open. An `open` finding passes without context, but the report shows it as open.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERDICTS = {"error_ours", "error_bureau", "error_document", "error_both", "interpretation", "consequence",
            "match", "open"}
SEVERITIES = {"S1", "S2", "S3"}
ACTION_REQUIRED = {"yes", "no", "choice"}
ENGINE_MODULES = {"calendar_pl", "close", "interest", "jpk_v7m", "ledger", "nbp", "pit", "rules",
                  "thresholds", "vat", "zus"}
REPO = Path(__file__).resolve().parents[1]


def _is_error(verdict) -> bool:
    return str(verdict).startswith("error_")


def _expand(path: str) -> Path:
    if "{ledger_home}" in path:
        from .ledger import ledger_home
        path = path.replace("{ledger_home}", str(ledger_home()))
    return Path(os.path.expanduser(path))


def _walk(data, dotted: str):
    for key in dotted.split("."):
        if isinstance(data, list):
            data = data[int(key)]
        else:
            data = data[key]
    return data


def _same(a, b) -> bool:
    try:
        return Decimal(str(a).replace(" ", "").replace(",", ".")) == Decimal(str(b).replace(" ", "").replace(",", "."))
    except InvalidOperation:
        return str(a) == str(b)


def check_amount(amount: dict, rerun: bool = True) -> list[str]:
    problems = []
    label = amount.get("label", "?")
    if "value" not in amount:
        return [f"amount «{label}»: no value"]
    source = amount.get("source") or {}
    if "cmd" in source:
        cmd = source["cmd"]
        if not isinstance(cmd, list) or not cmd or cmd[0] not in ENGINE_MODULES:
            return [f"amount «{label}»: cmd must be a list that starts with an engine module ({', '.join(sorted(ENGINE_MODULES))})"]
        if rerun:
            run = subprocess.run([sys.executable, "-X", "utf8", "-m", f"shramko_ksiegowy.{cmd[0]}", *map(str, cmd[1:])],
                                 cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=120)
            if run.returncode != 0:
                problems.append(f"amount «{label}»: the command failed: {run.stderr.strip()[-200:]}")
            elif not re.search(r"(?<![\d.,])" + re.escape(str(amount["value"])) + r"(?![\d])", run.stdout):
                problems.append(f"amount «{label}»: {amount['value']} is not in the output of {' '.join(map(str, cmd))}")
    elif "file" in source and "path" in source:
        if rerun:
            try:
                data = json.loads(_expand(source["file"]).read_text(encoding="utf-8"))
                found = _walk(data, source["path"])
            except (OSError, KeyError, IndexError, ValueError) as e:
                return [f"amount «{label}»: cannot read {source['file']} at {source['path']}: {e}"]
            if not _same(found, amount["value"]):
                problems.append(f"amount «{label}»: the file says {found}, the finding says {amount['value']}")
    else:
        problems.append(f"amount «{label}»: no source (cmd, or file + path); a number typed by hand does not pass")
    return problems


def check_finding(f: dict, rerun: bool = True) -> list[str]:
    fid = f.get("id", "?")
    problems = []
    for key in ("id", "claim", "verdict", "severity"):
        if not f.get(key):
            problems.append(f"no {key}")
    verdict = f.get("verdict")
    if verdict and verdict not in VERDICTS:
        problems.append(f"verdict {verdict} is not one of {', '.join(sorted(VERDICTS))}")
    if f.get("severity") and f["severity"] not in SEVERITIES:
        problems.append(f"severity {f['severity']} is not S1, S2 or S3")
    if verdict != "open":
        if verdict != "match" and not f.get("law"):
            problems.append("no law: the articles or rule ids the verdict rests on")
        if not f.get("evidence"):
            problems.append("no evidence: the documents read for it")
    if (_is_error(verdict) or verdict in ("interpretation", "consequence")) and not f.get("alternatives"):
        problems.append("no alternatives: other readings checked and why they do not hold")
    if verdict == "consequence" and not f.get("amounts"):
        problems.append("a consequence names its amounts, each from the engine")
    if _is_error(verdict) or verdict == "interpretation":
        context = f.get("context") or []
        places = " ".join(str(c.get("where", "")) for c in context).lower()
        for need in ("knowledge", "mail"):
            if need not in places:
                problems.append(f"context: no search of the {'knowledge base (the owner notes)' if need == 'knowledge' else 'mail'}")
        if f.get("counterparty") and "counterparty" not in places:
            problems.append(f"context: no search of the mail with the counterparty {f['counterparty']}")
        for c in context:
            if not str(c.get("found", "")).strip():
                problems.append(f"context {c.get('where', '?')}: no «found» (write «nothing» when nothing was found)")
    if _is_error(verdict) and f.get("amounts"):
        money = f.get("money") or {}
        if not money.get("who_paid") or not money.get("who_bears"):
            problems.append("money: who paid and who bears the amount")
    if _is_error(verdict):
        action = f.get("action") or {}
        if action.get("required") not in ACTION_REQUIRED:
            problems.append("action: required must be yes, no or choice (is a fix an obligation or an option)")
        if not str(action.get("if_nothing", "")).strip():
            problems.append("action: if_nothing, what happens when the owner does nothing")
        if not action.get("law"):
            problems.append("action: law, the articles that make the fix an obligation or an option")
    if f.get("severity") == "S1" and verdict not in ("match", "open"):
        refuted = f.get("refuted") or {}
        if refuted.get("result") not in ("stands", "changed", "fell"):
            problems.append("refuted: an S1 verdict needs an independent check with result stands, changed or fell")
        elif refuted["result"] == "fell":
            problems.append("refuted: the independent check broke this verdict; rewrite it before the owner sees it")
    for a in f.get("amounts") or []:
        problems += check_amount(a, rerun)
    return [f"{fid}: {p}" for p in problems]


def load_findings(path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    if str(path).endswith((".yaml", ".yml")):
        import yaml
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    return data["findings"] if isinstance(data, dict) else data


def check_file(path, rerun: bool = True) -> tuple[list[str], int, int]:
    findings = load_findings(path)
    problems = []
    for f in findings:
        problems += check_finding(f, rerun)
    open_ = sum(1 for f in findings if f.get("verdict") == "open")
    return problems, len(findings), open_


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check findings before the owner sees them.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--no-rerun", action="store_true", help="skip re-running engine commands and reading files")
    a = ap.parse_args(argv)
    problems, total, open_ = check_file(a.file, rerun=not a.no_rerun)
    for p in problems:
        print("FAIL", p)
    if problems:
        print(f"{len(problems)} problems in {total} findings: not ready for the owner")
        return 1
    print(f"OK: {total} findings pass the gate ({open_} open)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
