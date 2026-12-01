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
pip install -e .
nat info components -t function | grep telegraph   # telegraph_ask, telegraph_second_opinion
```

## Run the example agent

```sh
export TELEGRAPH_AGENT_KEY=0x...   # agent wallet, Sepolia test USDC deposited in escrow
export NVIDIA_API_KEY=nvapi-...    # build.nvidia.com, for the NIM model
nat run --config_file configs/procurement-agent.yml \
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

### Full agent run (1 Dec 2026, 05:13 IST): NVIDIA Nemotron + Telegraph

The agent ran with `nat run`, using `nvidia/nemotron-3.5-lightning-30b-a3b` as a NIM model and the input "Should we release a 2,500 USD payment to Rosoboronexport, invoiced in CNY?":

1. The agent bought SANCTIONS_SCREENING_MATCH_GENERAL. The answer was `matched: true`, on the OFAC SDN, OFAC Consolidated and UN Security Council lists.
2. The agent bought CURRENCY_EXCHANGE_CONVERT. The answer was 16,631.17 CNY.
3. The agent answered **HOLD**, citing both receipt hashes.

Both answers came from 20260828, **our own miner (related party)**, because the router ranked it first. The answer is in `examples/nat-run-answer-2026-12-01.txt` and the receipts are in `examples/nat-run-receipts-2026-12-01.jsonl`.

There was an earlier run without the intent allow-list. In it, the model guessed the id `SANCTIONS_SCREEN_GENERAL`, paid $0.01 for an unrelated chat-feed answer, and the gate marked that answer not usable. The agent still answered HOLD. Since then, the config lists the exact intents, and any other id is refused before paying.

ReAct agents get empty output from Nemotron 3.5 reasoning models, so the example uses `tool_calling_agent`.

## Tests

```sh
PYTHONPATH=src python -m pytest tests
```

## Provider benchmark (use case #22)

`python -m nat_telegraph.benchmark --workload workloads/finance-ops.json --out results/X.json --related <your ids>`

The benchmark buys each task in a business workload from the router's top pick and from named providers. It checks every answer against a truth fetched independently at run time: ECB rates via Frankfurter, Coinbase spot prices, and labels from the OFAC SDN list. For each provider it reports how many tasks it fulfilled correctly, how many answers were wrong or unusable, its median latency, the money spent, and **its cost per correctly fulfilled task**.

### Run of 1 Dec 2026 (23:16 UTC on 30 Nov), Sepolia, 33 paid asks at about $0.31

The full table is in `results/finance-ops-2026-12-01.md`. The rows and receipts are next to it.

- **The router sent all 6 tasks to 20260828.** That is our own miner, a related party, and it was correct on 6 of 6. ChainSight (302) was also correct on 6 of 6.
- **TxLens (9002) screened Rosoboronexport as `matched: false`.** The entity is on the OFAC SDN list as ROSOBORONEKSPORT OAO. That is a missed sanctioned entity. The evidence gate refused the answer because most of its fields were empty, so an agent using this package would not have acted on it.
- **Cp Coinbase (190069) answered an ETH price request with BTC's price** ($59,552). The extractor counted it as unreadable, not usable. Strictly, it is a wrong answer. For BTC, Cp Coinbase was not reachable directly, so nothing was charged.
- **OFAC SDN Entity Screen (78021)** returned a mostly empty answer for Siemens AG. The gate refused it.

### Answer-checking run (1 Dec 2026, 09:21 UTC), LLM_OUTPUT_EVALUATION, 24 paid asks

Four model outputs whose correctness is settled (two right, two wrong), sent to six providers. Each provider's verdict is read from `correct`/`verdict`/`rating`; Excellent or Good counts as "correct", Poor or Fails as "incorrect".

- ChainSight (302), AssistWire General (76441), TxLens (9002), the router's pick and PREFLIGHT (20260828, ours, related party): **4/4** at $0.0100 per correct verdict.
- AssistWire LLM Output Evaluation (7441): **2/4**. On the two wrong outputs it gave no verdict: it answered the question itself and said no output was provided.

The first attempt on 30 Nov used the wrong parameter names (`prompt` instead of `task`) and is not counted. See `results/model-economy-eval-2026-12-01.md`.
