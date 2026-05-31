"""
二维码显示工具 —— 终端渲染与系统图片查看。

提供在终端中以文本方式显示二维码图片的功能，支持两种渲染方案：
1. 基于 cp437 字符集的 Unicode 块字符渲染（ensure_unicode=True）：
   使用 ' '、'\\xdf'、'\\xdc'、'\\xdb' 四个字符组合成像素块。
   优点是兼容性好，在任何终端上都能显示。
2. 基于 ANSI 转义序列的背景色渲染（ensure_unicode=False，即 _terminal_tty）：
   使用终端背景色（黑/白）来模拟二维码的黑白像素。
   视觉效果更好，但需要终端支持 ANSI 颜色。

当 show_in_terminal=False 时，回退到系统图片查看器打开二维码图片。
"""
from __future__ import annotations

import io
import os
import threading
from typing import Callable

from PIL import Image, ImageOps


def show_qr(img_bytes: bytes, show_in_terminal: bool = True,
            ensure_unicode: bool = False) -> None:
    """显示二维码图片。

    作为用户界面的入口函数，show_qr 根据参数决定使用哪种展示方式，
    并提供统一的调用接口。

    参数:
        img_bytes: 二维码图片的原始 PNG 字节数据。
        show_in_terminal: 为 True 时在终端渲染文本二维码，否则弹出系统窗口。
        ensure_unicode: 为 True 时使用 Unicode 块字符渲染（兼容性更好），
                        为 False 时使用 ANSI 背景色渲染（视觉效果更好）。
    """
    if show_in_terminal:
        if ensure_unicode:
            _terminal_unicode(img_bytes)
        else:
            _terminal_tty(img_bytes)
    else:
        # 系统图片查看器模式：在新的守护线程中打开图片，避免阻塞主程序
        img = Image.open(io.BytesIO(img_bytes))
        threading.Thread(target=img.show, daemon=True).start()
    print("Scan QR code")


def _terminal_unicode(img_bytes: bytes) -> None:
    """使用 Unicode 块字符在终端渲染二维码。

    实现原理：
    1. 将二维码图片缩放为 47x47 像素（保持兼容常见终端尺寸）。
    2. 转换为灰度图，以 128 为阈值二值化（黑白像素）。
    3. 使用 cp437 编码的块字符组合模拟像素：
       - chr(255) = ' ' (全白，即无背景)
       - chr(223) = '\\xdf' (上半黑)
       - chr(220) = '\\xdc' (下半黑)
       - chr(219) = '\\xdb' (全黑)
    4. 每两个像素行合成一行字符输出，提高显示密度。

    参数:
        img_bytes: 二维码 PNG 图片的字节数据。
    """
    img = Image.open(io.BytesIO(img_bytes))
    qr = img.resize((47, 47), Image.Resampling.NEAREST)
    qr = ImageOps.grayscale(qr)
    # 预计算每个灰度值对应的 cp437 字符
    chars = [bytes((code,)).decode("cp437") for code in (255, 223, 220, 219)]
    col, row = qr.size
    # 输出上边框
    result = chars[0] * 49 + "\n"
    for i in range(0, row, 2):
        result += chars[0]  # 左边框
        for j in range(col):
            # 将上下两行像素合并为一个字符
            below = (i + 1 < row) and qr.getpixel((j, i + 1)) < 128
            pix = (qr.getpixel((j, i)) < 128) + below * 2
            result += chars[pix]
        result += chars[0] + "\n"  # 右边框
    result += chars[0] * 49  # 下边框
    print(result)


def _terminal_tty(img_bytes: bytes) -> None:
    """使用 ANSI 转义序列在终端渲染二维码（视觉效果更好）。

    实现原理：
    1. 将二维码缩放为 47x47 像素。
    2. 转换为灰度图并二值化。
    3. 使用 ANSI 背景色控制码来显示黑白像素：
       - 白色像素: "\\033[0;37;47m  "（白底白字）
       - 黑色像素: "\\033[0;37;40m  "（黑底白字）
    4. 使用空格字符"  "作为像素单元，保证显示比例接近正方形。
    5. 周围用白色边框包围，便于视觉定位。

    参数:
        img_bytes: 二维码 PNG 图片的字节数据。
    """
    img = Image.open(io.BytesIO(img_bytes))
    qr = img.resize((47, 47), Image.Resampling.NEAREST)
    qr = ImageOps.grayscale(qr)
    # ANSI 控制码定义：
    # \\033[0;37;47m = 重置样式 + 白前景 + 白背景
    # \\033[0;37;40m = 重置样式 + 白前景 + 黑背景
    # \\033[0m = 重置样式
    white = "\033[0;37;47m  "
    black = "\033[0;37;40m  "
    reset = "\033[0m\n"
    col, row = qr.size
    # 输出上边框（白色）
    result = white * 49 + reset
    for i in range(row):
        result += white  # 左边框
        for j in range(col):
            result += white if qr.getpixel((j, i)) > 128 else black
        result += white + reset  # 右边框
    result += white * 49 + reset  # 下边框
    print(result)
