"""争用失败测：双请求抢「修链bridge_off_intent争用」。

并发位：两个写请求同时对同一停用桥新开锁定意图。
口径：停用桥禁开意图，并发下两笔都必须拒写，意图正式册零增；
败阵修包留痕不记成功（只允许失败留痕，禁止成功类审计）。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

dbmod.DB_PATH = ROOT / "data" / "test_bridge_off_intent_race.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402

CLOSED_BRIDGE_ID = 3  # BG-OFF-09 status=closed
RACE_SLUG = "修链bridge_off_intent争用"


@pytest.fixture(scope="module")
def client():
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def login(client, user="operator", password="mint123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _bridge_intent_count() -> int:
    with dbmod.connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM lock_intents WHERE bridge_id=?", (CLOSED_BRIDGE_ID,)
        ).fetchone()["c"]


def test_dual_requests_race_on_closed_bridge_both_rejected(client):
    """双请求抢修链bridge_off_intent争用：停用桥前两笔皆拒，零增号。"""
    h1 = login(client)
    h2 = login(client)
    barrier = threading.Barrier(2)
    results: list[dict] = []
    errors: list[BaseException] = []

    def worker(idx: int, headers: dict) -> None:
        intent_code = f"INT-RACE-{idx}-{int(time.time() * 1000)}"
        payload = {
            "intent_code": intent_code,
            "bridge_id": CLOSED_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "1000000000000000000",
            "depositor": f"0xrace{idx}",
            "note": RACE_SLUG,
        }
        try:
            barrier.wait(timeout=10)
            r = client.post("/api/xchain/lock-intents", headers=headers, json=payload)
            results.append({"idx": idx, "intent_code": intent_code, "status": r.status_code})
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=(1, h1))
    t2 = threading.Thread(target=worker, args=(2, h2))
    before = _bridge_intent_count()
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert errors == [], f"争用线程异常：{errors!r}"
    assert len(results) == 2, f"应列出双请求抢{RACE_SLUG}，实得 {results!r}"
    assert sorted(r["status"] for r in results) == [409, 409], (
        f"停用桥争用双请求皆须拒写(409)，实得 {results!r}"
    )
    after = _bridge_intent_count()
    assert after == before, "停用桥争用拒写后意图正式册禁止增号"

    h_admin = login(client, "admin", "bridge123")
    rows = client.get("/api/xchain/lock-intents", headers=h_admin).json()
    codes = {r["intent_code"] for r in rows}
    for r in results:
        assert r["intent_code"] not in codes, "败方意图号不得入正式册"


def test_race_losers_leave_failure_trace_no_success(client):
    """败阵修包留痕不记成功：争用拒写只留失败痕，无成功类审计。"""
    h1 = login(client)
    h2 = login(client)
    barrier = threading.Barrier(2)
    meta: list[dict] = []

    def worker(idx: int, headers: dict) -> None:
        intent_code = f"INT-RACE-TRC-{idx}-{int(time.time() * 1000)}"
        meta.append({"intent_code": intent_code})
        try:
            barrier.wait(timeout=10)
            client.post(
                "/api/xchain/lock-intents",
                headers=headers,
                json={
                    "intent_code": intent_code,
                    "bridge_id": CLOSED_BRIDGE_ID,
                    "src_chain_id": 1,
                    "asset_symbol": "USDC",
                    "amount_wei": "1000",
                    "depositor": f"0xtrace{idx}",
                    "note": RACE_SLUG,
                },
            )
        except BaseException:  # noqa: BLE001
            pass

    t1 = threading.Thread(target=worker, args=(1, h1))
    t2 = threading.Thread(target=worker, args=(2, h2))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    assert len(meta) == 2

    h_admin = login(client, "admin", "bridge123")
    audits = client.get("/api/audit?limit=500", headers=h_admin).json()
    for m in meta:
        code = m["intent_code"]
        related = [
            a for a in audits
            if code in (a.get("target", "") + a.get("detail", ""))
        ]
        success = [a for a in related if a.get("action") in ("intent.create", "intent.lock", "mint.official")]
        assert success == [], f"{code} 争用败方不得记成功审计"
        assert related, f"{code} 争用败方须留失败留痕"
