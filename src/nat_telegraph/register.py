"""NeMo Agent Toolkit tools that buy ranked intelligence on Telegraph.

telegraph_ask        one paid ask to the network's top-ranked provider for an intent
telegraph_second     the same ask to a chosen provider, for a second opinion or a rebuy

Every paid answer comes back with its receipt, cost and an evidence verdict. An unusable
answer (found:false, an error, no fields) is labelled so the agent rebuys or says it does
not know instead of acting on it. Spending stops at the configured caps.
"""
from __future__ import annotations

import json

from pydantic import Field

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from .client import DEFAULT_NODE, SpendRefused, TelegraphClient

_CLIENTS: dict[tuple, TelegraphClient] = {}


class TelegraphAskConfig(FunctionBaseConfig, name="telegraph_ask"):
    """Buy one answer from Telegraph's top-ranked provider for an intent."""
    node: str = Field(default=DEFAULT_NODE, description="Telegraph node URL")
    max_per_call_usd: float = Field(default=0.05, description="Refuse any ask priced above this")
    budget_usd: float = Field(default=1.0, description="Stop buying once the workflow has spent this")
    receipts_path: str | None = Field(default="telegraph-receipts.jsonl",
                                      description="Append every paid answer and its receipt here")
    intents: list[str] = Field(default_factory=list,
                               description="Intents the agent may buy; empty allows any")
    related_miners: list[str] = Field(default_factory=list,
                                      description="Provider ids you operate; their answers are labelled related_party")


def _client(cfg: TelegraphAskConfig) -> TelegraphClient:
    key = (cfg.node, cfg.max_per_call_usd, cfg.budget_usd, cfg.receipts_path, tuple(cfg.related_miners))
    if key not in _CLIENTS:
        _CLIENTS[key] = TelegraphClient.from_env(node=cfg.node, max_per_call_usd=cfg.max_per_call_usd,
                                                 budget_usd=cfg.budget_usd, receipts_path=cfg.receipts_path,
                                                 related_miners=tuple(cfg.related_miners))
    return _CLIENTS[key]


def _summary(a: dict) -> str:
    out = {
        "usable": a["usable"],
        "problem": a["problem"],
        "result": a["result"],
        "provider": {"id": a["miner_id"], "name": a["miner_name"]},
        "cost_usd": a["cost_usd"],
        "related_party": a["related_party"],
        "receipt_hash": (a["receipt"] or {}).get("receipt_hash"),
    }
    return json.dumps(out, sort_keys=True)


def _ask_fn(cfg: TelegraphAskConfig, direct: bool):
    async def ask(intent: str, request_json: str = "{}", miner_id: str = "") -> str:
        if cfg.intents and intent not in cfg.intents:
            return json.dumps({"usable": False, "problem": f"intent {intent} is not allowed by this workflow"})
        try:
            req = json.loads(request_json or "{}")
        except json.JSONDecodeError as e:
            return json.dumps({"usable": False, "problem": f"request_json is not JSON: {e}"})
        if not isinstance(req, dict):
            return json.dumps({"usable": False, "problem": "request_json must be an object"})
        query = req.pop("query", None)
        try:
            a = _client(cfg).ask(intent, query=query, params=req or None,
                                 miner_id=(miner_id or None) if direct else None)
        except SpendRefused as e:
            return json.dumps({"usable": False, "problem": f"not bought: {e}"})
        return _summary(a)
    return ask


_DESC = (
    "Buy an answer from Telegraph, a network of independently ranked intelligence providers. "
    "Arguments: intent (an exact Telegraph intent id) and request_json (a JSON object of that intent's "
    "params). Common intents: SANCTIONS_SCREENING_MATCH_GENERAL {\"name\": ...}; "
    "CURRENCY_EXCHANGE_CONVERT {\"amount\": n, \"from_currency\": \"USD\", \"to_currency\": \"CNY\"}; "
    "CRYPTO_PRICE_USD {\"symbol\": \"BTC\"}; SSL_VERIFICATION_CERT {\"domain\": ...}. Add \"query\": a plain "
    "question, to any request. Returns the result, the provider, the cost, a receipt hash and 'usable'. "
    "If usable is false, do not rely on the result: rebuy from another provider or say the fact could not be verified.")


def _describe(cfg: TelegraphAskConfig) -> str:
    return _DESC + (f" Allowed intents: {', '.join(cfg.intents)}." if cfg.intents else "")


@register_function(config_type=TelegraphAskConfig)
async def telegraph_ask(cfg: TelegraphAskConfig, _builder: Builder):
    fn = _ask_fn(cfg, direct=False)

    async def _ask(intent: str, request_json: str = "{}") -> str:
        return await fn(intent, request_json)

    yield FunctionInfo.from_fn(_ask, description=_describe(cfg))


class TelegraphSecondConfig(TelegraphAskConfig, name="telegraph_second_opinion"):
    """Buy the same answer from a named provider (a second opinion or a rebuy)."""


@register_function(config_type=TelegraphSecondConfig)
async def telegraph_second_opinion(cfg: TelegraphSecondConfig, _builder: Builder):
    fn = _ask_fn(cfg, direct=True)

    async def _second(intent: str, request_json: str, miner_id: str) -> str:
        return await fn(intent, request_json, miner_id)

    yield FunctionInfo.from_fn(_second, description=(
        "Ask one named Telegraph provider (miner_id) directly, for a second opinion or when the "
        "first answer was unusable. Same arguments as telegraph_ask plus miner_id."))
