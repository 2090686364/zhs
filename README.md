# fuckZHS 食用指北

## WTF?

这是一个 _Python3_ 的自动脚本, 用于自动刷智慧树课程, 为您节约有限的生命.

### Features

- 支持 Polymas AI 课 + Hike 共享课（SPOC）
- 二维码 / 密码登录
- 自动上报观看进度
- 支持 PushPlus / Bark 推送通知
- ~~屎山已重构为模块化架构~~

---

## 准备工作

- _Python3.10_ 及以上版本
- `pip install -r requirements.txt`

---

## 如何使用

登陆方式：**二维码** 或 **密码**

```bash
cd fuckzhs
python main.py        # 二维码登录
python main.py -s 5   # 5 倍速刷
```

启动后步骤：扫码登录 → 自动拉课程列表 → 选课 → 开干

信息优先级: **命令行 > 配置文件 > 交互输入**

---

### 配置文件

_config.json_（首次运行自动生成）：

```json
{
  "username": "",
  "password": "",
  "qrlogin": true,
  "save_cookies": true,
  "proxies": {},
  "logLevel": "INFO",
  "tree_view": true,
  "progressbar_view": true,
  "speed": 1.5,
  "qr_extra": {
    "show_in_terminal": null,
    "ensure_unicode": false
  },
  "image_path": "",
  "pushplus": {
    "enable": false,
    "token": ""
  },
  "bark": {
    "enable": false,
    "token": "https://example.com/xxxxxxxxx"
  },
  "ai": {
    "enabled": false,
    "use_zhidao_ai": true,
    "openai": {
      "api_base": "",
      "api_key": "",
      "model_name": ""
    },
    "ppt_processing": {
      "provide_to_ai": false,
      "moon_shot": {
        "api_base": "",
        "api_key": ""
      }
    },
    "use_stream": true
  },
  "config_version": "3.0.0"
}
```

| 字段 | 干啥的 |
|------|--------|
| `username` / `password` | 账号密码，`qrlogin=true` 时可留空 |
| `qrlogin` | `true`=扫码, `false`=密码 |
| `save_cookies` | 保存 Cookie，短时间内免登录 |
| `speed` | ~~POWERR AND SPEEEEED~~ 默认 1.5，越大越快 |
| `logLevel` | `DEBUG` 会记录请求，**别乱分享日志，当心被盒武** |
| `pushplus` / `bark` | 刷完推送通知到手机 |
| `ai` | AI 答题（实验性，一般用不着） |

---

### 命令行参数

```
python main.py [选项]

  -s, --speed FLOAT    刷课速度倍率（默认 1.5）
  -h, --help           显示帮助
```

---

## 刷课流程

```
登录 (passport.zhihuishu.com)
  │
  ├─ Polymas (cloudapi.polymas.com)
  │    └─ 拉 AI 课 + SPOC 共享课
  │
  └─ Hike (hikeservice.zhihuishu.com)
       └─ 拉共享课（去重补漏）
            │
            └── 选课 → 遍历章节树 → 找到视频
                           │
                           └── 循环上报进度（每次 +30s）
                                sleep 随 speed 反比缩短
                                进度 ≥ 90% → 标记完成
```

---

## 项目结构

```
fuckzhs/
├── main.py              # 入口
├── auth/login.py        # 登录（密码 + 二维码）
├── api/
│   ├── base.py          # API 基类
│   ├── polymas.py       # Polymas 平台 API
│   └── hike.py          # Hike 共享课 API
├── course/
│   ├── base.py          # 刷课器基类
│   ├── polymas_ai.py    # AI 课刷课
│   └── hike.py          # 共享课刷课
├── core/
│   ├── config.py        # 配置
│   ├── session.py       # HTTP 会话管理
│   ├── progress.py      # 进度条
│   └── logger.py        # 日志
├── utils/
│   ├── sign.py          # Hike MD5 签名（含逆向过程，见后记）
│   └── helpers.py       # 杂项工具
└── docs/
    └── api-reference.md # API 接口文档
```

---

## 后记 —— 逆向小故事

> 这一段是授人以渔，因为网站以后更新可能会改内容，我又没时间更新，就先把思路写在这。以下内容针对校内学分课的 `API`（"hike" 开头的域名）。

### Chapter 0: Too Young Too Naive

本以为从后端入手会很轻松，没想到一开浏览器开发者模式就遇到了问题 —— 网页检测到 _DevTools_ 立即停止响应。

不管了，用抓包工具直接看请求。

抓到页面向服务器报告进度的请求：拿 `GET` 干 `POST` 的活，那个 `uuid` 根本就不是真的 UUID，七八个随机字符而已。

参数里大部分都很直接，照着搬就行。只剩下 `signature` 不明。

结果一试，服务器返回 `"rt": null`。原来这个 `signature` 真是个 MD5 签名，必须和其他参数配套才能拿到合法响应。只能去前端 JS 里找 salt 了。

于是开始人生第一次反混淆 _JavaScript_...

### Chapter 1: 反混淆

开头是一大坨 1.4k 个 Base64 字符串的列表，被 RC4 加密了。解密函数被套了无数层无意义的循环和分支。

去掉垃圾代码后，核心解密逻辑简化成：

```python
def decrypt(index: str, key: str):
    index = int(index, 16)
    encrypted = b64dec(table[index])
    key = key.encode()
    # ... RC4 解密 ...
```

解密完后还得把列表旋转 138 位，才能还原真正的字符串表。

解密替换后的代码里全是这种垃圾：

```javascript
var Wtf = {
    RvuT: function (dyo, bie) { return dyo === bie; },
    oPhT: function (Jely, Inp, Stb) { return Jely(Inp, Stb) },
    stEbU: "d0gky", RlVDj: "rk8Eb"
}
if (Wtf.oPhT(Wtf.RvuT, Wtf.stEbU, Wtf.RlVDj) {
    console.log("WTF");
}
// 等价于 if (false) { ... }
// 等价于：do fucking nothing but consuming your CPU
```

### Chapter 2: 找到签名

删了大批垃圾代码后，随手一翻发现：

```javascript
function jobany(params) {
    var lennora = kenshin.ADD(kenshin.ADD(
        kenshin.ADD(kenshin.ADD(kenshin.ADD(
          kenshin.ADD(kenshin.ADD(kenshin.ADD(
            kenshin.ADD("o6xpt3b#Qy$Z", params.uuid
          ), params.courseId), params.fileId
        ), params.studyTotalTime), params.startDate
      ), params.endDate), params.endWatchTime
    ), params.startWatchTime), params.uuid);
    return kenshin.APPLY($md5, lennora);
}
```

是**盐**！`o6xpt3b#Qy$Z`！

### Chapter 3: 签名算法

```python
from hashlib import md5

SALT = "o6xpt3b#Qy$Z"

def sign(p: dict) -> str:
    raw = (
        SALT
        + p["uuid"]
        + p["courseId"]
        + p["fileId"]
        + p["studyTotalTime"]
        + p["startDate"]
        + p["endDate"]
        + p["endWatchTime"]
        + p["startWatchTime"]
        + p["uuid"]  # uuid 在尾部重复一次
    )
    return md5(raw.encode()).hexdigest()
```

算是**努力**的**靠自己**完成作业了。

---

给把如此凌乱的内容看到最后的您一些安慰吧。

祝您学习像 Anya 一样好, 料理如 Yor 一般出色!

![bonus](./images/bonus.jpg)
(sauce: Pixiv; pid:[97128620](https://www.pixiv.net/en/artworks/97128620))
