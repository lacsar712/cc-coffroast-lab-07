# -*- coding: utf-8 -*-
"""CR-肯尼亚-14 争用：同一烘焙批两端同时登含水，不得叠出双份复测行。

- 同一 batch_no 串行重复登记必须拒（同窗复测不得双落）；
- 两个线程并发登记同一批，恰好一条成功、另一条拒，最终只落一行；
- 拒因以 ValueError 形式回到调用方，而不是裸 IntegrityError 穿透。
"""
from __future__ import annotations

import threading

import pytest

from services import cups_svc, moistures_svc

BATCH = "CR-肯尼亚-14"


def _passed_cup():
    cups_svc.create_item(
        {"cup_no": "CUP-OK", "batch_no": BATCH, "agtron": 58.0, "status": "已完成"},
        "dispatcher",
    )


def _payload(moist_no: str) -> dict:
    return {"moist_no": moist_no, "batch_no": BATCH, "pct": 10.2, "status": "正式"}


def test_serial_duplicate_batch_rejected(isolated_db):
    _passed_cup()
    moistures_svc.create_item(_payload("MOIS-C1"), "dispatcher")
    before = len(moistures_svc.list_items())
    with pytest.raises(ValueError):
        moistures_svc.create_item(_payload("MOIS-C2"), "dispatcher")
    rows = [r for r in moistures_svc.list_items() if r["batch_no"] == BATCH]
    assert len(rows) == 1
    assert len(moistures_svc.list_items()) == before


def test_concurrent_double_request_single_row(isolated_db):
    _passed_cup()
    before = len(moistures_svc.list_items())

    results: list[dict] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def worker(moist_no: str) -> None:
        barrier.wait()
        try:
            item = moistures_svc.create_item(_payload(moist_no), "dispatcher")
            with lock:
                results.append({"ok": True, "moist_no": item["moist_no"]})
        except ValueError as e:
            with lock:
                results.append({"ok": False, "error": str(e)})

    t1 = threading.Thread(target=worker, args=("MOIS-T1",))
    t2 = threading.Thread(target=worker, args=("MOIS-T2",))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    assert len(results) == 2
    successes = [r for r in results if r["ok"]]
    failures = [r for r in results if not r["ok"]]
    assert len(successes) == 1
    assert len(failures) == 1

    rows = [r for r in moistures_svc.list_items() if r["batch_no"] == BATCH]
    assert len(rows) == 1
    assert len(moistures_svc.list_items()) == before + 1
    assert rows[0]["moist_no"] == successes[0]["moist_no"]
