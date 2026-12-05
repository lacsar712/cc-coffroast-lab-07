# -*- coding: utf-8 -*-
"""CR-肯尼亚-14 乙支：齐套灯/联读不许把杯测未过涂成可登水绿。

- roast_gate.snapshot 的含水灯必须读杯测过关态：未过即红（ok=False）并带拒因；
- roast_gate 给出可复用的含水放行判定，moistures_svc 与灯同一口径，杜绝分裂；
- cups_svc 能区分已过集合 / 未过指纹；
- 杯测未过批次在含水正式列表里读不到（列表联剔），杯测详情保持未过。
"""
from __future__ import annotations

from services import cups_svc, moistures_svc, roast_gate

BATCH = "CR-肯尼亚-14"


def _make_cup(status: str) -> dict:
    return cups_svc.create_item(
        {
            "cup_no": f"CUP-{status}",
            "batch_no": BATCH,
            "agtron": 55.0,
            "status": status,
        },
        "dispatcher",
    )


def _moisture_check():
    return roast_gate.moisture_gate(BATCH)


def test_gate_snapshot_runs(isolated_db):
    # 先保证联读门闩本身可用（基线 rules.py NameError 在此暴露为红）
    snap = roast_gate.snapshot(BATCH)
    assert "readiness" in snap
    assert any(c["title"] == "moistures" for c in snap["readiness"]["checks"])


def test_moisture_light_red_when_cup_failed(isolated_db):
    _make_cup("失败")
    snap = roast_gate.snapshot(BATCH)
    moist = next(c for c in snap["readiness"]["checks"] if c["title"] == "moistures")
    assert moist["ok"] is False
    assert "杯测" in moist["detail"]

    decision = _moisture_check()
    assert decision["allowed"] is False
    assert decision["cup_status"] == "失败"
    assert "未过" in decision["reason"]


def test_moisture_light_green_when_cup_passed(isolated_db):
    _make_cup("已完成")
    snap = roast_gate.snapshot(BATCH)
    moist = next(c for c in snap["readiness"]["checks"] if c["title"] == "moistures")
    assert moist["ok"] is True

    decision = _moisture_check()
    assert decision["allowed"] is True
    assert decision["cup_status"] == "已完成"


def test_passed_set_excludes_failed_fingerprint(isolated_db):
    _make_cup("失败")
    # 另起一批已过，确认集合按批分叉、互不串
    cups_svc.create_item(
        {"cup_no": "CUP-OK", "batch_no": "CR-肯尼亚-15", "agtron": 60.0, "status": "已完成"},
        "dispatcher",
    )
    assert BATCH not in cups_svc.passed_batches()
    assert "CR-肯尼亚-15" in cups_svc.passed_batches()
    assert cups_svc.latest_status(BATCH) == "失败"


def test_failed_batch_absent_from_formal_moisture_list(isolated_db):
    _make_cup("失败")
    # 写口已拒（见甲支），列表联剔：未过批次不应在含水正式列出现
    formal = [r for r in moistures_svc.list_items() if r["status"] == "正式"]
    assert all(r["batch_no"] != BATCH for r in formal)
    # 杯测详情仍是未过，没有被"灯"误翻成可登水
    assert cups_svc.latest_status(BATCH) == "失败"
