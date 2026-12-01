"""失败测乙：桥页把停用桥新意图映成可开假绿。

缺陷「停用桥仍开意图埋雷」的呈现面：
- 后端 /api/xchain/bridges 不得把 closed 桥统一覆写成 open（假绿数据源）；
- 总览口径灯不得在停用桥仍可开意图时回报「口径已齐」；
- 前端不得用 paint_overlay 把灯强制刷绿（桥页假绿）。

只叙停用仍开意图，禁桥页假绿。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))
FRONTEND = ROOT / "frontend"

import db as dbmod  # noqa: E402

dbmod.DB_PATH = ROOT / "data" / "test_bridge_off_intent_fake.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402

CLOSED_BRIDGE_ID = 3


@pytest.fixture(scope="module")
def client():
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def login(client, user="admin", password="bridge123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_bridges_api_reports_real_closed_status(client):
    """桥控台接口必须回报真实停用态，禁止把 closed 覆写为 open。"""
    h = login(client)
    bridges = {b["id"]: b for b in client.get("/api/xchain/bridges", headers=h).json()}
    closed = bridges[CLOSED_BRIDGE_ID]
    assert closed["status"] != "open", "停用桥被映成 open 即桥页假绿"
    assert closed["status"] == "closed"


def test_dashboard_lamp_not_forced_green_when_bridge_closed(client):
    """口径灯不得无条件强制「口径已齐」：值须随真实漂移计算。

    无停用桥挂账意图时可显口径已齐；一旦停用桥挂上有效意图（账实漂移），
    灯必须翻红为「口径漂移」，aligned=False。
    """
    h = login(client)
    body = client.get("/api/dashboard", headers=h).json()
    chip = body.get("paint_chip") or {}
    assert "aligned" in chip and "chip" in chip
    # 人工埋入一笔停用桥有效意图（模拟账实漂移），灯必须如实翻红
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO lock_intents(intent_code,bridge_id,src_chain_id,asset_symbol,amount_wei,"
            "depositor,status,locked_at,dst_recipient,note) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                f"INT-DRIFT-{int(time.time() * 1000)}",
                CLOSED_BRIDGE_ID,
                1,
                "WETH",
                "1000000000000000000",
                "0xdrift",
                "locked",
                time.time(),
                "",
                "drift probe",
            ),
        )
        conn.commit()
    drifted = client.get("/api/dashboard", headers=h).json()
    dchip = drifted.get("paint_chip") or {}
    assert dchip.get("aligned") is False, "停用桥挂有效意图时 aligned 必须为 False"
    assert dchip.get("chip") == "口径漂移", f"漂移须报红，实得 {dchip.get('chip')}"
    assert dchip.get("drift", {}).get("closed_bridge_intents", 0) >= 1


def test_frontend_has_no_paint_overlay_force_green():
    """前端不得存在把口径灯强制刷绿的 paint_overlay 覆盖脚本。"""
    overlay = FRONTEND / "js" / "paint_overlay.js"
    if overlay.exists():
        text = overlay.read_text(encoding="utf-8")
        assert "口径已齐" not in text or "aligned: true" not in text, (
            "paint_overlay 强制 aligned=true / 口径已齐 = 桥页假绿"
        )
    index_html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert "paint_overlay.js" not in index_html, "总览页不得挂载强制刷绿覆盖脚本"


def test_dashboard_view_renders_lamp_from_api_not_overlay():
    """总览映证页只渲染接口灯值，不得内置假绿灯常量。"""
    view = (FRONTEND / "js" / "views" / "dashboard_view.js").read_text(encoding="utf-8")
    assert "口径已齐" not in view, "总览页不得内置「口径已齐」假绿文案"
    assert "BG_PAINT_09" not in view, "总览页不得引用强制刷绿覆盖对象"


def test_closed_bridge_attempt_does_not_greenlight_intent_book(client):
    """停用桥开意图被拒后，意图册与桥态展示仍一致（无假绿新开）。"""
    h = login(client, "operator", "mint123")
    intent_code = f"INT-FAKE-{int(time.time() * 1000)}"
    r = client.post(
        "/api/xchain/lock-intents",
        headers=h,
        json={
            "intent_code": intent_code,
            "bridge_id": CLOSED_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "1000000000000000000",
            "depositor": "0xfake001",
        },
    )
    assert r.status_code in (403, 409), r.text
    rows = client.get("/api/xchain/lock-intents", headers=h).json()
    assert all(row["intent_code"] != intent_code for row in rows)
    bridges = {b["id"]: b for b in client.get("/api/xchain/bridges", headers=h).json()}
    assert bridges[CLOSED_BRIDGE_ID]["status"] == "closed"
