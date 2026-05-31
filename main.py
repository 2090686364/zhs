"""
主入口文件。

支持两种运行方式：
1. python main.py          — 直接在包目录内运行
2. python -m fuckzhs       — 以模块方式运行（通过 __main__.py 委托）

负责整个刷课流程的编排：
加载配置 → 初始化日志 → 清除旧登录态 → 登录 → 获取课程列表 → 用户交互选择 → 分发刷课
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import sys
from functools import partial
from pathlib import Path

# ──────────────────────────────────────────────────────────────────────────────
# sys.path 修正
# ──────────────────────────────────────────────────────────────────────────────
# 当通过 ``python main.py`` 在 fuckzhs/ 目录内运行时，Python 会将当前目录
# （即 fuckzhs/）加入 sys.path，但代码使用的是 ``from fuckzhs.xxx import``
# 这种绝对导入形式，需要父目录（项目根目录）在 sys.path 中才能正确解析。
# 因此手动将父目录插入 sys.path 最前面。
_SELF_DIR = Path(__file__).resolve().parent          # e.g. .../fuckzhs/
_PARENT_DIR = _SELF_DIR.parent                       # e.g. .../fuckZHS-master/
if str(_PARENT_DIR) not in sys.path:
    sys.path.insert(0, str(_PARENT_DIR))

# ── API 客户端（各平台）──────────────────────────────────────────────────────
from fuckzhs.api.hike import HikeAPIClient           # 共享课（SPOC）API
from fuckzhs.api.polymas import PolymasAPIClient     # 新版聚合 API（AI + 共享课）

# ── 认证模块 ─────────────────────────────────────────────────────────────────
from fuckzhs.auth import login_password, login_qr    # 密码登录 / 二维码登录

# ── 核心组件 ─────────────────────────────────────────────────────────────────
from fuckzhs.core.config import load_config, AppConfig
from fuckzhs.core.exceptions import AuthError
from fuckzhs.core.logger import MonoLogger
from fuckzhs.core.session import ManagedSession, cookie_jar_to_list

# ── 刷课执行器（不同课程类型）─────────────────────────────────────────────────
from fuckzhs.course.hike import HikeCourseFucker           # 共享课
from fuckzhs.course.polymas_ai import PolymasAICourseFucker # 新版 AI 课程

# ── 数据模型 ─────────────────────────────────────────────────────────────────
from fuckzhs.models.course import Course, CourseType

# ── UI 工具 ──────────────────────────────────────────────────────────────────

from fuckzhs.ui.qr_display import show_qr

# ── 工具函数 ─────────────────────────────────────────────────────────────────
from fuckzhs.utils.helpers import get_real_path
from fuckzhs.utils.push import create_push_handlers

# 模块级日志记录器
logger = logging.getLogger("fuckzhs")


def main() -> None:
    """
    CLI 主入口。

    执行流程（按顺序）：
    1. 加载配置文件（config.json）
    2. 初始化日志系统
    3. 创建网络会话（含代理配置）
    4. 清除旧的 cookies 和课程缓存，强制全新会话
    5. 执行登录（二维码优先）
    6. 初始化推送通知处理器（PushPlus / Bark）
    7. 从所有 API 源拉取课程列表
    8. 交互式展示课程，等待用户选择
    9. 根据课程类型分派对应刷课执行器
    """

    # ── 1. 加载配置 ───────────────────────────────────────────────────────────
    # 从 config.json 读取用户配置，若文件不存在则创建默认配置
    config = load_config()

    # ── 1.5 CLI 参数（可覆盖配置文件中的值）───────────────────────────────────
    parser = argparse.ArgumentParser(description="fuckZHS — 智慧树自动刷课")
    parser.add_argument("--speed", "-s", type=float, default=None,
                       help="视频播放倍速（默认从 config.json 读取，无则为 1.5）")
    args = parser.parse_args()
    if args.speed is not None:
        config.speed = args.speed

    # ── 2. 初始化日志 ──────────────────────────────────────────────────────────
    # MonoLogger 是自定义日志器，支持同时输出到控制台和文件
    root_logger = MonoLogger(
        name="root", path="./logs", to_console=True,
        level=config.log_level or "INFO",
    )
    # 同时设置标准 logging 库的级别，确保第三方库的日志也被过滤
    logging.basicConfig(level=getattr(logging, config.log_level or "INFO"))

    # ── 3. 创建网络会话 ──────────────────────────────────────────────────────
    # ManagedSession 封装了 requests.Session，自动管理 cookies 和请求重试
    proxies = config.proxies or {}
    session = ManagedSession(proxies=proxies)

    # ── 4. 清除旧登录态，强制重新登录 ────────────────────────────────────────
    # 每次启动都要求重新登录，避免串号问题
    # 删除旧的 cookies 和课程缓存，确保每次都是全新会话
    # 清除所有本地缓存的登录态：cookies、课程列表、Polymas token
    # 注意：polymas_token.json 不在此列——它是用户级 API Token，通过 CAS
    # 纯 HTTP 方式无法自动获取（Polymas 用客户端 JS 交换票据），且每次使用前
    # ensure_token() 都会验证其有效性，无需每次删除
    cookies_path = get_real_path("cookies.json")
    for filename in ("cookies.json", "execution.json"):
        p = get_real_path(filename)
        if os.path.exists(p):
            os.remove(p)
            logger.info("已清除: %s", os.path.basename(p))

    # ── 5. 登录 ────────────────────────────────────────────────────────────────
    # 每次启动都执行登录流程，不恢复旧 cookies
    try:
        if config.qrlogin:
            # 二维码显示策略：
            # - Windows 下默认在终端内显示（利用 ASCII/Unicode 字符模拟二维码）
            # - 其他平台默认弹出图片窗口
            show_in_terminal = (
                config.qr_extra.show_in_terminal
                if config.qr_extra.show_in_terminal is not None
                else (platform.system() == "Windows")
            )
            ensure_unicode = config.qr_extra.ensure_unicode or False
            callback = partial(
                show_qr,
                show_in_terminal=show_in_terminal,
                ensure_unicode=ensure_unicode,
            )
            login_qr(session, callback, image_path=config.image_path)
        else:
            # 密码登录，优先从配置读取，其次交互式输入
            username = config.username or input("Username: ")
            password = config.password or _getpass("Password: ")
            login_password(session, username, password)

        logger.info("登录成功")
        # 若配置了保存 cookies，将本次登录的 cookies 序列化到文件供下次使用
        if config.save_cookies:
            with open(cookies_path, "w") as f:
                json.dump(
                    cookie_jar_to_list(session.cookies),
                    f, indent=2, ensure_ascii=False,
                )
    except AuthError as exc:
        logger.error("登录失败: %s", exc)
        sys.exit(1)

    # ── 6. 推送通知处理器 ────────────────────────────────────────────────────
    # 支持 PushPlus 和 Bark 两种推送渠道，用于刷课完成或失败时通知用户
    pushplus_fn, bark_fn = create_push_handlers(
        config.pushplus.token if config.pushplus.enable else "",
        config.bark.token if config.bark.enable else "",
    )

    # ── 7. 获取课程列表 ──────────────────────────────────────────────────────
    # 从所有 API 源实时拉取最新课程列表（自动去重）
    exec_path = get_real_path("execution.json")
    courses: list[dict] = _fetch_all_courses(session)
    if courses:
        # 拉取成功，写入本地缓存
        with open(exec_path, "w", encoding="utf-8") as f:
            json.dump(courses, f, indent=4, ensure_ascii=False)
        logger.info("获取到 %d 门课程", len(courses))
    if not courses:
        # 没有任何可用课程，退出程序
        logger.error("没有找到课程，请检查网络或 cookies 是否有效。")
        sys.exit(1)

    # ── 8. 交互式选择课程 ────────────────────────────────────────────────────
    _print_courses(courses)
    choice = input("\n选择 (序号/逗号多选/a=全部/q=退出): ").strip()
    if choice.lower() == "q":
        sys.exit(0)
    elif choice.lower() == "a":
        # 全选所有课程
        selected_indices = list(range(len(courses)))
    else:
        # 支持逗号分隔的多选，如 "1,3,5"
        try:
            selected_indices = [int(x.strip()) - 1 for x in choice.split(",")]
        except ValueError:
            logger.error("无效输入")
            sys.exit(1)

    # 过滤有效索引
    selected = [courses[i] for i in selected_indices if 0 <= i < len(courses)]

    # ── 9. 分发刷课 ─────────────────────────────────────────────────────────
    # 遍历用户选择的课程，根据课程类型调用对应的刷课执行器
    for raw in selected:
        course = _raw_to_course(raw)
        if not course:
            continue
        try:
            _dispatch(course, session, config, pushplus_fn, bark_fn)
        except Exception as exc:
            logger.exception("刷课失败: %s — %s", course.name, exc)

    sys.exit(0)


# ── 辅助函数 ──────────────────────────────────────────────────────────────────


def _fetch_all_courses(session: ManagedSession) -> list[dict]:
    """
    从所有数据源拉取课程列表，自动去重。

    课程来源优先级（优先使用新版 API）：
    1. Polymas（新版聚合 API，同时返回 AI 课程和共享课）
    2. Hike（旧版共享课 API，去重补漏）

    Returns:
        list[dict]: 课程字典列表，每个字典包含 name, id, type, classId 等字段
    """
    courses: list[dict] = []
    polymas_ids: set[str] = set()  # 用于后续去重

    # ── 1. Polymas（新版） ───────────────────────────────────────────────────
    # Polymas 是智慧树的新版 API 网关，一个接口同时返回 AI 课程和 SPOC 共享课
    try:
        poly_api = PolymasAPIClient(session)
        poly_api.ensure_token(expected_user_id=session.get_cas_user_id())
        # 遍历三种状态：进行中(1)→已结束(2)→全部(3)，确保覆盖所有课程
        for status in (1, 2, 3):
            for c in poly_api.get_courses(status=status):
                cid = str(c.get("courseId", ""))
                if cid in polymas_ids:
                    continue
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
        logger.info("Polymas: %d 门课程", len(courses))
    except Exception as exc:
        logger.warning("Polymas 获取失败: %s", exc)

    # ── 2. Hike（旧版共享课） ────────────────────────────────────────────────
    # 作为 Polymas 的补充，获取未在 Polymas 中出现的共享课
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
        logger.info("Hike: 获取完成")
    except Exception as exc:
        logger.warning("Hike 获取失败: %s", exc)

    return courses


# 课程类型标签映射（用于交互展示时的中文显示）
TYPE_LABELS = {
    "hike": "共享课",
    "polymas_ai": "新版AI",
}


def _print_courses(courses: list[dict]) -> None:
    """
    在终端打印课程列表供用户选择。

    格式: [序号] [课程类型] 课程名称  [classId]
    例如: [ 1] [知到  ] 中国近现代史纲要
          [ 2] [新版AI] Python 程序设计  classId: 12345
    """
    print(f"\n找到 {len(courses)} 门课程:\n")
    for i, c in enumerate(courses):
        tag = TYPE_LABELS.get(c.get("type", "hike"), c.get("type", ""))
        extra = f"  classId: {c['classId']}" if c.get("classId") else ""
        print(f"  [{i+1:2d}] [{tag:6s}] {c.get('name', c.get('id', 'unknown'))}  {extra}")
    print("  [ a] 全部刷课")
    print("  [ q] 退出")


def _raw_to_course(raw: dict) -> Course | None:
    """
    将课程原始字典（来自 API 或 JSON 文件）转换为 Course 数据模型。

    转换失败时（如缺少必要字段）返回 None 并记录错误日志。
    """
    try:
        ct = CourseType.from_str(raw.get("type", "polymas_ai"))
        return Course(
            id=raw["id"],
            name=raw.get("name", "unknown"),
            course_type=ct,
            class_id=raw.get("classId"),
        )
    except (ValueError, KeyError) as exc:
        logger.error("无效的课程条目: %s — %s", raw, exc)
        return None


def _dispatch(
    course: Course,
    session: ManagedSession,
    config: AppConfig,
    pushplus_fn,
    bark_fn,
) -> None:
    """
    根据课程类型分派到对应的刷课执行器。

    每种课程类型使用不同的 API 客户端和刷课策略：
    - 共享课:  HikeCourseFucker     — SPOC 课程刷课
    - 新版 AI: PolymasAICourseFucker — 新版 AI 课程刷课
    """
    fucker_kw = dict(
        config=config,
        pushplus=pushplus_fn,
        bark=bark_fn,
    )

    if course.course_type == CourseType.HIKE:
        # 共享课：使用 SPOC/hike API
        api = HikeAPIClient(session, uuid=session.uuid)
        fucker = HikeCourseFucker(course, api, **fucker_kw)

    elif course.course_type == CourseType.POLYMAS_AI:
        # 新版 AI 课程：使用 Polymas API
        api = PolymasAPIClient(session)
        fucker = PolymasAICourseFucker(course, api, **fucker_kw)

    else:
        logger.error("未知的课程类型: %s", course.course_type)
        return

    logger.info("开始刷课: %s [%s]", course.name, course.course_type.value)
    result = fucker.execute()
    logger.info(
        "刷课完成: %s — %d/%d 个视频",
        course.name,
        result.completed_videos,
        result.total_videos,
    )


def _getpass(prompt: str = "Password: ") -> str:
    """
    安全读取密码（不回显）。

    优先使用 getpass 模块，在某些不支持的环境中回退到普通 input。
    """
    try:
        from getpass import getpass
        return getpass(prompt)
    except Exception:
        return input(prompt)


if __name__ == "__main__":
    main()
