# -*- coding: utf-8 -*-
"""bridgeguard-bugfix-09 端到端核验（对运行中的 uvicorn 发真实 HTTP 请求）。"""
from __future__ import annotations

import json
import time
import urllib.request

BASE = "http://127.0.0.1:12439"


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


status, login = call("POST", "/api/auth/login", body={"username": "admin", "password": "bridge123"})
assert status == 200, login
token = login["token"]

print("== 1. 桥真实状态（closed 不得映 open） ==")
_, bridges = call("GET", "/api/xchain/bridges", token)
for b in bridges:
    print(f"  bridge#{b['id']} {b['bridge_code']} status={b['status']} disabled_at={b.get('disabled_at')}")
assert {b["id"]: b["status"] for b in bridges}[3] == "closed"

print("== 2. 停用桥新开意图整笔拒写 ==")
code = f"INT-E2E-{int(time.time() * 1000)}"
st, body = call("POST", "/api/xchain/lock-intents", token, {
    "intent_code": code, "bridge_id": 3, "src_chain_id": 1,
    "asset_symbol": "WETH", "amount_wei": "1", "depositor": "0xe2e",
})
print(f"  status={st} detail={body.get('detail')}")
assert st == 409
_, intents = call("GET", "/api/xchain/lock-intents", token)
assert all(i["intent_code"] != code for i in intents), "意图正式册零增"

print("== 3. 开放桥对照可开 ==")
st, body = call("POST", "/api/xchain/lock-intents", token, {
    "intent_code": code + "-O", "bridge_id": 1, "src_chain_id": 1,
    "asset_symbol": "WETH", "amount_wei": "1", "depositor": "0xe2o",
})
print(f"  status={st} intent_status={body.get('status')} bridge_status={body.get('bridge_status')}")
assert st == 200 and body["status"] == "draft"

print("== 4. 总览灯随真实口径 ==")
_, dash = call("GET", "/api/dashboard", token)
print(f"  aligned={dash['paint_chip']['aligned']} chip={dash['paint_chip']['chip']} "
      f"closed_bridges={dash['closed_bridges']} drift={dash['drift_detail']}")
assert dash["paint_chip"]["aligned"] is True and dash["paint_chip"]["chip"] == "口径已齐"

print("== 5. 停桥/复桥写口与停用时刻 ==")
st, body = call("POST", "/api/xchain/bridges/1/status", token, {"status": "closed", "note": "e2e 停桥"})
print(f"  disable status={st} bridge_status={body['status']} disabled_at={body.get('disabled_at') is not None}")
assert st == 200 and body["status"] == "closed" and body["disabled_at"] is not None
st, body = call("POST", "/api/xchain/lock-intents", token, {
    "intent_code": code + "-C", "bridge_id": 1, "src_chain_id": 1,
    "asset_symbol": "WETH", "amount_wei": "1", "depositor": "0xe2c",
})
print(f"  停桥后开意图 status={st}")
assert st == 409
st, body = call("POST", "/api/xchain/bridges/1/status", token, {"status": "open", "note": "e2e 复桥"})
print(f"  reopen status={st} disabled_at={body.get('disabled_at')}")
assert st == 200 and body["status"] == "open" and body["disabled_at"] is None

print("== 6. 赎回/挑战列表带桥态（跨模块联查） ==")
_, redeems = call("GET", "/api/xchain/redeem-books", token)
_, challenges = call("GET", "/api/xchain/challenge-locks", token)
print(f"  redeem[0] bridge_status={redeems[0].get('bridge_status')} {redeems[0].get('bridge_code')}")
print(f"  challenge[0] bridge_status={challenges[0].get('bridge_status')} {challenges[0].get('bridge_code')}")
assert "bridge_status" in redeems[0] and "bridge_status" in challenges[0]

print("== 7. 对账跑批漂移细项（影子赎账不入正式口径） ==")
st, run = call("POST", "/api/xchain/reconcile/runs", token,
               {"run_code": f"RC-E2E-{int(time.time())}", "bridge_id": 3})
print(f"  status={st} mismatch={run['mismatch_count']} detail={run['drift_detail']}")
assert st == 200 and "shadow_books_excluded" in run["drift_detail"]

print("== 8. 失败留痕不记成功 ==")
_, audits = call("GET", "/api/audit?limit=500", token)
related = [a for a in audits if code in (a.get("target", "") + a.get("detail", ""))]
print(f"  actions={[a['action'] for a in related]}")
assert any(a["action"] == "intent.create.denied" for a in related)
assert not any(a["action"] in ("intent.create", "intent.lock", "mint.official") for a in related)

print("\nE2E ALL PASSED")
