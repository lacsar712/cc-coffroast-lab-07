# -*- coding: utf-8 -*-
"""并发双请求脚本 · CR-肯尼亚-14 含水复测双路抢登。

用途：同一烘焙批两端"同时"登含水，验证只落一条正式复测行（同窗复测不得双落）。
两种运行方式：

1) 离线自检（默认，无需起服务）：在临时库内跑完整杯测过关 -> 双线程并发写。
     python scripts/concurrent_moisture_race.py
     python scripts/concurrent_moisture_race.py --batch CR-肯尼亚-14

2) 打真实 HTTP 服务（已启动 13900/13906 时）：双线程并发 POST /api/moistures。
     python scripts/concurrent_moisture_race.py --url http://127.0.0.1:13900 \
         --user dispatcher --pass coffroast --batch CR-肯尼亚-14

退出码 0 表示收口达标（恰好一条成功、一条被拒、正式列只增一条）。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request

BACKEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")


def _post_json(url: str, body: dict, token: str | None) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    if token:
        req.add_header("X-Coffroast-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def run_http(base_url: str, user: str, password: str, batch: str) -> int:
    base_url = base_url.rstrip("/")
    _, login = _post_json(base_url + "/api/login", {"username": user, "password": password}, None)
    token = login.get("token")
    if not token:
        print("[双请求] 登录失败：", login)
        return 2

    def one(moist_no: str) -> tuple[str, int, dict]:
        code, body = _post_json(
            base_url + "/api/moistures",
            {"moist_no": moist_no, "batch_no": batch, "pct": 10.3, "status": "正式"},
            token,
        )
        return moist_no, code, body

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(one, ("MOIS-RACE-1", "MOIS-RACE-2"))
    return _judge([a, b], batch, lambda: _list_count_http(base_url, token, batch))


def _list_count_http(base_url: str, token: str, batch: str) -> int:
    req = urllib.request.Request(base_url + "/api/moistures")
    req.add_header("X-Coffroast-Token", token)
    with urllib.request.urlopen(req, timeout=15) as resp:
        items = json.loads(resp.read().decode("utf-8")).get("items", [])
    return sum(1 for r in items if r.get("batch_no") == batch)


def run_inprocess(batch: str) -> int:
    tmp = tempfile.mkdtemp(prefix="coffroast_race_")
    os.environ["COFFROAST_DATA"] = tmp
    os.environ.setdefault("LAB_FRONTEND", os.path.join(os.path.dirname(BACKEND), "frontend"))
    sys.path.insert(0, BACKEND)
    from seed import seed_data  # noqa: E402
    from services import cups_svc, moistures_svc  # noqa: E402

    seed_data()
    # 先钉过关轨：杯测已过才谈得上抢登（未过会在闸上直接被红，见甲支）
    cups_svc.create_item(
        {"cup_no": "CUP-RACE", "batch_no": batch, "agtron": 57.0, "status": "已完成"},
        "dispatcher",
    )
    before = len(moistures_svc.list_items())

    def one(moist_no: str) -> tuple[str, int, dict]:
        try:
            item = moistures_svc.create_item(
                {"moist_no": moist_no, "batch_no": batch, "pct": 10.3, "status": "正式"},
                "dispatcher",
            )
            return moist_no, 200, {"item": item}
        except ValueError as e:
            return moist_no, 400, {"error": str(e)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(one, ("MOIS-RACE-1", "MOIS-RACE-2"))
    return _judge(
        [a, b],
        batch,
        lambda: sum(1 for r in moistures_svc.list_items() if r["batch_no"] == batch),
        before=before,
    )


def _judge(results: list[tuple[str, int, dict]], batch: str, count_call, before=None) -> int:
    print(f"[双请求] 烘焙批 {batch} 双路抢登结果：")
    for moist_no, code, body in results:
        note = body.get("item", {}).get("status") if code == 200 else body.get("error")
        print(f"  - {moist_no}: HTTP {code} {note}")
    ok_count = sum(1 for _, code, _ in results if code == 200)
    reject = [(n, b) for n, code, b in results if code != 200]
    rows = count_call()
    print(f"[双请求] 成功 {ok_count} 条，被拒 {len(reject)} 条；该批正式含水行 = {rows}")
    good = ok_count == 1 and len(reject) == 1 and rows == 1
    if before is not None:
        total_after = rows  # in-process 已按批过滤
        print(f"[双请求] 收口：该批零双落（期望 1，实得 {total_after}）")
    if good:
        print("[双请求] 收口达标：同窗复测未双落，唯一约束兜底成功。")
        return 0
    print("[双请求] 收口失败：出现双落或异常拒绝，请检查 moistures_svc / 唯一索引。")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description="含水复测并发双请求脚本")
    ap.add_argument("--url", default="", help="真实服务地址，如 http://127.0.0.1:13900；留空走离线自检")
    ap.add_argument("--user", default="dispatcher")
    ap.add_argument("--pass", dest="password", default="coffroast")
    ap.add_argument("--batch", default="CR-肯尼亚-14")
    args = ap.parse_args()
    if args.url:
        return run_http(args.url, args.user, args.password, args.batch)
    return run_inprocess(args.batch)


if __name__ == "__main__":
    raise SystemExit(main())
