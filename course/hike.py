"""
共享课（Hike）课程刷课实现

处理智慧树平台共享课（hikeservice 子系统）的自动化刷课逻辑。
共享课采用独立的 API 接口（hike.zhihuishu.com），
课程内容按资源菜单树（Resource Menu Tree）的层级结构组织。

本模块的 HikeCourseFucker 实现了对共享课章节树的递归遍历、
视频播放进度的模拟上报以及非视频资源的标记完成。
"""
from __future__ import annotations

import logging
import os
import time
from random import random
from typing import Any

from fuckzhs.api.hike import HikeAPIClient
from fuckzhs.core.exceptions import TimeLimitExceeded
from fuckzhs.core.progress import progress_bar
from fuckzhs.course.base import CourseFucker
from fuckzhs.models.course import Course, StudyProgress

logger = logging.getLogger(__name__)


class HikeCourseFucker(CourseFucker):
    """共享课（Hike）课程刷课器。

    处理 hikeservice 子系统的共享课自动化学习，
    支持课程结构递归遍历、视频播放模拟和文件标记完成。
    """

    def __init__(self, course: Course, api: HikeAPIClient, **kwargs) -> None:
        super().__init__(course, **kwargs)
        self._api = api

    # ── 公开接口 ────────────────────────────────────────────────────

    def execute(self) -> StudyProgress:
        """执行共享课（Hike）课程刷课流程。

        处理流程：
          1. 设置请求头中的 Origin 和 Referer（模拟浏览器环境）
          2. 获取课程的资源菜单树（根节点）
          3. 递归遍历整棵树，处理每个视频/文件节点
          4. 支持 Ctrl+C 中断（KeyboardInterrupt）
          5. 统计总耗时并返回进度汇总

        返回:
            StudyProgress: 包含已刷视频数和总耗时的进度汇总
        """
        logger.info("Fucking Hike course: %s (%s)", self.course.name, self.course.id)
        # 设置 HTTP 请求头，模拟从 hikeservice 页面发起的请求
        self._api._session.session.headers.update({
            "Origin": "https://hike.zhihuishu.com",
            "Referer": "https://hike.zhihuishu.com/",
        })

        # 获取课程资源菜单树
        root = self._api.query_resource_menu_tree(self.course.id)
        if not isinstance(root, list):
            root = [root]

        begin = time.time()
        progress = StudyProgress(elapsed_seconds=0)

        try:
            # 递归遍历每个章节节点
            for chapter in root:
                self._traverse(chapter, progress)
        except KeyboardInterrupt:
            logger.info("User interrupted")

        progress.elapsed_seconds = time.time() - begin
        logger.info("Done: %s, %.2fs", self.course.name, progress.elapsed_seconds)
        return progress

    # ── 树遍历 ──────────────────────────────────────────────────────

    def _traverse(self, node: Any, progress: StudyProgress, depth: int = 0) -> None:
        """递归遍历课程资源树的节点。

        树节点的两种类型：
          - 目录节点（存在 childList）：递归处理每个子节点
          - 叶子节点（无 childList）：判断并处理具体资源文件

        叶子节点的处理规则：
          - dataType == 3：视频文件，调用 _fuck_video 模拟播放
          - dataType == None：不支持的类型（如测验），跳过
          - 其他 dataType：普通文件，调用 _fuck_file 标记完成

        参数:
            node: 当前树节点字典
            progress: 进度统计对象（会在遍历过程中累加数据）
            depth: 当前递归深度（用于日志缩进）
        """
        prefix = "  " * depth
        child_list = node.get("childList")
        if child_list:
            # 目录节点：递归处理每个子节点
            name = node.get("name", "")
            if name:
                print(f"{prefix}[目录] {name}")
            for child in child_list:
                self._traverse(child, progress, depth + 1)
        else:
            # 叶子节点：具体的学习资源文件
            file_id = node.get("id")
            study_time = node.get("studyTime") or 0
            total_time = node.get("totalTime") or 0
            name = node.get("name", "")

            # 如果已学时长超过完成阈值，跳过该资源
            if study_time >= total_time * self._end_threshold:
                logger.debug("Skipping %s (already done)", file_id)
                return

            progress.total_videos += 1
            try:
                match node.get("dataType"):
                    case 3:
                        # 视频文件：模拟播放
                        print(f"{prefix}  [视频] {name}")
                        if self._fuck_video(file_id, name, study_time, total_time):
                            progress.completed_videos += 1
                    case None:
                        # 不支持的文件类型（如测验/问卷），仅记录日志
                        logger.info("Unsupported file type (quiz?): %s", name)
                    case _:
                        # 其他类型文件：直接标记完成
                        self._fuck_file(file_id)
                        progress.completed_videos += 1
            except TimeLimitExceeded:
                # 时间限制异常向上传播，终止整个刷课流程
                raise
            except Exception as exc:
                logger.error("Failed to fuck file %s: %s", file_id, exc)

    def _fuck_video(self, file_id: str, name: str, prev_time: int, total_time: int) -> None:
        """模拟播放 Hike 视频资源。

        处理流程：
          1. 先调用 stu_view_file 标记开始观看
          2. 后台初始化视频拉流（防检测）
          3. 按倍速逐步推进播放进度
          4. 每播放 30 秒或播放完成时，向服务器上报进度
          5. 使用进度条展示当前状态

        参数:
            file_id: 视频文件 ID
            name: 视频名称
            prev_time: 已有学习时长（秒），在此基础继续播放
            total_time: 视频总时长（秒）
        """
        cid = self.course.id
        logger.debug("Fucking video %s (%s) of course %s", name, file_id, cid)
        begin = time.time()

        try:
            # 标记开始观看并初始化视频拉流
            self._api.stu_view_file(cid, file_id)
            self._watch_video_init(file_id)
        except Exception as exc:
            logger.error("视频初始化失败 %s: %s", file_id, exc)
            return False

        # 每次向服务器上报 30 秒的播放进度，这个步长与 polymas 保持一致
        step = 30
        played = prev_time
        # 只需播放到总时长的 91% 即可标记完成（平台允许少量未看完）
        end_time = max(total_time * self._end_threshold, 1.0)
        start_date = int(time.time() * 1000)

        # 循环推进播放进度，直到达到完成阈值
        completed = False
        max_iters = int(end_time / step) + 120  # 超时保护：最多比预期多 120 次
        while played is not None and played <= end_time and max_iters > 0:
            max_iters -= 1
            time.sleep(1 / max(self._speed or 1, 0.1))
            self._fucked_time += 1
            played = min(played + step, end_time)

            try:
                reported = self._api.save_study_record(
                    cid, file_id, int(played), prev_time, start_date
                )
                if reported is None:
                    logger.error("save_study_record returned None")
                    break
                # 用服务器返回的值覆盖本地进度，防止服务端和本地不一致
                prev_time, played = reported, reported
            except Exception as exc:
                logger.error("Failed to report progress: %s", exc)
                break  # 上报失败则中止本次视频

            progress_bar(played, end_time, suffix="done",
                         enabled=self._progressbar_view)
        else:
            # while 正常结束（played >= end_time），视频播放完成
            completed = True

        # 播放完成后短暂随机休眠，模拟人工停顿
        if completed:
            time.sleep(random() + 1)

        return completed

    def _fuck_file(self, file_id: str) -> None:
        """处理非视频类型的学习资源（直接标记为已观看）。

        对于文档、图片等非视频资源，调用 stu_view_file 接口
        直接标记为已完成，无需模拟播放过程。

        参数:
            file_id: 文件资源 ID
        """
        self._api.stu_view_file(self.course.id, file_id)
        time.sleep(random() * 2 + 1)

    def _watch_video_init(self, video_id: str) -> None:
        """在后台线程中初始化视频拉流，模拟真实播放器行为。

        智慧树服务端会记录视频初始化请求。如果不发这个请求就直接上报
        播放进度，容易被判定为脚本刷课。这里用独立线程异步执行，
        不阻塞主流程。

        参数:
            video_id: 视频文件 ID
        """
        import threading
        import requests as req
        import re as re_m
        import json as json_m

        def _do():
            try:
                # 请求视频初始化接口，获取视频流地址
                r = self._api._session.get(
                    "https://newbase.zhihuishu.com/video/initVideo",
                    params={"jsonpCallBack": "result", "videoID": video_id, "_": int(time.time() * 1000)},
                )
                # 解析 JSONP 格式的返回结果
                match = re_m.match(r"^result\((.*)\)$", r.text)
                if match:
                    url = json_m.loads(match.group(1))["result"]["lines"][0]["lineUrl"]
                    # 实际请求视频流地址，模拟播放器拉流
                    req.get(url, timeout=5)
            except Exception:
                pass

        threading.Thread(target=_do, daemon=True).start()
