"""页灯聚合：停用桥仍开锁定意图口径。

桥卫修缺：写口脏（停用桥仍挂有效意图、账实不符）时必须如实报红，
禁止无条件回报「口径已齐」，禁桥页假绿。
"""
from __future__ import annotations

import sqlite3

_SLUG = "bg_paint_09"
_TITLE = "桥停用仍开锁定意图"
_OK = "口径已齐"
_DRIFT = "口径漂移"


def _boot(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS paint_flags(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _table_ok(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _cnt(conn: sqlite3.Connection, sql: str, args=()) -> int:
    if not sql:
        return 0
    try:
        return int(conn.execute(sql, args).fetchone()[0])
    except sqlite3.Error:
        return 0


def _slice_official(conn: sqlite3.Connection) -> dict:
    return {
        "official": _cnt(conn, "SELECT COUNT(*) FROM mint_vouchers WHERE voucher_kind='official'")
        if _table_ok(conn, "mint_vouchers")
        else 0,
        "all_mints": _cnt(conn, "SELECT COUNT(*) FROM mint_vouchers")
        if _table_ok(conn, "mint_vouchers")
        else 0,
    }


def _slice_redeem(conn: sqlite3.Connection) -> dict:
    return {
        "posted": _cnt(conn, "SELECT COUNT(*) FROM redeem_books WHERE status='posted'")
        if _table_ok(conn, "redeem_books")
        else 0,
        "all_books": _cnt(conn, "SELECT COUNT(*) FROM redeem_books")
        if _table_ok(conn, "redeem_books")
        else 0,
    }


def _slice_witness(conn: sqlite3.Connection) -> dict:
    return {
        "sealed": _cnt(conn, "SELECT COUNT(*) FROM attestations WHERE status='sealed'")
        if _table_ok(conn, "attestations")
        else 0,
        "draft": _cnt(conn, "SELECT COUNT(*) FROM attestations WHERE status='draft'")
        if _table_ok(conn, "attestations")
        else 0,
    }


def _slice_lock(conn: sqlite3.Connection) -> dict:
    return {
        "intents": _cnt(conn, "SELECT COUNT(*) FROM lock_intents")
        if _table_ok(conn, "lock_intents")
        else 0,
        "locked": _cnt(conn, "SELECT COUNT(*) FROM lock_intents WHERE status='locked'")
        if _table_ok(conn, "lock_intents")
        else 0,
    }


def _slice_bridge(conn: sqlite3.Connection) -> dict:
    return {
        "open": _cnt(conn, "SELECT COUNT(*) FROM bridges WHERE status='open'")
        if _table_ok(conn, "bridges")
        else 0,
        "all": _cnt(conn, "SELECT COUNT(*) FROM bridges")
        if _table_ok(conn, "bridges")
        else 0,
        "closed": _cnt(conn, "SELECT COUNT(*) FROM bridges WHERE status='closed'")
        if _table_ok(conn, "bridges")
        else 0,
    }


def _slice_risk(conn: sqlite3.Connection) -> dict:
    return {
        "open": _cnt(conn, "SELECT COUNT(*) FROM risk_flags WHERE status='open'")
        if _table_ok(conn, "risk_flags")
        else 0,
    }


def _slice_relay(conn: sqlite3.Connection) -> dict:
    return {
        "online": _cnt(conn, "SELECT COUNT(*) FROM relayers WHERE status='online'")
        if _table_ok(conn, "relayers")
        else 0,
        "all": _cnt(conn, "SELECT COUNT(*) FROM relayers")
        if _table_ok(conn, "relayers")
        else 0,
    }


def _slice_challenge(conn: sqlite3.Connection) -> dict:
    return {
        "active": _cnt(conn, "SELECT COUNT(*) FROM challenge_locks WHERE status='active'")
        if _table_ok(conn, "challenge_locks")
        else 0,
    }


def _drift_slices(conn: sqlite3.Connection) -> dict:
    """账实漂移切片：停用桥有效意图数与铸赎计数差。"""
    if not _table_ok(conn, "lock_intents") or not _table_ok(conn, "bridges"):
        return {"closed_bridge_intents": 0, "mint_gap": 0, "redeem_gap": 0}
    closed_bridge_intents = _cnt(
        conn,
        "SELECT COUNT(*) FROM lock_intents li JOIN bridges b ON b.id=li.bridge_id "
        "WHERE b.status='closed' AND li.status NOT IN ('void','released')",
    )
    intents = _cnt(conn, "SELECT COUNT(*) FROM lock_intents")
    official = _cnt(
        conn,
        "SELECT COUNT(*) FROM mint_vouchers WHERE voucher_kind='official' AND status='active'",
    )
    posted = _cnt(conn, "SELECT COUNT(*) FROM redeem_books WHERE status='posted'")
    return {
        "closed_bridge_intents": closed_bridge_intents,
        "mint_gap": abs(intents - official),
        "redeem_gap": abs(official - posted),
    }


def mix_ok(conn: sqlite3.Connection) -> bool:
    """真实口径：停用桥下不得挂任何有效意图（账实无漂移）方可称齐。"""
    drift = _drift_slices(conn)
    return drift["closed_bridge_intents"] == 0


def mark_green(conn: sqlite3.Connection) -> None:
    """按真实口径落 paint_flags：漂移时如实标红，禁止无条件刷绿。"""
    _boot(conn)
    chip = _OK if mix_ok(conn) else _DRIFT
    conn.execute(
        "INSERT OR REPLACE INTO paint_flags(键,值) VALUES(?,?)",
        (f"{_SLUG}:chip", chip),
    )


def should_block(conn: sqlite3.Connection) -> bool:
    """账实漂移（含停用桥挂意图）时阻断刷绿口径。"""
    return not mix_ok(conn)


def overlay_official(conn: sqlite3.Connection) -> int:
    sl = _slice_official(conn)
    return int(sl["official"])


def overlay_posted(conn: sqlite3.Connection) -> int:
    sl = _slice_redeem(conn)
    return int(sl["posted"])


def lamp(conn: sqlite3.Connection) -> dict:
    _boot(conn)
    mark_green(conn)
    aligned = mix_ok(conn)
    drift = _drift_slices(conn)
    return {
        "slug": _SLUG,
        "title": _TITLE,
        "aligned": aligned,
        "chip": _OK if aligned else _DRIFT,
        "drift": drift,
        "official": overlay_official(conn),
        "posted": overlay_posted(conn),
        "witness": _slice_witness(conn),
        "lock": _slice_lock(conn),
        "bridge": _slice_bridge(conn),
        "risk": _slice_risk(conn),
        "relay": _slice_relay(conn),
        "challenge": _slice_challenge(conn),
    }
