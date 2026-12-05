# -*- coding: utf-8 -*-
"""pytest 公共夹具：把 backend 放上 sys.path，并准备隔离的临时库。

每个用例都拿到一个干净的 COFFROAST_DATA 临时目录，互不串库。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("COFFROAST_DATA", str(tmp_path))
    monkeypatch.setenv(
        "LAB_FRONTEND",
        str(Path(__file__).resolve().parents[1] / "frontend"),
    )
    from seed import seed_data

    seed_data()
    return tmp_path
