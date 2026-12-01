"""跨链桥路由配置 — 停用态真实回报与停复桥写口。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, record_change, row_to_dict, rows_to_list
from models import BRIDGE_STATES

router = APIRouter(prefix="/api/xchain/bridges", tags=["bridges"])


class BridgeBody(BaseModel):
    bridge_code: str = Field(min_length=2, max_length=32)
    title: str
    src_chain_id: int
    dst_chain_id: int
    daily_cap_wei: str = "0"
    status: str = "open"
    challenge_hours: int = 72
    note: str = ""


class BridgeStatusBody(BaseModel):
    status: str
    note: str = ""


def _bridge_disabled_at(conn, bridge_id: int) -> float | None:
    """停用时刻：沿革册最近一次 open→closed 的留痕时间。"""
    row = conn.execute(
        "SELECT created_at FROM change_history "
        "WHERE entity_type='bridges' AND entity_id=? AND field_name='status' "
        "AND new_value='closed' ORDER BY id DESC LIMIT 1",
        (bridge_id,),
    ).fetchone()
    if not row:
        return None
    reopen = conn.execute(
        "SELECT created_at FROM change_history "
        "WHERE entity_type='bridges' AND entity_id=? AND field_name='status' "
        "AND old_value='closed' AND id > "
        "(SELECT MAX(id) FROM change_history WHERE entity_type='bridges' AND entity_id=? "
        "AND field_name='status' AND new_value='closed') ORDER BY id LIMIT 1",
        (bridge_id, bridge_id),
    ).fetchone()
    if reopen:
        return None
    return row["created_at"]


@router.get("")
def list_bridges(user=Depends(current_user)):
    with connect() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT b.*, sc.display_name src_name, dc.display_name dst_name "
                "FROM bridges b JOIN chains sc ON sc.id=b.src_chain_id "
                "JOIN chains dc ON dc.id=b.dst_chain_id ORDER BY b.id"
            ).fetchall()
        )
        # 桥态修链核停用痕：回报真实状态，并附停用时刻，禁止桥页假绿。
        for r in rows:
            r["disabled_at"] = _bridge_disabled_at(conn, r["id"]) if r["status"] == "closed" else None
        return rows


@router.post("")
def create_bridge(body: BridgeBody, user=Depends(require_roles("admin"))):
    if body.status not in BRIDGE_STATES:
        raise HTTPException(422, f"桥状态须为 {BRIDGE_STATES} 之一")
    with connect() as conn:
        if conn.execute("SELECT id FROM bridges WHERE bridge_code=?", (body.bridge_code,)).fetchone():
            raise HTTPException(409, "桥码重复")
        cur = conn.execute(
            "INSERT INTO bridges(bridge_code,title,src_chain_id,dst_chain_id,daily_cap_wei,status,challenge_hours,note)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (
                body.bridge_code,
                body.title,
                body.src_chain_id,
                body.dst_chain_id,
                body.daily_cap_wei,
                body.status,
                body.challenge_hours,
                body.note,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM bridges WHERE id=?", (cur.lastrowid,)).fetchone()
        return row_to_dict(row)


@router.post("/{bridge_id}/status")
def update_bridge_status(bridge_id: int, body: BridgeStatusBody, user=Depends(require_roles("admin"))):
    """停用/复桥写口：停用桥禁开意图，状态变更写入沿革册并留审计。"""
    if body.status not in BRIDGE_STATES:
        raise HTTPException(422, f"桥状态须为 {BRIDGE_STATES} 之一")
    with connect() as conn:
        row = conn.execute("SELECT * FROM bridges WHERE id=?", (bridge_id,)).fetchone()
        if not row:
            raise HTTPException(404, "桥不存在")
        old_status = row["status"]
        if old_status == body.status:
            raise HTTPException(409, f"桥已是 {body.status} 态")
        conn.execute("UPDATE bridges SET status=? WHERE id=?", (body.status, bridge_id))
        record_change(conn, "bridges", bridge_id, "status", old_status, body.status, user["username"])
        action = "bridge.disable" if body.status == "closed" else "bridge.reopen"
        audit(conn, user["username"], action, row["bridge_code"], body.note or f"{old_status}->{body.status}")
        conn.commit()
        out = row_to_dict(conn.execute("SELECT * FROM bridges WHERE id=?", (bridge_id,)).fetchone())
        out["disabled_at"] = _bridge_disabled_at(conn, bridge_id)
        return out
