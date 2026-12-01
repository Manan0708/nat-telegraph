# Pharmacy estate (CVS-style, #40): recovery queue

| Rank (expected) | Incident | Capability hit | Severity | External finding | Impact |
|---|---|---|---|---|---|
| 1 (1) | Claims-adjudication timeouts at 120 pharmacies after a router change in the Ohio data centre | prescriptions: prescriptions can't be filled or adjudicated; patients wait | degraded | internal: no public service involved | 3.0 |
| 2 (2) | Front-store POS packet loss of 6% across 45 stores in one region | payments: front-store can't take cards | degraded | internal: no public service involved | 2.5 |
| 3 (3) | Drug-inventory sync job failing at 8 stores (WAN fine, app port blocked) | inventory: drug inventory and reorders go stale | outage | internal: no public service involved | 1.254 |
| 4 (5) | Label printers offline at 2 stores | printing: label and receipt printing | outage | internal: no public service involved | 0.818 |
| 5 (4) | Monitoring alarm: cvs.com pharmacy pages failing TLS from one probe | ecommerce: online refills and pickup notices fail | suspected | public service healthy: impact stays inside the estate | 0.039 |

Ranking against the operator's expected order: 3/5 exact, 9/10 pairs in order. Spent $0.02.
