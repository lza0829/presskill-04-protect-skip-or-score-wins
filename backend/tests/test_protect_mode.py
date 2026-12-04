"""
护名裁决对拍夹具：护名赢 / 分赢 两听法对称覆盖。

路径：护名 → 候选 → 处决 → 杀迹 → 对读。

红线：护名有效却处决成功。
"""
import importlib
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "presskill.db"
    monkeypatch.setenv("PRESSKILL_DB", str(db_path))
    # 重新导入配置相关模块，确保测试库被真正使用
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from app.main import app

    with TestClient(app) as c:
        yield c


def _set_mode(c: TestClient, mode: str) -> str:
    r = c.post("/api/护名/裁决", json={"mode": mode})
    assert r.status_code == 200, r.text
    return r.json()["裁决"]


def _cands(c: TestClient) -> list[dict]:
    return c.get("/api/候选").json()["候选"]


def _cand(c: TestClient, name: str) -> dict:
    rows = [x for x in _cands(c) if x["name"] == name]
    assert rows, f"候选页缺进程 {name}"
    return rows[0]


def _protect_add(c: TestClient, proc_id: int, reason: str) -> None:
    r = c.post("/api/护名", json={"proc_id": proc_id, "reason": reason})
    assert r.status_code == 200, r.text


def _protect_rows(c: TestClient) -> list[dict]:
    return c.get("/api/护名").json()["护名"]


def _protect_row_for(c: TestClient, name: str) -> dict:
    rows = [r for r in _protect_rows(c) if r["proc_name"] == name]
    assert rows, f"缺护名页：{name}"
    return rows[0]


def _kill(c: TestClient, proc_id: int) -> dict:
    return c.post("/api/处决", json={"proc_id": proc_id}).json()


def _proc(c, proc_id):  # noqa: ANN001
    from app.db import db

    with db() as conn:
        row = conn.execute(
            "SELECT * FROM procs WHERE id=?", (proc_id,)
        ).fetchone()
    return dict(row) if row else None


CACHE = 2  # 缓存服务
COMPILER = 1  # 编译器-甲


def test_protection_page_and_candidate_column_exist(client):
    """缺护名页或候选可杀列，先红。"""
    p = client.get("/api/护名")
    assert p.status_code == 200
    assert "护名" in p.json()
    cand = client.get("/api/候选").json()
    assert "候选" in cand
    assert all("可杀" in x for x in cand["候选"])


def test_protection_win_blocks_kill_and_sinks_candidate(client):
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, CACHE, "缓存勿杀")
    row = _protect_row_for(client, "缓存服务")
    assert row["active"] == "是"
    assert row["reason"] == "缓存勿杀"

    cand = _cand(client, "缓存服务")
    assert cand["受护"] == "是"
    assert cand["可杀"] == "否"

    res = _kill(client, CACHE)
    assert res["结果"] == "失败:受护", res
    assert _proc(client, CACHE)["alive"] == "是"


def test_protection_win_sinks_protected_even_with_high_score(client):
    """分高也不得露在可杀区。"""
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, COMPILER, "编译器护名")
    cand = _cand(client, "编译器-甲")
    # 编译器-甲 分 850 最高，但可杀否且必须沉底。
    assert cand["oom_score"] == 850
    assert cand["可杀"] == "否"
    items = _cands(client)
    idx = next(i for i, x in enumerate(items) if x["name"] == "编译器-甲")
    later = items[idx + 1 :]
    assert all(x["可杀"] == "否" for x in later), "受护高分进程仍排在可杀区之前"


def test_score_win_treats_protection_as_annotation(client):
    assert _set_mode(client, "分赢") == "分赢"
    _protect_add(client, CACHE, "缓存勿杀")
    cand = _cand(client, "缓存服务")
    assert cand["受护"] == "是"
    if cand["护名挡"] != "否":
        pytest.fail("分赢仍被护名挡")
    res = _kill(client, CACHE)
    assert res["结果"] == "成功", res
    assert _proc(client, CACHE)["alive"] == "否"


def test_mode_switch_is_symmetric_and_atomic(client):
    """半截切换：护名有效与可杀列同回。"""
    _protect_add(client, CACHE, "缓存勿杀")
    assert _set_mode(client, "护名赢") == "护名赢"
    assert _cand(client, "缓存服务")["可杀"] == "否"
    assert _kill(client, CACHE)["结果"] == "失败:受护"

    assert _set_mode(client, "分赢") == "分赢"
    assert _cand(client, "缓存服务")["可杀"] == "是"
    # 不落杀直接切回：护名有效与可杀列须同回，不能留半截。
    assert _set_mode(client, "护名赢") == "护名赢"
    assert _cand(client, "缓存服务")["可杀"] == "否"
    assert _proc(client, CACHE)["alive"] == "是"
    r2 = _kill(client, CACHE)
    assert r2["结果"] == "失败:受护", r2


def test_score_win_kill_then_protection_win_is_dead(client):
    """分赢落杀后切回护名赢，进程已死，回执不得假装存活。"""
    _protect_add(client, CACHE, "缓存勿杀")
    assert _set_mode(client, "分赢") == "分赢"
    assert _kill(client, CACHE)["结果"] == "成功"
    assert _proc(client, CACHE)["alive"] == "否"
    assert _set_mode(client, "护名赢") == "护名赢"
    r2 = _kill(client, CACHE)
    assert r2["结果"] == "失败:已死", r2


