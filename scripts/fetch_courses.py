#!/usr/bin/env python3
"""
获取课程列表并保存到 execution.json 的独立脚本。

本脚本是一个独立的入口点，用于遍历 Polymas 和 Hike
的 API，获取当前用户的所有课程信息，汇总后写入 execution.json 文件。

执行流程：
1. 加载配置文件，初始化日志系统。
2. 从 cookies.json 恢复会话（需要先通过主程序完成登录）。
3. 依次调用两个 API 客户端获取课程：
   a. Polymas API（PolymasAPIClient）：获取新版聚合平台的课程，
      同时记录课程 ID 到 polymas_ids 集合，避免后续重复获取。
   b. Hike API（HikeAPIClient）：获取旧版 Hike 课程（跳过已在 Polymas 中的）。
4. 将汇总的课程列表写入 execution.json。

本脚本也可通过 ``python -m fuckzhs.scripts.fetch_courses`` 调用。
"""
from __future__ import annotations

import json
import logging
import os
import sys

from fuckzhs.api.hike import HikeAPIClient
from fuckzhs.api.polymas import PolymasAPIClient
from fuckzhs.core.config import load_config
from fuckzhs.core.logger import MonoLogger
from fuckzhs.core.session import ManagedSession, cookie_jar_to_list
from fuckzhs.utils.helpers import get_real_path


def main() -> None:
    """主函数：获取所有课程并写入 execution.json。"""
    config = load_config()
    MonoLogger(name="root", path="./logs", to_console=True, level="INFO")

    session = ManagedSession(proxies=config.proxies or {})
    cookies_path = get_real_path("cookies.json")
    if os.path.exists(cookies_path):
        with open(cookies_path, "r") as f:
            raw = f.read() or "{}"
        session.cookies = json.loads(raw)
    else:
        print("No cookies found. Please run the main program to login first.")
        sys.exit(1)

    courses = []

    # ── 1. 获取 Polymas（新版聚合平台）课程 ──
    polymas_ids: set[str] = set()
    try:
        poly_api = PolymasAPIClient(session)
        poly_api.ensure_token()
        for c in poly_api.get_courses():
            cid = str(c.get("courseId", ""))
            polymas_ids.add(cid)
            ctype = c.get("courseType", "")
            classes = c.get("studentClasses") or []
            class_id = classes[0].get("classId") if classes else None
            if ctype == "hikeAiCourse" and class_id:
                courses.append({
                    "name": c.get("courseName", "unknown"),
                    "id": cid,
                    "classId": class_id,
                    "type": "polymas_ai",
                })
            elif ctype == "spocCourse":
                courses.append({
                    "name": c.get("courseName", "unknown"),
                    "id": cid,
                    "type": "hike",
                })
    except Exception as exc:
        print(f"Polymas fetch failed: {exc}")

    # ── 2. 获取 Hike（旧版）课程 ──
    try:
        hike = HikeAPIClient(session, uuid=session.uuid)
        for c in hike.get_course_list():
            cid = str(c.get("courseId", ""))
            if cid not in polymas_ids:
                courses.append({
                    "name": c.get("courseName", "unknown"),
                    "id": cid,
                    "type": "hike",
                })
    except Exception as exc:
        print(f"Hike fetch failed: {exc}")

    exec_path = get_real_path("execution.json")
    with open(exec_path, "w", encoding="utf-8") as f:
        json.dump(courses, f, indent=4, ensure_ascii=False)

    print(f"Fetched {len(courses)} courses → {exec_path}")


if __name__ == "__main__":
    main()
