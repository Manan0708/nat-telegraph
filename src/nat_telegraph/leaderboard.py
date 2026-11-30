"""A leaderboard by price per verified correct answer, built from benchmark reports.

  python -m nat_telegraph.leaderboard results/model-economy-*.json > leaderboard.html
"""
from __future__ import annotations

import html
import json
import sys

from .benchmark import summarize


def page(reports: list[dict]) -> str:
    rows = [r for rep in reports for r in rep["rows"]]
    board = summarize(rows)
    runs = ", ".join(f"{html.escape(r['workload'])} ({r['run_at']})" for r in reports)
    tasks = sorted({r["task"] for r in rows})
    paid = [r for r in rows if r.get("receipt_hash")]
    spent = sum(r.get("cost_usd") or 0 for r in rows)
    excluded = sum((rep.get("excluded") or {}).get("count", 0) for rep in reports)
    why = " ".join(sorted({(rep.get("excluded") or {}).get("why", "") for rep in reports} - {""}))
    note = f"<p>{excluded} further asks are left out, unbilled: {html.escape(why)}</p>" if excluded else ""

    def name(s: dict) -> str:
        n = html.escape(s["provider"] if s["provider"] != "router" else "Telegraph router (top-ranked pick)")
        named = [x for x in s["names"] if x]
        if named and s["provider"] != "router":
            n += f" <span class=sub>{html.escape(', '.join(named))}</span>"
        elif named:
            n += f" <span class=sub>served by {html.escape(', '.join(named))}</span>"
        if s["related_party"]:
            n += " <span class=tag>related party</span>"
        return n

    body = "\n".join(
        f"<tr><td>{i}</td><td>{name(s)}</td><td>{s['correct']}/{s['tasks']}</td><td>{s['wrong']}</td>"
        f"<td>{s['unusable']}</td><td>{s['median_latency_ms']:,} ms</td><td>${s['spent_usd']:.2f}</td>"
        f"<td class=num>{'$%.4f' % s['cost_per_correct_usd'] if s['cost_per_correct_usd'] is not None else 'no correct answer'}</td></tr>"
        for i, s in enumerate(board, 1))
    detail = "\n".join(
        f"<tr><td>{html.escape(r['task'])}</td><td>{html.escape(r['provider'])}</td>"
        f"<td>{html.escape(str(r.get('served_by_name') or ''))}</td><td class={r['outcome']}>{r['outcome']}</td>"
        f"<td>{html.escape(str(r.get('expected')))}</td>"
        f"<td><code>{html.escape((r.get('receipt_hash') or '')[:18])}</code></td></tr>"
        for r in rows)
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Price per verified correct answer · Telegraph providers</title>
<style>
:root{{color-scheme:light dark;--fg:#1b1b1f;--mut:#666;--bg:#fff;--line:#e3e3e8;--acc:#0a7d4f}}
@media(prefers-color-scheme:dark){{:root{{--fg:#ececf1;--mut:#9a9aa5;--bg:#141417;--line:#2c2c33;--acc:#4fd39a}}}}
body{{font:15px/1.5 system-ui,sans-serif;color:var(--fg);background:var(--bg);max-width:1040px;margin:2rem auto;padding:0 1rem}}
h1{{font-size:1.5rem;margin:0 0 .3rem}} p{{color:var(--mut);margin:.3rem 0}}
.boundary{{border:1px solid var(--line);border-left:4px solid var(--acc);padding:.6rem .8rem;margin:1rem 0;color:var(--fg)}}
table{{border-collapse:collapse;width:100%;margin:1rem 0 2rem;font-variant-numeric:tabular-nums}}
th,td{{text-align:left;padding:.45rem .5rem;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}}
.num{{font-weight:600}} .sub{{color:var(--mut);font-size:.85em}}
.tag{{font-size:.75em;border:1px solid var(--mut);border-radius:4px;padding:0 .3em;color:var(--mut)}}
.correct{{color:var(--acc)}} .wrong{{color:#d0453a}} .unusable,.unreadable{{color:var(--mut)}}
code{{font-size:.85em}}
</style></head><body>
<h1>Price per verified correct answer</h1>
<p>Telegraph providers, ranked by what a correct answer actually costs, not by benchmark score.
Each answer was bought through Telegraph and checked against a settled public answer.</p>
<div class=boundary><b>What is real and what is standing in:</b> every request was a real paid Telegraph ask on
<b>Ethereum Sepolia testnet</b>, paid in test USDC from escrow ({len(paid)} paid asks, ${spent:.2f} test USDC). Answers are real
provider answers. Test USDC has no monetary value. "Related party" marks our own miner (PREFLIGHT, 20260828).</div>
<table><thead><tr><th>#</th><th>Provider</th><th>Correct</th><th>Wrong</th><th>Unusable</th><th>Median latency</th><th>Spent</th><th>Price per correct answer</th></tr></thead>
<tbody>{body}</tbody></table>
<p>Ranked by correct answers, then price per correct answer, then latency. An answer is <i>unusable</i> when it was
free text without fields, reported nothing found, or had most fields empty. Tasks: {len(tasks)}. Runs: {runs}.</p>
{note}
<h2 style="font-size:1.1rem">Every answer</h2>
<table><thead><tr><th>Task</th><th>Asked</th><th>Served by</th><th>Outcome</th><th>Expected</th><th>Receipt</th></tr></thead>
<tbody>{detail}</tbody></table>
<p>Method and code: <code>integrations/nat-telegraph</code> (<code>benchmark.py</code>, <code>workloads/</code>). Anyone can rerun it with a Sepolia wallet.</p>
</body></html>
"""


def main() -> None:
    reports = [json.load(open(p)) for p in sys.argv[1:]]
    sys.stdout.write(page(reports))


if __name__ == "__main__":
    main()
