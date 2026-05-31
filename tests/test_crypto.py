"""
加密模块测试 —— 针对 core/crypto.py 的单元测试。

crypto.py 是项目中独立性最强的模块（不依赖其他业务模块），
因此选择它作为测试覆盖的目标。测试用例覆盖了以下核心功能：

- Cipher 类的加密/解密往返测试
- WatchPoint 类的时间点追踪功能测试
- get_ev/rev_ev 编码解码函数测试

使用 pytest 框架编写。
"""
import json
import pytest
from fuckzhs.core.crypto import Cipher, WatchPoint, get_ev, rev_ev, VIDEO_KEY, AI_KEY


class TestCipher:
    """Cipher 类（AES 加密/解密）的测试用例。"""

    def test_encrypt_decrypt_roundtrip(self):
        """测试使用视频密钥进行加密再解密，结果应与原文一致。"""
        c = Cipher(VIDEO_KEY)
        plain = '{"hello": "world", "num": 42}'
        encrypted = c.encrypt(plain)
        decrypted = c.decrypt(encrypted)
        assert json.loads(decrypted) == json.loads(plain)

    def test_encrypt_decrypt_ai_key(self):
        """测试使用 AI 密钥进行加密再解密，结果应与原文一致。"""
        c = Cipher(AI_KEY)
        plain = "test data with AI key"
        encrypted = c.encrypt(plain)
        decrypted = c.decrypt(encrypted)
        assert decrypted == plain

    def test_encrypt_decrypt_empty_string(self):
        """测试空字符串的加密/解密，边界情况处理。"""
        c = Cipher()
        plain = ""
        encrypted = c.encrypt(plain)
        decrypted = c.decrypt(encrypted)
        assert decrypted == ""

    def test_encrypt_json_roundtrip(self):
        """测试 JSON 对象的加密/解密往返，确保结构完整。"""
        c = Cipher()
        obj = {"courseId": "123", "classId": 456, "dateFormate": 1729175218000}
        encrypted = c.encrypt_json(obj)
        decrypted = c.decrypt_json(encrypted)
        assert decrypted == obj


class TestWatchPoint:
    """WatchPoint 类（视频观看时间点追踪）的测试用例。

    WatchPoint 用于生成模拟视频观看过程中的时间点序列，
    这些时间点会被加密后提交给服务端，模拟真实的观看行为。
    """

    def test_initial_state(self):
        """验证初始状态：观看点列表为 [0, 1]，最后一个点为 1。"""
        wp = WatchPoint()
        assert wp.wp == [0, 1]
        assert wp.last == 1

    def test_add_appends_points(self):
        """验证 add 方法：添加新时间点后列表变长，最后一个点被更新。"""
        wp = WatchPoint()
        initial_len = len(wp.wp)
        wp.add(30)
        assert len(wp.wp) > initial_len
        assert wp.last == 30

    def test_get_returns_comma_separated(self):
        """验证 get 方法：返回的字符串以逗号分隔时间点。"""
        wp = WatchPoint()
        result = wp.get()
        assert isinstance(result, str)
        assert "," in result

    def test_reset(self):
        """验证 reset 方法：重置后恢复到 [0, 1] 的初始状态。"""
        wp = WatchPoint(100)
        wp.add(200)
        wp.reset()
        assert wp.wp == [0, 1]
        assert wp.last == 1

    def test_gen(self):
        """验证 gen 静态方法：根据时间点生成下一个点值。

        该方法是 WatchPoint 的核心算法，基于当前观看位置
        推算下一个要提交的时间点。
        """
        assert WatchPoint.gen(0) == 2
        assert WatchPoint.gen(5) == 3
        assert WatchPoint.gen(10) == 4


class TestEv:
    """编码/解码函数（get_ev / rev_ev）的测试用例。

    这些函数用于将观看时间点数据编码为服务端可识别的格式，
    以及将服务端返回的数据解码为本地格式。
    """

    def test_get_ev_returns_string(self):
        """验证 get_ev 返回的是非空字符串。"""
        result = get_ev([1, 2, 3, 4, 5])
        assert isinstance(result, str)
        assert len(result) > 0

    def test_get_ev_with_string_values(self):
        """验证 get_ev 能处理字符串列表类型的输入。"""
        result = get_ev(["abc", "def"])
        assert isinstance(result, str)
        assert len(result) > 0

    def test_rev_ev_roundtrip(self):
        """验证 get_ev 和 rev_ev 构成一个完整的往返：
        编码后再解码，结果与原始数据相同。"""
        data = [100, 200, 300, 400]
        ev = get_ev(data)
        recovered = rev_ev(ev)
        assert recovered == ";".join(map(str, data))

    def test_rev_ev_custom_key(self):
        """验证使用自定义密钥时的编码/解码往返。"""
        data = [1, 2, 3]
        ev = get_ev(data, key="zhihuishu")
        recovered = rev_ev(ev, key="zhihuishu")
        assert recovered == ";".join(map(str, data))
