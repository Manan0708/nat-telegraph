import base64, json
from eth_account import Account
from eth_account.messages import encode_defunct
from nat_telegraph.client import escrow_header, evidence_problem

KEY = "0x" + "11" * 32

def test_escrow_header_signs_the_template():
    req = {"scheme": "escrow", "network": "eip155:11155111", "payTo": "0xabc", "amount": "10000",
           "extra": {"message": "pay {from} {nonce} {validAfter} {validBefore}"}}
    env = json.loads(base64.b64decode(escrow_header(KEY, req, now=1000)))
    a = env["payload"]["authorization"]
    assert (a["value"], a["validAfter"], a["validBefore"]) == ("10000", "990", "1060")
    msg = f"pay {a['from'].lower()} {a['nonce']} 990 1060"
    assert Account.recover_message(encode_defunct(text=msg), signature=env["payload"]["signature"]) == a["from"]

def test_evidence_gate():
    ok = {"ok": True, "result": {"price_usd": 1.0}}
    assert evidence_problem(ok) is None
    assert evidence_problem({"ok": True, "result": "I cannot provide real-time rates"})
    assert evidence_problem({"ok": True, "result": {"found": False}})
    assert evidence_problem({"ok": True, "result": {"a": None, "b": None, "c": 1}})
    assert evidence_problem({"ok": False, "error": "HTTP 502"}) == "HTTP 502"
