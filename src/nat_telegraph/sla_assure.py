"""Network service assurance: is a service-credit claim valid? (Statseeker use case #44)

For each claim, the agent:
  1. reads the provider's own public incident record (Atlassian Statuspage API, live);
  2. applies the contract's terms in code: which components are covered, which incident
     impacts count as downtime, the monthly availability target and the credit tiers;
  3. compares that with the customer's monitoring (Statseeker-style samples in the claim);
  4. buys second opinions from Telegraph's SLA_COMPLIANCE specialists, and records whether
     they agree with the computed outcome. The decision stays in code; disagreement is flagged.

  python -m nat_telegraph.sla_assure --claims sla/claims.json --contracts sla/contracts.json --out results/sla-....json

Contracts here are sample terms for the demonstration, not the providers' actual SLAs.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import time
from typing import Any

import httpx

from .client import SpendRefused, TelegraphClient


def _t(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def incidents(status_host: str) -> list[dict[str, Any]]:
    r = httpx.get(f"https://{status_host}/api/v2/incidents.json", timeout=30)
    r.raise_for_status()
    return r.json()["incidents"]


def counted_downtime(incs: list[dict], contract: dict, month: str) -> tuple[float, list[dict]]:
    """Minutes of downtime the contract counts in `month` (YYYY-MM), and the incidents behind them."""
    covered = set(contract["covered_components"])
    counts = set(contract["counted_impacts"])
    out, total = [], 0.0
    for i in incs:
        if i["created_at"][:7] != month or not i.get("resolved_at"):
            continue
        comps = {c["name"] for c in i.get("components", [])}
        hit = comps & covered
        if not hit or i["impact"] not in counts:
            continue
        mins = (_t(i["resolved_at"]) - _t(i["created_at"])).total_seconds() / 60
        total += mins
        out.append({"name": i["name"], "impact": i["impact"], "start": i["created_at"], "end": i["resolved_at"],
                    "minutes": round(mins, 1), "components": sorted(hit), "url": i.get("shortlink")})
    return total, out


def credit_pct(availability: float, tiers: list[list[float]]) -> int:
    """tiers: [[below_pct, credit_pct], ...] sorted from the highest threshold down."""
    owed = 0
    for below, pct in tiers:
        if availability < below:
            owed = pct
    return int(owed)


def ask_sla(client: TelegraphClient, contract: dict, month_label: str, miner: str | None) -> dict:
    q = (f"Did {contract['provider']} {contract['service']} meet a {contract['target_pct']}% availability SLA "
         f"in {month_label}? Count only {', '.join(contract['counted_impacts'])} incidents on "
         f"{', '.join(contract['covered_components'])}.")
    try:
        a = client.ask("SLA_COMPLIANCE_GENERAL", query=q,
                       params={"service": f"{contract['provider']} {contract['service']}", "period": month_label},
                       miner_id=miner)
    except SpendRefused as e:
        return {"asked": miner or "router", "outcome": "not_bought", "problem": str(e)}
    met = None
    r = a.get("result")
    if isinstance(r, dict):
        for k in ("met", "sla_met", "compliant", "in_compliance", "breached"):
            if isinstance(r.get(k), bool):
                met = (not r[k]) if k == "breached" else r[k]
                break
    return {"asked": miner or "router", "served_by": a["miner_id"], "served_by_name": a["miner_name"],
            "usable": a["usable"], "problem": a["problem"], "met": met, "result": r,
            "receipt_hash": (a["receipt"] or {}).get("receipt_hash"), "cost_usd": a["cost_usd"],
            "latency_ms": a["duration_ms"], "related_party": a["related_party"]}


def judge_opinions(ops: list[dict], d: dict, label: str) -> None:
    """An opinion counts only if it answers for the claimed month. Disagreement is flagged, never overrides."""
    computed_met = d["credit_pct"] == 0
    for o in ops:
        period = str((o.get("result") or {}).get("period") or "")
        if o.get("met") is None:
            o["agrees"] = None
        elif label.lower() not in period.lower():
            o["agrees"] = None
            o["note"] = f"answered for '{period}', not {label}"
        else:
            o["agrees"] = o["met"] == computed_met
    if any(o.get("agrees") is False for o in ops):
        d["review"] = "A paid specialist disagrees for the same month; a person should compare the counting rules before paying out."


def decide(claim: dict, contract: dict, incs: list[dict]) -> dict:
    month = claim["month"]
    y, m = map(int, month.split("-"))
    month_minutes = calendar.monthrange(y, m)[1] * 24 * 60
    if claim["component"] not in contract["covered_components"]:
        return {"decision": "INVALID", "credit_pct": 0, "credit_usd": 0.0,
                "reason": f"{claim['component']} is not covered by this contract (covers {', '.join(contract['covered_components'])}).",
                "counted_minutes": 0, "availability_pct": None, "incidents": []}
    down, used = counted_downtime(incs, contract, month)
    avail = round(100 * (1 - down / month_minutes), 4)
    pct = credit_pct(avail, contract["credit_tiers"])
    usd = round(contract["monthly_fee_usd"] * pct / 100, 2)
    claimed = claim["claimed_credit_pct"]
    if pct == 0:
        decision, reason = "INVALID", (f"Counted availability {avail}% meets the {contract['target_pct']}% target; "
                                       f"incidents of impact outside {contract['counted_impacts']} or on other components don't count.")
    elif claimed > pct:
        decision, reason = "PARTIAL", f"Owed {pct}% (availability {avail}%), not the {claimed}% claimed."
    else:
        decision, reason = "VALID", f"Availability {avail}% is below {contract['target_pct']}%: {pct}% credit owed."
    mon = claim.get("customer_monitoring", {})
    seen = mon.get("outage_minutes")
    note = None
    if seen is not None and down and abs(seen - down) > max(15, 0.25 * down):
        note = f"Customer monitoring saw {seen} min; the provider's record counts {round(down)} min. Credit uses the provider's record; the gap needs a look."
    return {"decision": decision, "credit_pct": pct, "credit_usd": usd, "reason": reason, "monitoring_note": note,
            "counted_minutes": round(down, 1), "availability_pct": avail, "incidents": used}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", required=True)
    ap.add_argument("--contracts", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--opinions", default="router,7410311", help="providers to ask for a second opinion")
    ap.add_argument("--budget", type=float, default=0.3)
    ap.add_argument("--related", default="20260828")
    a = ap.parse_args()
    contracts = {c["id"]: c for c in json.load(open(a.contracts))["contracts"]}
    claims = json.load(open(a.claims))["claims"]
    client = TelegraphClient.from_env(budget_usd=a.budget, receipts_path=a.out.replace(".json", "-receipts.jsonl"),
                                      related_miners=tuple(x for x in a.related.split(",") if x))
    cache: dict[str, list] = {}
    rows = []
    for c in claims:
        k = contracts[c["contract"]]
        if k["status_host"] not in cache:
            cache[k["status_host"]] = incidents(k["status_host"])
        d = decide(c, k, cache[k["status_host"]])
        label = dt.date(int(c["month"][:4]), int(c["month"][5:]), 1).strftime("%B %Y")
        # Coverage is settled by the contract alone; no opinion is bought for an uncovered component.
        ops = [] if d["availability_pct"] is None else [ask_sla(client, k, label, None if o == "router" else o) for o in a.opinions.split(",")]
        judge_opinions(ops, d, label)
        rows.append({"claim": c, "contract": c["contract"], **d, "second_opinions": ops})
        time.sleep(0.3)
    report = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "spent_usd": round(client.spent_usd, 4),
              "note": "Contracts are sample terms, not the providers' actual SLAs. Incidents are the providers' own public records, read live.",
              "rows": rows}
    json.dump(report, open(a.out, "w"), indent=2)
    lines = ["| Claim | Decision | Credit | Availability | Second opinions (met?) |", "|---|---|---|---|---|"]
    for r in rows:
        ops = "; ".join(f"{o.get('served_by_name') or o['asked']}: {o.get('met') if o.get('met') is not None else ('unusable' if not o.get('usable') else 'no verdict')}" for o in r["second_opinions"])
        lines.append(f"| {r['claim']['id']} | **{r['decision']}** | {r['credit_pct']}% (${r['credit_usd']}) | {r['availability_pct']} | {ops} |")
    md = "\n".join(lines) + "\n"
    open(a.out.replace(".json", ".md"), "w").write(md)
    print(md)
    for r in rows:
        print(r["claim"]["id"], "→", r["decision"], "·", r["reason"], ("· " + r["monitoring_note"]) if r.get("monitoring_note") else "")


if __name__ == "__main__":
    main()
