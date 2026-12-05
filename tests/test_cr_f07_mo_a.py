# -*- coding: utf-8 -*-
"""CR-肯尼亚-14 甲支：杯测未过 → 禁止登含水（夹具未过偷登含水必须先红）。

本闸只收"杯测未过禁含水复测"：
- 杯测为失败/未过档（或根本没有已过记录）时，含水复测写口必须拒；
- 拒因停在含水条（moistures_svc 自己抛错），杯测册保持未过、不被改写；
- 含水正式列零增；
- 仅当杯测已过（已完成）才放行，且只落一条正式行。
"""
from __future__ import annotations

import pytest

from services import cups_svc, moistures_svc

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


def _moisture_payload(moist_no: str = "MOIS-A1") -> dict:
    return {
        "moist_no": moist_no,
        "batch_no": BATCH,
        "pct": 10.5,
        "status": "正式",
    }


def test_fail_cup_blocks_moisture_and_keeps_cup_failed(isolated_db):
    _make_cup("失败")
    before = len(moistures_svc.list_items())

    with pytest.raises(ValueError) as ei:
        moistures_svc.create_item(_moisture_payload(), "dispatcher")

    # 拒因停在含水条：含水服务自己报错，且文案点明杯测未过
    msg = str(ei.value)
    assert "杯测" in msg and "未过" in msg

    # 含水正式列零增，且该批一条都不许落
    after = moistures_svc.list_items()
    assert len(after) == before
    assert all(r["batch_no"] != BATCH for r in after)

    # 杯测保持未过，不被旁路改写
    cups = [c for c in cups_svc.list_items() if c["batch_no"] == BATCH]
    assert len(cups) == 1
    assert cups[0]["status"] == "失败"


def test_pending_cup_is_not_a_pass_and_blocks(isolated_db):
    # 待测/未测同样不在"已过集合"里，按未过处理，禁止偷登
    _make_cup("待测")
    before = len(moistures_svc.list_items())
    with pytest.raises(ValueError):
        moistures_svc.create_item(_moisture_payload(), "dispatcher")
    assert len(moistures_svc.list_items()) == before


def test_no_cup_record_blocks(isolated_db):
    # 禁跳过无测：连杯测册都没有该批，更不许登含水
    before = len(moistures_svc.list_items())
    with pytest.raises(ValueError):
        moistures_svc.create_item(_moisture_payload(), "dispatcher")
    assert len(moistures_svc.list_items()) == before


def test_passed_cup_allows_one_formal_moisture(isolated_db):
    _make_cup("已完成")
    before = len(moistures_svc.list_items())
    item = moistures_svc.create_item(_moisture_payload("MOIS-A2"), "dispatcher")
    after = moistures_svc.list_items()
    assert len(after) == before + 1
    assert item["batch_no"] == BATCH
    assert item["status"] == "正式"
