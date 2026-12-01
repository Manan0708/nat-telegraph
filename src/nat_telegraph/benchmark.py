"""Measure competing Telegraph providers on a business workload (Season II use case #22).

Each task is bought from several providers: the router's top-ranked pick and named
miners. Each answer is checked against a truth fetched independently at run time:
  * FX conversions: ECB reference rates (Frankfurter)
  * crypto prices: Coinbase spot
  * sanctions screens: a fixed label with its public source
The report gives, per provider: tasks fulfilled correctly, unusable answers, wrong
answers, median latency, money spent and cost per correctly fulfilled task.

  python -m nat_telegraph.benchmark --workload workloads/finance-ops.json --out report.json
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from typing import Any

import httpx

from .client import SpendRefused, TelegraphClient


def truth_value(spec: dict[str, Any]) -> float | bool:
    kind = spec["kind"]
    if kind == "ecb_convert":
        r = httpx.get("https://api.frankfurter.dev/v1/latest",
                      params={"base": spec["from"], "symbols": spec["to"]}, follow_redirects=True, timeout=20)
        return spec["amount"] * r.json()["rates"][spec["to"]]
    if kind == "coinbase_spot":
        r = httpx.get(f"https://api.coinbase.com/v2/prices/{spec['symbol']}-USD/spot", timeout=20)
        return float(r.json()["data"]["amount"])
    if kind == "label":
        return spec["value"]
    raise ValueError(kind)


NUMERIC_KEYS = ("converted_amount", "result", "amount", "price_usd", "price", "value", "rate")
MATCH_KEYS = ("matched", "is_match", "match", "sanctioned", "is_sanctioned", "listed", "hit", "found")


EVAL_KEYS = ("correct", "is_correct", "accurate", "is_accurate", "passed", "pass", "valid", "supported", "factual")
EVAL_WORDS = {"correct": True, "accurate": True, "pass": True, "supported": True, "true": True, "valid": True,
              "incorrect": False, "inaccurate": False, "fail": False, "unsupported": False, "false": False,
              "invalid": False, "wrong": False,
              "excellent": True, "good": True, "poor": False, "fails": False}


def _strings(o: Any) -> list[str]:
    if isinstance(o, str):
        return [o]
    if isinstance(o, dict):
        return [t for v in o.values() for t in _strings(v)]
    if isinstance(o, list):
        return [t for v in o for t in _strings(v)]
    return []


def extract(result: Any, expect: float | bool | str, check: str = "") -> float | bool | str | None:
    """The answer's value for this task, or None when it cannot be read."""
    if not isinstance(result, dict):
        return None
    if isinstance(expect, str):
        text = " ".join(_strings(result))
        return text if text.strip() else None
    if check == "eval":
        for k in EVAL_KEYS:
            if isinstance(result.get(k), bool):
                return result[k]
        for k in ("verdict", "rating", "label", "result", "assessment"):
            v = result.get(k)
            if isinstance(v, str) and v.strip().lower() in EVAL_WORDS:
                return EVAL_WORDS[v.strip().lower()]
        return None
    if isinstance(expect, bool):
        for k in MATCH_KEYS:
            if isinstance(result.get(k), bool):
                return result[k]
        for k in ("matches", "hits"):
            if isinstance(result.get(k), list):
                return len(result[k]) > 0
        return None
    for k in NUMERIC_KEYS:
        v = result.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    nums = [v for v in result.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return float(nums[0]) if len(nums) == 1 else None


def judge(got: Any, expect: Any, tol: float) -> str:
    if got is None:
        return "unreadable"
    if isinstance(expect, str):
        flags = re.IGNORECASE if len(expect) > 2 else 0  # one-letter symbols are case-sensitive
        return "correct" if re.search(rf"\b{re.escape(expect)}\b", got, flags) else "wrong"
    if isinstance(expect, bool):
        return "correct" if got is expect else "wrong"
    return "correct" if abs(got - expect) <= tol * abs(expect) else "wrong"


def run(workload: dict[str, Any], client: TelegraphClient) -> dict[str, Any]:
    rows = []
    for task in workload["tasks"]:
        expect = truth_value(task["truth"])
        for provider in task["providers"]:
            miner = None if provider == "router" else provider
            try:
                a = client.ask(task["intent"], query=task.get("query"), params=task.get("params"), miner_id=miner)
            except SpendRefused as e:
                rows.append({"task": task["id"], "provider": provider, "outcome": "not_bought", "note": str(e)})
                continue
            # For answer-checking tasks a readable verdict is the whole answer, so empty
            # side fields (errors, strengths) do not make it unusable.
            verdict = extract(a["result"], expect, task.get("check", "")) if task.get("check") == "eval" else None
            if not a["usable"] and verdict is None:
                outcome = "unusable"
                got = None
            else:
                got = extract(a["result"], expect, task.get("check", ""))
                outcome = judge(got, expect, task.get("tolerance", 0.01))
            rows.append({
                "task": task["id"], "intent": task["intent"], "provider": provider,
                "served_by": a["miner_id"], "served_by_name": a["miner_name"],
                "related_party": a["related_party"], "outcome": outcome,
                "expected": expect, "got": got if not isinstance(got, str) else got[:300], "problem": a["problem"],
                "latency_ms": a["duration_ms"], "cost_usd": a["cost_usd"] or 0.0,
                "receipt_hash": (a["receipt"] or {}).get("receipt_hash"), "result": a["result"],
            })
            time.sleep(0.5)
    return {"workload": workload["name"], "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "rows": rows, "summary": summarize(rows)}


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for p in dict.fromkeys(r["provider"] for r in rows):
        rs = [r for r in rows if r["provider"] == p and r["outcome"] != "not_bought"]
        if not rs:
            continue
        ok = sum(r["outcome"] == "correct" for r in rs)
        spent = sum(r["cost_usd"] for r in rs)
        out.append({
            "provider": p,
            "names": sorted({r["served_by_name"] or "" for r in rs}),
            "related_party": any(r["related_party"] for r in rs),
            "tasks": len(rs), "correct": ok,
            "wrong": sum(r["outcome"] == "wrong" for r in rs),
            "unusable": sum(r["outcome"] in ("unusable", "unreadable") for r in rs),
            "median_latency_ms": round(statistics.median(r["latency_ms"] for r in rs)),
            "spent_usd": round(spent, 4),
            "cost_per_correct_usd": round(spent / ok, 4) if ok else None,
        })
    return sorted(out, key=lambda s: (-s["correct"], s["cost_per_correct_usd"] or 9e9, s["median_latency_ms"]))


def markdown(report: dict[str, Any]) -> str:
    lines = [f"# {report['workload']}: {report['run_at']}", "",
             "| Provider | Correct | Wrong | Unusable | Median latency | Spent | Cost per correct task |",
             "|---|---|---|---|---|---|---|"]
    for s in report["summary"]:
        name = s["provider"] + (" (" + ", ".join(n for n in s["names"] if n) + ")" if any(s["names"]) else "")
        if s["related_party"]:
            name += " (related party)"
        cpc = f"${s['cost_per_correct_usd']:.4f}" if s["cost_per_correct_usd"] is not None else "none correct"
        lines.append(f"| {name} | {s['correct']}/{s['tasks']} | {s['wrong']} | {s['unusable']} | "
                     f"{s['median_latency_ms']} ms | ${s['spent_usd']:.2f} | {cpc} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workload", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--budget", type=float, default=0.5)
    ap.add_argument("--related", default="", help="comma-separated provider ids you operate")
    ap.add_argument("--only", default="", help="comma-separated task:provider pairs or task ids to run")
    a = ap.parse_args()
    wl = json.load(open(a.workload))
    if a.only:
        keep = [x.split(":") for x in a.only.split(",")]
        for t in wl["tasks"]:
            ps = [k[1] for k in keep if k[0] == t["id"] and len(k) == 2]
            t["providers"] = ps or (t["providers"] if [t["id"]] in keep else [])
        wl["tasks"] = [t for t in wl["tasks"] if t["providers"]]
    client = TelegraphClient.from_env(budget_usd=a.budget, receipts_path=a.out.replace(".json", "-receipts.jsonl"),
                                      related_miners=tuple(x for x in a.related.split(",") if x))
    report = run(wl, client)
    json.dump(report, open(a.out, "w"), indent=2, sort_keys=True)
    md = markdown(report)
    open(a.out.replace(".json", ".md"), "w").write(md)
    print(md)


if __name__ == "__main__":
    main()
