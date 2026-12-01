"""原链锁定意图登记 — 停用桥禁开新意图（甲路径整笔拒写）。"""
from __future__ import annotations

import sqlite3
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, row_to_dict, rows_to_list, record_change
from policies import guard_write_path

router = APIRouter(prefix="/api/xchain/lock-intents", tags=["lock-intents"])

# 停用桥仍开意图埋雷：closed 为停用态，停用禁开意图，禁偷开意图。
# 甲路径：停桥仍开新意图时整笔拒写，意图正式册禁止增号；不得混用乙路径影子草案。
BLOCKED_BRIDGE_STATUSES = ("closed",)


class IntentBody(BaseModel):
    intent_code: str = Field(min_length=2, max_length=40)
    bridge_id: int
    src_chain_id: int
    asset_symbol: str
    amount_wei: str
    depositor: str
    dst_recipient: str = ""
    note: str = ""


def require_bridge_open_for_intent(conn: sqlite3.Connection, bridge_id: int) -> sqlite3.Row:
    """跨文件共用闸：锁定意图新开前校验桥停用态。

    跨链桥服务与锁定意图服务分属两文件，停用态必须在意图写口同闸拦截，
    避免账实漂移（停用桥仍挂正式意图）。
    """
    br = conn.execute("SELECT * FROM bridges WHERE id=?", (bridge_id,)).fetchone()
    if not br:
        raise HTTPException(404, "桥不存在")
    if br["status"] in BLOCKED_BRIDGE_STATUSES:
        raise HTTPException(409, f"桥已停用（{br['status']}），禁止新开锁定意图")
    return br


@router.get("")
def list_intents(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT li.*, b.title bridge_title, b.status bridge_status "
                "FROM lock_intents li "
                "JOIN bridges b ON b.id=li.bridge_id ORDER BY li.id DESC"
            ).fetchall()
        )


@router.post("")
def create_intent(body: IntentBody, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        try:
            require_bridge_open_for_intent(conn, body.bridge_id)
        except HTTPException as exc:
            # 败阵修包留痕不记成功：拒写先落失败审计痕（不写意图正式册），再整笔拒回。
            audit(
                conn,
                user["username"],
                "intent.create.denied",
                body.intent_code,
                f"bridge_off_intent 停用桥禁开意图 bridge_id={body.bridge_id} status=closed",
            )
            conn.commit()
            raise exc
        if conn.execute("SELECT id FROM lock_intents WHERE intent_code=?", (body.intent_code,)).fetchone():
            raise HTTPException(409, "意图号重复")
        cur = conn.execute(
            "INSERT INTO lock_intents(intent_code,bridge_id,src_chain_id,asset_symbol,amount_wei,depositor,"
            "status,locked_at,dst_recipient,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                body.intent_code,
                body.bridge_id,
                body.src_chain_id,
                body.asset_symbol,
                body.amount_wei,
                body.depositor,
                "draft",
                None,
                body.dst_recipient,
                body.note,
            ),
        )
        conn.commit()
        return get_intent(cur.lastrowid, user)


@router.get("/{intent_id}")
def get_intent(intent_id: int, user=Depends(current_user)):
    with connect() as conn:
        row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
        if not row:
            raise HTTPException(404, "意图不存在")
        return row_to_dict(row)


@router.post("/{intent_id}/lock")
def lock_on_origin(intent_id: int, user=Depends(require_roles("operator", "admin"))):
    with connect() as conn:
        guard_write_path(conn, f"intent:{intent_id}", user["username"])
        row = conn.execute("SELECT * FROM lock_intents WHERE id=?", (intent_id,)).fetchone()
        if not row:
            raise HTTPException(404, "意图不存在")
        if row["status"] != "draft":
            raise HTTPException(409, "仅草案可锁定原链")
        conn.execute(
            "UPDATE lock_intents SET status='locked', locked_at=? WHERE id=?",
            (time.time(), intent_id),
        )
        record_change(conn, "lock_intents", intent_id, "status", "draft", "locked", user["username"])
        audit(conn, user["username"], "intent.lock", row["intent_code"], row["amount_wei"])
        conn.commit()
        return get_intent(intent_id, user)
