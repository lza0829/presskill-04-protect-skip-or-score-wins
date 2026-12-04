from __future__ import annotations
import sqlite3
from app.services.common import now, row_dict


def active_node_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM nodes WHERE active='是' ORDER BY id LIMIT 1").fetchone()
    if not row:
        raise RuntimeError("无活动节点")
    return int(row["id"])


def get_pressure(conn: sqlite3.Connection, node_id: int) -> dict:
    row = conn.execute("SELECT * FROM pressure WHERE node_id=?", (node_id,)).fetchone()
    return row_dict(row)


def get_rules(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT * FROM rules WHERE id=1").fetchone()
    return row_dict(row)


def get_watermarks(conn: sqlite3.Connection, node_id: int) -> dict:
    row = conn.execute("SELECT * FROM watermarks WHERE node_id=?", (node_id,)).fetchone()
    return row_dict(row)


def get_throttle(conn: sqlite3.Connection, node_id: int) -> dict:
    row = conn.execute("SELECT * FROM throttle WHERE node_id=?", (node_id,)).fetchone()
    return row_dict(row)


def add_event(conn: sqlite3.Connection, node_id: int, kind: str, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO events(node_id, kind, detail, at) VALUES (?,?,?,?)",
        (node_id, kind, detail, now()),
    )


PROTECT_MODE_PROTECT = "护名赢"
PROTECT_MODE_SCORE = "分赢"
PROTECT_MODES = (PROTECT_MODE_PROTECT, PROTECT_MODE_SCORE)


def get_protect_mode(conn: sqlite3.Connection) -> str:
    """护名裁决：护名赢或分赢，一次只听一种。"""
    rules = get_rules(conn)
    mode = (rules or {}).get("protect_mode") or PROTECT_MODE_PROTECT
    return mode if mode in PROTECT_MODES else PROTECT_MODE_PROTECT


def protected_ids(conn: sqlite3.Connection, node_id: int) -> set[int]:
    """有效护名进程集合（护名表有效行 ∪ 进程受护标志）。"""
    rows = conn.execute(
        "SELECT proc_id FROM protect WHERE node_id=? AND active='是'",
        (node_id,),
    ).fetchall()
    ids = {int(r["proc_id"]) for r in rows}
    for r in conn.execute(
        "SELECT id FROM procs WHERE node_id=? AND protected='是' AND alive='是'",
        (node_id,),
    ):
        ids.add(int(r["id"]))
    return ids


def protect_verdict(conn: sqlite3.Connection, node_id: int, proc_id: int, mode: str | None = None) -> dict:
    """护名对某一进程的裁决。护名赢下有效护名必挡；分赢下护名只作旁注不挡。"""
    mode = mode or get_protect_mode(conn)
    is_protected = int(proc_id) in protected_ids(conn, node_id)
    if mode == PROTECT_MODE_PROTECT:
        return {
            "受护": "是" if is_protected else "否",
            "可杀": "否" if is_protected else "是",
            "护名挡": "是" if is_protected else "否",
            "挡因": "失败:受护" if is_protected else "",
        }
    # 分赢：护名只旁注，可杀恒为是，处决不因护名失败。
    return {
        "受护": "是" if is_protected else "否",
        "可杀": "是",
        "护名挡": "否",
        "挡因": "",
    }


def list_candidates(conn: sqlite3.Connection, node_id: int) -> list[dict]:
    rules = get_rules(conn)
    sort_key = (rules or {}).get("sort_key") or "oom_score"
    mode = get_protect_mode(conn)
    rows = conn.execute(
        "SELECT * FROM procs WHERE node_id=? AND alive='是' ORDER BY id",
        (node_id,),
    ).fetchall()
    items = []
    for r in rows:
        d = row_dict(r)
        v = protect_verdict(conn, node_id, int(d["id"]), mode)
        d.update(v)
        items.append(d)
    if sort_key == "rss_mb":
        items.sort(key=lambda x: (-int(x["rss_mb"]), int(x["id"])))
    elif sort_key == "started_at":
        items.sort(key=lambda x: (x["started_at"], -int(x["oom_score"])))
    else:
        items.sort(key=lambda x: (-int(x["oom_score"]), -int(x["rss_mb"]), int(x["id"])))
    if mode == PROTECT_MODE_PROTECT:
        # 听护名赢：受护进程沉底，不得排在可杀区。
        items.sort(key=lambda x: (0 if x["可杀"] == "是" else 1,))
    return items


def refresh_verify(conn: sqlite3.Connection, node_id: int) -> None:
    p = get_pressure(conn, node_id)
    alive = conn.execute(
        "SELECT COUNT(*) AS c, COALESCE(SUM(rss_mb),0) AS s FROM procs WHERE node_id=? AND alive='是'",
        (node_id,),
    ).fetchone()
    dead = conn.execute(
        "SELECT COUNT(*) AS c FROM procs WHERE node_id=? AND alive='否'",
        (node_id,),
    ).fetchone()
    th = get_throttle(conn, node_id)
    projections = [
        ("压力册", f"占用{p.get('used_mb',0)}/{p.get('total_mb',0)} 分{p.get('score',0)}"),
        ("进程台账", f"存活{alive['c']} RSS合计{alive['s']} 已死{dead['c']}"),
        ("限流态", f"{th.get('mode','无')}|帽{th.get('cap_mb',0)}"),
    ]
    conn.execute("DELETE FROM verify_proj WHERE node_id=?", (node_id,))
    ts = now()
    for kind, proj in projections:
        conn.execute(
            "INSERT INTO verify_proj(node_id, kind, projection, at) VALUES (?,?,?,?)",
            (node_id, kind, proj, ts),
        )


def recompute_score(conn: sqlite3.Connection, node_id: int) -> float:
    p = get_pressure(conn, node_id)
    if not p or not p.get("total_mb"):
        return 0.0
    used = int(p["used_mb"])
    total = int(p["total_mb"])
    score = round(used / total * 100.0, 1)
    conn.execute(
        "UPDATE pressure SET score=?, at=? WHERE node_id=?",
        (score, now(), node_id),
    )
    return score


def bump_pressure(conn: sqlite3.Connection, node_id: int, delta_mb: int) -> dict:
    p = get_pressure(conn, node_id)
    used = max(0, min(int(p["total_mb"]), int(p["used_mb"]) + delta_mb))
    conn.execute(
        "UPDATE pressure SET used_mb=?, at=? WHERE node_id=?",
        (used, now(), node_id),
    )
    score = recompute_score(conn, node_id)
    out = get_pressure(conn, node_id)
    out["score"] = score
    return out