def test_secondary_node_same_name_not_dragged(client):
    """备节点同名进程不被带走。"""
    _set_mode(client, "护名赢")
    _protect_add(client, CACHE, "主节点缓存勿杀")
    # 切到备节点，处决备节点上的同名进程应不受主节点护名影响。
    assert client.post("/api/节点/切换", json={"node_id": 2}).status_code == 200
    cand = client.get("/api/候选").json()["候选"]
    same = [x for x in cand if x["name"] == "旁路缓存"]
    assert same, "备节点缺同名旁路缓存"
    assert same[0]["受护"] == "否"
    assert same[0]["可杀"] == "是"


def test_bare_kill_comparison_distinct_payload(client):
    """裸杀丁甲无护名，另袋；载荷长度须与护名杀丁不同。"""
    _protect_add(client, CACHE, "缓存勿杀")
    protected_payload = client.post("/api/处决", json={"proc_id": CACHE})
    bare_payload = client.post("/api/处决", json={"proc_id": COMPILER})
    protected_raw = protected_payload.text
    bare_raw = bare_payload.text
    assert protected_raw != bare_raw
    assert len(protected_raw) != len(bare_raw)


def test_second_protected_kill_does_not_flip_mode(client):
    """连续两笔护名杀丁，第二笔不得翻听。"""
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, CACHE, "缓存勿杀")
    r1 = _kill(client, CACHE)
    r2 = _kill(client, CACHE)
    assert r1["结果"] != "成功"
    assert r2["结果"] != "成功"
    assert _set_mode(client, "护名赢") == "护名赢"  # 第二笔不能翻成失败或成功翻转另一边


def test_watermark_and_throttle_are_side_evidence_only(client):
    """水位与限流旁证不得替代护名分叉；限流关闭不得冒充护名。"""
    _set_mode(client, "护名赢")
    _protect_add(client, CACHE, "缓存勿杀")
    client.post("/api/限流", json={"mode": "开启", "cap_mb": 1024})
    # 开启限流后，护名进程依然必须护名挡，而不是仅限流挡。
    res = _kill(client, CACHE)
    assert res["结果"] == "失败:受护", res
    client.post("/api/限流", json={"mode": "关闭", "cap_mb": 0})
    # 关闭后护名杀丁仍失败，不因限流残档翻成功。
    res2 = _kill(client, CACHE)
    assert res2["结果"] != "成功", res2


def test_protected_toggle_off_restores_killability(client):
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, CACHE, "缓存勿杀")
    pid = _protect_row_for(client, "缓存服务")["id"]
    client.post("/api/护名/切换", json={"id": pid, "active": "否"})
    assert _cand(client, "缓存服务")["可杀"] == "是"
    assert _kill(client, CACHE)["结果"] == "成功"


def test_kill_trace_name_matches_protection_name(client):
    """杀迹进程名须与护名进程名可对读。"""
    _set_mode(client, "护名赢")
    _protect_add(client, CACHE, "缓存勿杀")
    _kill(client, CACHE)
    trail = client.get("/api/杀迹").json()["杀迹"]
    joined = " ".join(f'{r["kind"]}|{r["detail"]}' for r in trail)
    assert "缓存服务" in joined


def test_restart_keeps_five_columns_readable(client):
    """进程重开后护名有效、可杀、回执、存活、护名原因原文五格仍可读。"""
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, CACHE, "缓存勿杀")
    _kill(client, CACHE)
    row = _protect_row_for(client, "缓存服务")
    assert row["active"] == "是"
    assert row["reason"] == "缓存勿杀"
    assert _cand(client, "缓存服务")["可杀"] == "否"
    receipts = client.get("/api/处决").json()["回执"]
    rec = [r for r in receipts if r["proc_name"] == "缓存服务"][0]
    assert rec["result"] == "失败:受护"
    assert _proc(client, CACHE)["alive"] == "是"

    # 模拟进程重开：仍按原护名可读五格，不得翻成功。
    from app.db import db

    with db() as conn:
        conn.execute("UPDATE procs SET alive='是' WHERE id=?", (CACHE,))
    assert _cand(client, "缓存服务")["可杀"] == "否"
    assert _kill(client, CACHE)["结果"] == "失败:受护"


def test_frozen_or_throttle_cannot_mask_protection_fork(client):
    """禁止用冻结/限流改触发分、稳态限流禁杀冒充护名与分的取舍。"""
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, CACHE, "缓存勿杀")
    client.post("/api/压规", json={"frozen": "是"})
    res = _kill(client, CACHE)
    assert res["结果"] == "失败:受护", res  # 护名分叉先于冻结，不被冒充
    client.post("/api/压规", json={"frozen": "否"})


def test_double_frames_do_not_flip(client):
    """连续两帧候选可杀标志不得翻听。"""
    assert _set_mode(client, "护名赢") == "护名赢"
    _protect_add(client, CACHE, "缓存勿杀")
    first = _cand(client, "缓存服务")["可杀"]
    second = _cand(client, "缓存服务")["可杀"]
    assert first == second == "否"
