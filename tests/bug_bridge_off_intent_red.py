"""失败测甲（修刻壬锚·独占先红）：停用桥仍增正式意图。

缺陷「停用桥仍开意图埋雷」复现：跨链桥服务与锁定意图服务跨文件，
桥 status='closed' 时 POST /api/xchain/lock-intents 必须整笔拒写，
意图正式册（lock_intents 表）禁止增号。

口径：甲路径整笔拒写，禁止挂起影子草案（乙路径不得混用）。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

dbmod.DB_PATH = ROOT / "data" / "test_bridge_off_intent_red.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402

CLOSED_BRIDGE_ID = 3  # fixtures/bridges.json: BG-OFF-09 status=closed
OPEN_BRIDGE_ID = 1


@pytest.fixture(scope="module")
def client():
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def login(client, user="operator", password="mint123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _count_intents(client, h, intent_code: str) -> int:
    rows = client.get("/api/xchain/lock-intents", headers=h).json()
    return sum(1 for r in rows if r["intent_code"] == intent_code)


def _count_bridge_intents(conn, bridge_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) c FROM lock_intents WHERE bridge_id=?", (bridge_id,)
    ).fetchone()["c"]


def test_closed_bridge_fixture_is_seeded_closed(client):
    """夹具钉：BG-OFF-09 必须以 closed 停用态在册。"""
    h = login(client)
    bridges = {b["id"]: b for b in client.get("/api/xchain/bridges", headers=h).json()}
    assert CLOSED_BRIDGE_ID in bridges
    assert bridges[CLOSED_BRIDGE_ID]["status"] == "closed"


def test_create_intent_on_closed_bridge_rejected(client):
    """停用桥新开意图：须整笔拒写（409），意图正式册零增。"""
    h = login(client)
    intent_code = f"INT-OFF-RED-{int(time.time() * 1000)}"
    with dbmod.connect() as conn:
        before = _count_bridge_intents(conn, CLOSED_BRIDGE_ID)
    r = client.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": intent_code,
            "bridge_id": CLOSED_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "1000000000000000000",
            "depositor": "0xoff001",
        },
    )
    assert r.status_code == 409, f"停用桥开意图应整笔拒写，实得 {r.status_code}: {r.text}"
    with dbmod.connect() as conn:
        after = _count_bridge_intents(conn, CLOSED_BRIDGE_ID)
    assert after == before, "停用桥拒写后意图正式册禁止增号"
    assert _count_intents(client, h, intent_code) == 0, "意图号不得出现在正式册"


def test_no_shadow_draft_for_closed_bridge_intent(client):
    """甲路径口径：拒写即终局，禁止落挂起影子草案（乙路径不得混用）。"""
    h = login(client)
    intent_code = f"INT-OFF-SHADOW-{int(time.time() * 1000)}"
    r = client.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": intent_code,
            "bridge_id": CLOSED_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "2000000000000000000",
            "depositor": "0xoff002",
        },
    )
    assert r.status_code in (403, 409)
    rows = client.get("/api/xchain/lock-intents", headers=h).json()
    hit = [r for r in rows if r["intent_code"] == intent_code]
    assert hit == [], "停用桥意图不得挂起为影子草案"


def test_rejected_intent_leaves_failure_trace_not_success(client):
    """败阵修包留痕不记成功：拒写须留审计痕，且无成功类审计动作。"""
    h = login(client, "admin", "bridge123")
    intent_code = f"INT-OFF-AUD-{int(time.time() * 1000)}"
    r = client.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": intent_code,
            "bridge_id": CLOSED_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "USDC",
            "amount_wei": "1000",
            "depositor": "0xoff003",
        },
    )
    assert r.status_code in (403, 409)
    audits = client.get("/api/audit?limit=500", headers=h).json()
    success = [
        a for a in audits
        if intent_code in (a.get("target", "") + a.get("detail", ""))
        and a.get("action") in ("intent.create", "intent.lock", "mint.official")
    ]
    assert success == [], "停用桥拒写不得记成功类审计"
    trace = [
        a for a in audits
        if intent_code in (a.get("target", "") + a.get("detail", ""))
        or ("bridge_off" in a.get("action", ""))
    ]
    assert trace, "停用桥拒写须留失败留痕（审计日志）"


def test_open_bridge_still_allows_intent(client):
    """对照：开放桥新开意图不受影响，证明拦截只针对停用态。"""
    h = login(client)
    intent_code = f"INT-OPEN-OK-{int(time.time() * 1000)}"
    r = client.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": intent_code,
            "bridge_id": OPEN_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "1000000000000000000",
            "depositor": "0xopen001",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "draft"
    assert _count_intents(client, h, intent_code) == 1
