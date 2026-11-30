# nat-telegraph

NeMo Agent Toolkit tools that let an agent buy independently ranked intelligence on
[Telegraph](https://telegraphprotocol.com), with the controls an agent needs before it spends.
This is Season II use case #23, NVIDIA Agent Ecosystem × Telegraph.

| Tool | What it does |
|---|---|
| `telegraph_ask` | One paid ask to the network's top-ranked provider for an intent. |
| `telegraph_second_opinion` | The same ask to a named provider, for a second opinion or a rebuy. |

Every answer returns with:

- the result;
- the provider id and name;
- the cost;
- the receipt hash;
- `usable`, a verdict on the evidence. An answer is not usable when the ask failed, the answer is free text instead of fields, it reports `found: false`, or most of its fields are empty. The agent is told never to act on an answer that is not usable.

## Controls

- `max_per_call_usd`: refuses any challenge priced above this, before signing.
- `budget_usd`: stops buying once the workflow has spent this much.
- `intents`: an allow-list of intents the agent may buy.
- `receipts_path`: every paid answer is appended as one JSON line, with the full receipt.
- `related_miners`: providers you operate. Their answers are labelled `related_party`, so they are never presented as independent.

Payment uses the node's escrow scheme. The wallet deposits test USDC once. Each ask then carries an EIP-191 signature over the node's challenge, which proves the wallet asked but cannot move funds. A failed ask is not billed.

## Install

```sh
pip install "nvidia-nat[langchain]>=1.9"
pip install -e integrations/nat-telegraph
nat info components -t function | grep telegraph   # telegraph_ask, telegraph_second_opinion
```

## Run the example agent

```sh
export TELEGRAPH_AGENT_KEY=0x...   # agent wallet, Sepolia test USDC deposited in escrow
export NVIDIA_API_KEY=nvapi-...    # build.nvidia.com, for the NIM model
nat run --config_file integrations/nat-telegraph/configs/procurement-agent.yml \
  --input "Release a 2,500 USD payment to Rosoboronexport, invoiced in CNY? Check sanctions and convert the amount."
```

The agent in `configs/procurement-agent.yml` approves or holds supplier payments, buying each fact it relies on and citing the receipt.

## Tested (1 Dec 2026, Ethereum Sepolia testnet)

These calls went through NAT's own `WorkflowBuilder`, not a mock. The receipts are in `examples/live-receipts-2026-12-01.jsonl`.

| Intent | Provider | Cost | Result |
|---|---|---|---|
| CRYPTO_PRICE_USD (ETH) | 7311 Optivis Crypto Price | $0.01, escrow | price_usd 1638.99 |
| CURRENCY_EXCHANGE_CONVERT (2,500 USD → CNY) | 20260828 PREFLIGHT, **our own miner (related party)** | $0.01, escrow | 16,631.17 |
| SANCTIONS_SCREENING_MATCH_GENERAL | 804211 Cachet Sanctions | $0.01, escrow | match_score 1; `matched`, `lists`, `matches` and `name` null. The gate passed this before the empty-fields rule was added; under the current gate it is **not usable**. |
| SSL_VERIFICATION_CERT (siemens.com) | none ranked; the node answered with a generic model | $0 | Free text ("as of my last update…"). Gate: **not usable**. |
| Any intent at `max_per_call_usd: 0.001` | none | none | Not bought: price $0.0100 is above the cap. |

Not yet tested: a full `nat run` with the NIM model. It needs an `NVIDIA_API_KEY`.

## Tests

```sh
PYTHONPATH=src python -m pytest tests
```
