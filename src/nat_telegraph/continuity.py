"""Retail and pharmacy network continuity (Statseeker use cases #39 Walmart, #40 CVS).

For each network incident (Statseeker-style telemetry; simulated where no customer data exists),
the agent:
  1. maps it to the business capability it hits (payments, prescriptions, fulfilment, ...)
     from the estate's capability map;
  2. buys live external checks through Telegraph on the public service involved (uptime,
     API health, TLS, DNS) to tell an internal fault from a customer-facing one, and asks a
     second provider whenever a check says something is down;
  3. scores business impact and ranks the recovery queue;
  4. scores that ranking against the priority an operator wrote down before the run.

  python -m nat_telegraph.continuity --scenario continuity/walmart.json --out results/X.json
"""
from __future__ import annotations

import argparse
import json
import time
from typing import Any

from .client import SpendRefused, TelegraphClient

# Inputs follow the node's published request schemas (/engine/v1/intents/<id>). On 2 Dec 2026
# SERVER_UPTIME_MONITOR_GENERAL and API_HEALTH_CHECK_GENERAL were only "registered" (no input
# schema), so nothing could be bought for them; TLS and DNS were active.
PROBES = {
    "tls": ("SSL_VERIFICATION_CERT", lambda t: {"host": t}, "Is the TLS certificate of {t} currently valid and trusted?"),
    "dns": ("DNS_RECORD_LOOKUP_GENERAL", lambda t: {"name": t, "record_type": "A"}, "Does {t} have an A record?"),
}
DOWN_KEYS = ("certificate_valid", "has_record", "up", "is_up", "healthy", "valid", "ok", "reachable", "resolved")


def looks_down(result: Any) -> bool | None:
    """True if the answer says the target is failing, False if healthy, None if it can't be read."""
    if not isinstance(result, dict):
        return None
    for k in DOWN_KEYS:
        v = result.get(k)
        if isinstance(v, bool):
            return not v
        if isinstance(v, (int, str)) and str(v).lower() in ("1", "0", "true", "false", "yes", "no"):
            return str(v).lower() in ("0", "false", "no")
    status = str(result.get("status") or result.get("verdict") or "").lower()
    if status in ("up", "ok", "healthy", "valid", "online", "found", "noerror"):
        return False
    if status in ("down", "unhealthy", "invalid", "expired", "offline", "error", "nxdomain"):
        return True
    return None


def probe(client: TelegraphClient, kind: str, target: str, miner: str | None = None) -> dict:
    intent, params, q = PROBES[kind]
    try:
        a = client.ask(intent, query=q.format(t=target), params=params(target), miner_id=miner)
    except SpendRefused as e:
        return {"kind": kind, "target": target, "outcome": "not_bought", "problem": str(e)}
    return {"kind": kind, "target": target, "intent": intent, "served_by": a["miner_id"],
            "served_by_name": a["miner_name"], "related_party": a["related_party"], "usable": a["usable"],
            "problem": a["problem"], "down": looks_down(a["result"]) if a["usable"] else None,
            "result": a["result"], "receipt_hash": (a["receipt"] or {}).get("receipt_hash"),
            "cost_usd": a["cost_usd"], "latency_ms": a["duration_ms"]}


def investigate(client: TelegraphClient, inc: dict, second: str) -> tuple[list[dict], str]:
    checks = []
    for kind, target in inc.get("external_checks", []):
        c = probe(client, kind, target)
        if c.get("down") is True:  # confirm any failure with a different provider before acting on it
            c["second_opinion"] = probe(client, kind, target, miner=second if second != c.get("served_by") else None)
        checks.append(c)
        time.sleep(0.3)
    read = [c for c in checks if c.get("down") is not None]
    confirmed_down = [c for c in read if c["down"] and (c.get("second_opinion") or {}).get("down") is True]
    if not inc.get("external_checks"):
        finding = "internal: no public service involved"
    elif confirmed_down:
        finding = "customer-facing: a public service is failing, confirmed by two providers"
    elif read and all(c["down"] is False for c in read):
        finding = "public service healthy: impact stays inside the estate"
    else:
        finding = "external state unconfirmed: checks unreadable or providers disagree"
    return checks, finding


def impact(inc: dict, cap: dict, finding: str) -> float:
    severity = {"outage": 1.0, "degraded": 0.5, "warning": 0.2, "suspected": 0.1}[inc["severity"]]
    reach = min(1.0, inc["sites_affected"] / max(1, inc.get("sites_total", inc["sites_affected"]))) ** 0.5
    score = cap["weight"] * severity * (0.4 + 0.6 * reach)
    if finding.startswith("customer-facing"):
        score *= 1.5
    if inc["severity"] == "suspected" and finding.startswith("public service healthy"):
        score *= 0.2  # the monitor's alarm is not borne out from outside
    return round(score, 3)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--second", default="20260828", help="provider asked to confirm any failure")
    ap.add_argument("--budget", type=float, default=0.3)
    ap.add_argument("--related", default="20260828")
    a = ap.parse_args()
    sc = json.load(open(a.scenario))
    caps = sc["capabilities"]
    client = TelegraphClient.from_env(budget_usd=a.budget, receipts_path=a.out.replace(".json", "-receipts.jsonl"),
                                      related_miners=tuple(x for x in a.related.split(",") if x))
    rows = []
    for inc in sc["incidents"]:
        cap = caps[inc["capability"]]
        checks, finding = investigate(client, inc, a.second)
        rows.append({"id": inc["id"], "summary": inc["summary"], "capability": inc["capability"],
                     "business_effect": cap["effect"], "severity": inc["severity"], "sites": inc["sites_affected"],
                     "finding": finding, "impact": impact(inc, cap, finding), "expected_rank": inc["expected_rank"],
                     "action": inc["action"], "checks": checks})
    rows.sort(key=lambda r: -r["impact"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    exact = sum(r["rank"] == r["expected_rank"] for r in rows)
    pairs = [(x, y) for i, x in enumerate(rows) for y in rows[i + 1:]]
    concordant = sum((x["expected_rank"] < y["expected_rank"]) for x, y in pairs)
    report = {"estate": sc["estate"], "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "note": sc["_note"], "spent_usd": round(client.spent_usd, 4),
              "ranking": {"exact_positions": f"{exact}/{len(rows)}", "pairs_in_order": f"{concordant}/{len(pairs)}"},
              "rows": rows}
    json.dump(report, open(a.out, "w"), indent=2)
    lines = [f"# {sc['estate']}: recovery queue", "", "| Rank (expected) | Incident | Capability hit | Severity | External finding | Impact |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['rank']} ({r['expected_rank']}) | {r['summary']} | {r['capability']}: {r['business_effect']} | {r['severity']} | {r['finding']} | {r['impact']} |")
    lines += ["", f"Ranking against the operator's expected order: {exact}/{len(rows)} exact, {concordant}/{len(pairs)} pairs in order. Spent ${client.spent_usd:.2f}."]
    md = "\n".join(lines) + "\n"
    open(a.out.replace(".json", ".md"), "w").write(md)
    print(md)
    for r in rows:
        for c in r["checks"]:
            print(" ", r["id"], c["kind"], c["target"], "down" if c.get("down") else "ok" if c.get("down") is False else "?", c.get("served_by_name"), c.get("problem") or "")


if __name__ == "__main__":
    main()
