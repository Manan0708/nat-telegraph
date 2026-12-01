# Retailer estate (Walmart-style, #39): recovery queue

| Rank (expected) | Incident | Capability hit | Severity | External finding | Impact |
|---|---|---|---|---|---|
| 1 (1) | SD-WAN primary links down at 37 Texas stores, LTE failover up, POS authorisations taking ~4 s | payments: stores can't take cards; sales stop | degraded | internal: no public service involved | 2.5 |
| 2 (2) | CRC errors rising on DC 6094's warehouse-system uplink; shipments to stores delayed 40 min | fulfilment: distribution centre can't ship to stores | degraded | internal: no public service involved | 2.0 |
| 3 (3) | Handheld-scanner VLAN down in 3 stores; inventory counts not syncing | inventory: shelf counts and replenishment go stale | outage | internal: no public service involved | 1.246 |
| 4 (5) | Guest Wi-Fi access point down at store 2280 | guest: guest Wi-Fi only | outage | internal: no public service involved | 0.409 |
| 5 (4) | Customer probes in two regions report walmart.com checkout errors | ecommerce: online orders and pickup slots fail | suspected | public service healthy: impact stays inside the estate | 0.042 |

Ranking against the operator's expected order: 3/5 exact, 9/10 pairs in order. Spent $0.02.
