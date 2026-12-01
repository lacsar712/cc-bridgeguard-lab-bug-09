# -*- coding: utf-8 -*-
"""双会话争用脚本 · duel_bug_bridge_off_intent。

并发位「修链bridge_off_intent争用」：两个独立登录会话同时向停用桥
（BG-OFF-09, status=closed）新开锁定意图。

口径（甲路径，禁与乙路径混用）：
- 双请求皆须 409 整笔拒写，意图正式册零增；
- 败阵修包留痕不记成功：只允许 intent.create.denied 失败痕，
  禁止出现 intent.create / intent.lock / mint.official 成功审计。

运行：python -I scripts/duel_bug_bridge_off_intent.py
退出码 0 = 争用守闸成功；非 0 = 守闸失败（埋雷复现/回归）。
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import db as dbmod  # noqa: E402

dbmod.DB_PATH = ROOT / "data" / "duel_bridge_off_intent.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402

CLOSED_BRIDGE_ID = 3
RACE_SLUG = "修链bridge_off_intent争用"
SUCCESS_ACTIONS = ("intent.create", "intent.lock", "mint.official")


def login(client: TestClient, username: str, password: str) -> dict:
    r = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def bridge_intent_count() -> int:
    with dbmod.connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM lock_intents WHERE bridge_id=?",
            (CLOSED_BRIDGE_ID,),
        ).fetchone()["c"]


def main() -> int:
    dbmod.init_db()
    client = TestClient(app)
    # 两个独立会话（双会话），分别登录不同操作员。
    h1 = login(client, "operator", "mint123")
    h2 = login(client, "admin", "bridge123")
    barrier = threading.Barrier(2)
    outcomes: list[dict] = []
    errors: list[BaseException] = []

    def duelist(idx: int, headers: dict, holder: str) -> None:
        intent_code = f"INT-DUEL-{idx}-{int(time.time() * 1000)}"
        payload = {
            "intent_code": intent_code,
            "bridge_id": CLOSED_BRIDGE_ID,
            "src_chain_id": 1,
            "asset_symbol": "WETH",
            "amount_wei": "1000000000000000000",
            "depositor": f"0xduel{idx}",
            "note": RACE_SLUG,
        }
        try:
            barrier.wait(timeout=10)
            r = client.post("/api/xchain/lock-intents", headers=headers, json=payload)
            outcomes.append(
                {"idx": idx, "holder": holder, "intent_code": intent_code, "status": r.status_code}
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    before = bridge_intent_count()
    t1 = threading.Thread(target=duelist, args=(1, h1, "operator"))
    t2 = threading.Thread(target=duelist, args=(2, h2, "admin"))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    print(f"[duel] 双请求抢「{RACE_SLUG}」结果：{outcomes}")
    ok = True

    if errors:
        ok = False
        print(f"[duel] 线程异常：{errors!r}")
    if len(outcomes) != 2:
        ok = False
        print("[duel] 失败：未列出双请求")
    if any(o["status"] != 409 for o in outcomes):
        ok = False
        print("[duel] 失败：停用桥争用存在未拒写请求（应双双 409）")
    if bridge_intent_count() != before:
        ok = False
        print("[duel] 失败：停用桥意图正式册发生增号")
    else:
        print("[duel] 意图正式册零增：守闸成立")

    audits = client.get(
        "/api/audit?limit=500",
        headers=h2,
    ).json()
    for o in outcomes:
        code = o["intent_code"]
        related = [
            a for a in audits
            if code in (a.get("target", "") + a.get("detail", ""))
        ]
        bad = [a for a in related if a.get("action") in SUCCESS_ACTIONS]
        denied = [a for a in related if a.get("action") == "intent.create.denied"]
        if bad:
            ok = False
            print(f"[duel] 失败：{code} 败阵被记成功审计 {bad!r}")
        if not denied:
            ok = False
            print(f"[duel] 失败：{code} 缺少失败留痕 intent.create.denied")
        else:
            print(f"[duel] {code} 留痕不记成功：{[a['action'] for a in denied]}")

    print("[duel] 结论：", "通过（停用桥禁开意图，双会话争用守闸）" if ok else "不通过（埋雷复现）")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
