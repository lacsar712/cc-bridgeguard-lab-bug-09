"""桥两侧余额对账跑批 — 影子赎账纠偏，停用桥挂账计漂移。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import connect, row_to_dict, rows_to_list

router = APIRouter(prefix="/api/xchain/reconcile", tags=["reconcile"])


class ReconcileBody(BaseModel):
    run_code: str = Field(min_length=2, max_length=32)
    bridge_id: int
    note: str = ""


def _bridge_drift(conn, bridge_id: int) -> dict:
    """细项对账：停用桥挂账意图 + 正式铸赎计数差；影子草案不计正式账。"""
    closed_bridge_intents = conn.execute(
        "SELECT COUNT(*) c FROM lock_intents li JOIN bridges b ON b.id=li.bridge_id "
        "WHERE li.bridge_id=? AND b.status='closed' AND li.status NOT IN ('void','released')",
        (bridge_id,),
    ).fetchone()["c"]
    intents = conn.execute(
        "SELECT COUNT(*) c FROM lock_intents WHERE bridge_id=?", (bridge_id,)
    ).fetchone()["c"]
    official = conn.execute(
        "SELECT COUNT(*) c FROM mint_vouchers m JOIN lock_intents i ON i.id=m.intent_id "
        "WHERE i.bridge_id=? AND m.voucher_kind='official' AND m.status='active'",
        (bridge_id,),
    ).fetchone()["c"]
    posted = conn.execute(
        "SELECT COUNT(*) c FROM redeem_books r JOIN lock_intents i ON i.id=r.intent_id "
        "WHERE i.bridge_id=? AND r.status='posted'",
        (bridge_id,),
    ).fetchone()["c"]
    shadow_books = conn.execute(
        "SELECT COUNT(*) c FROM redeem_books r JOIN lock_intents i ON i.id=r.intent_id "
        "WHERE i.bridge_id=? AND r.status='draft'",
        (bridge_id,),
    ).fetchone()["c"]
    return {
        "closed_bridge_intents": int(closed_bridge_intents),
        "mint_gap": abs(int(intents) - int(official)),
        "redeem_gap": abs(int(official) - int(posted)),
        "shadow_books_excluded": int(shadow_books),
    }


@router.get("/runs")
def list_runs(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(conn.execute("SELECT * FROM reconcile_runs ORDER BY id DESC").fetchall())


@router.post("/runs")
def start_run(body: ReconcileBody, user=Depends(require_roles("admin"))):
    with connect() as conn:
        bridge = conn.execute("SELECT id, status FROM bridges WHERE id=?", (body.bridge_id,)).fetchone()
        if not bridge:
            raise HTTPException(404, "桥不存在")
        detail = _bridge_drift(conn, body.bridge_id)
        # 漂移合计：停用桥挂账意图与正式铸赎账实差；影子赎账不入正式口径。
        mismatch = (
            detail["closed_bridge_intents"] + detail["mint_gap"] + detail["redeem_gap"]
        )
        cur = conn.execute(
            "INSERT INTO reconcile_runs(run_code,bridge_id,status,mismatch_count,started_at,finished_at,note)"
            " VALUES(?,?,?,?,?,?,?)",
            (
                body.run_code,
                body.bridge_id,
                "done",
                mismatch,
                time.time(),
                time.time(),
                body.note,
            ),
        )
        conn.commit()
        row = row_to_dict(conn.execute("SELECT * FROM reconcile_runs WHERE id=?", (cur.lastrowid,)).fetchone())
        row["drift_detail"] = detail
        return row
