"""
新版 Polymas AI 课程刷课实现

处理基于 cloudapi.polymas.com 的新版 AI 课程的自动化刷课逻辑。
与旧版 AI 课程不同，新版使用独立的 Polymas API 接口，
课程结构按文件夹 → 文件的树形组织，支持多种视频格式。

本模块的 PolymasAICourseFucker 实现了对课程结构的递归遍历、
视频进度上报以及完成状态的统计。
"""
from __future__ import annotations

import json
import logging
import time
from random import uniform
from typing import Any

from fuckzhs.api.polymas import PolymasAPIClient
from fuckzhs.course.base import CourseFucker
from fuckzhs.models.course import Course, StudyProgress

logger = logging.getLogger(__name__)


class PolymasAICourseFucker(CourseFucker):
    """新版 Polymas AI 课程刷课器。

    基于 cloudapi.polymas.com 接口实现，
    支持文件夹/文件的树状结构遍历、视频进度上报和完成统计。
    """

    def __init__(self, course: Course, api: PolymasAPIClient, **kwargs) -> None:
        super().__init__(course, **kwargs)
        self._api = api

    def execute(self) -> StudyProgress:
        """执行 Polymas AI 课程刷课流程。

        处理流程：
          1. 获取访问令牌（token）、用户 ID 等信息
          2. 获取课程结构树（含文件夹和文件节点）
          3. 递归遍历所有节点，处理视频资源
          4. 统计完成情况并返回进度

        返回:
            StudyProgress: 包含已刷视频数和总耗时的进度汇总
        """
        token, uid, user_nid = self._api.ensure_token()
        print(f"\nFucking Polymas AI: {self.course.name} ({self.course.id})\n")

        # 获取课程结构（节点列表和库 ID）
        nodes, lib_id = self._api.get_course_structure(self.course.id, self.course.class_id)
        if not nodes:
            print(f"[ERROR] Empty course structure")
            return StudyProgress()

        begin = time.time()
        try:
            total, completed = self._traverse(nodes)
        except Exception as exc:
            logger.exception("_traverse 异常: %s", exc)
            total, completed = 0, 0
        elapsed = time.time() - begin

        progress = StudyProgress(
            total_videos=total,
            completed_videos=completed,
            elapsed_seconds=elapsed,
        )
        print(f"\nDone: {completed}/{total} videos in {elapsed//60:.0f}m{elapsed%60:.0f}s\n")
        return progress

    def _traverse(self, nodes: list[dict], depth: int = 0) -> tuple[int, int]:
        """递归遍历课程结构树。

        节点类型：
          - type == 1（文件夹）：递归处理子节点
          - type == 2（文件）：判断是否为视频，处理视频播放

        视频处理逻辑：
          1. 检查是否已完成（isFinished 或 completePercentage >= 90）
          2. 获取视频时长和当前进度
          3. 分步上报进度（每 30 秒上报一次）
          4. 当进度 >= 90% 时标记完成

        参数:
            nodes: 当前层级的节点列表
            depth: 当前递归深度（用于打印缩进）

        返回:
            tuple[int, int]: (总节点数, 已完成节点数)
        """
        prefix = "  " * depth
        total = 0
        completed = 0

        for node in nodes:
            detail = node.get("detail", {})
            title = detail.get("title", "")

            if node.get("type") == 1:
                # 类型 1：文件夹节点
                try:
                    children = node.get("children", [])
                    sub_total, sub_done = self._count(children)
                    if sub_total == 0:
                        continue
                    icon = "OK" if sub_done >= sub_total else f"{sub_done}/{sub_total}"
                    print(f"{prefix}[{icon}] {title}")
                    if children:
                        t, c = self._traverse(children, depth + 1)
                        total += t
                        completed += c
                except Exception as exc:
                    logger.error("遍历文件夹 %s 失败: %s", title, exc)

            elif node.get("type") == 2:
                # 类型 2：文件节点（可能是视频或其他类型）
                total += 1
                try:
                    biz_suffix = detail.get("bizSuffix", "")
                    # 检查是否为视频文件类型（支持常见视频格式）
                    if detail.get("classify") == "file" and biz_suffix in ("mp4", "avi", "mov", "flv"):
                        # 90% 即视为完成：平台允许少量未看完，且部分视频尾部是片尾无关内容
                        done = node.get("isFinished", False) or node.get("completePercentage", 0) >= 90
                        rid = node["nodeId"]
                        ext = json.loads(detail.get("ext", "{}"))
                        duration = ext.get("duration", 0) or 0
                        pct = node.get("completePercentage", 0) or 0

                        status = "(done)" if done else f"({duration//60}:{duration%60:02d})"
                        print(f"{prefix}  {status} {title}")

                        if done or duration == 0:
                            completed += 1
                            continue

                        # 模拟视频播放并上报进度
                        self._api.event_track(rid, self.course.id, self.course.class_id)
                        curr = int(duration * pct / 100)
                        # 超时保护：理论上 duration/30 次就能播完，多加 60 次容错
                        max_iters = (duration // 30) + 60

                        while curr < duration and max_iters > 0:
                            max_iters -= 1
                            nxt = min(curr + 30, duration)
                            time.sleep(uniform(1, 3) / max(self._speed or 1, 0.1))
                            rate = None
                            for attempt in range(3):
                                try:
                                    rate = self._api.report_progress(rid, self.course.id, curr, nxt, nxt - curr)
                                    break
                                except Exception as exc:
                                    if attempt < 2:
                                        time.sleep(2 * (attempt + 1))
                                    else:
                                        logger.error("report_progress 重试 3 次均失败: %s", exc)
                            if rate is not None:
                                bar_len = 20
                                filled = int(bar_len * nxt / duration)
                                bar = "#" * filled + "-" * (bar_len - filled)
                                print(f"    [{bar}] {rate:.0f}%", end="\r")
                                if rate >= 90:
                                    completed += 1
                                    print(f"    [OK] {title}")
                                    break
                            curr = nxt
                        else:
                            # while 循环正常结束（未 break），表示播放到 100%
                            completed += 1
                            print(f"    [OK] {title}")
                    elif node.get("isFinished"):
                        # 非视频文件但已标记完成
                        completed += 1
                except Exception as exc:
                    logger.error("处理文件节点 %s 失败: %s", title, exc)

        return total, completed

    def _count(self, nodes: list[dict]) -> tuple[int, int]:
        """统计指定节点列表中的总文件数和已完成文件数。

        用于在进入文件夹前预先显示完成状态（如 [3/5]）。
        仅统计 type == 2 的文件节点。

        参数:
            nodes: 待统计的节点列表

        返回:
            tuple[int, int]: (总文件数, 已完成文件数)
        """
        total, done = 0, 0
        for node in nodes:
            if node.get("type") == 2:
                total += 1
                if node.get("isFinished") or node.get("completePercentage", 0) >= 90:
                    done += 1
            children = node.get("children", [])
            if children:
                t, d = self._count(children)
                total += t
                done += d
        return total, done
