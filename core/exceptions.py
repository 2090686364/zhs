"""
Custom exception hierarchy for the fuckZHS application.

fuckZHS 应用的自定义异常层次结构。

┌────────────────────┐
│   ZHSException     │  (base / 基类)
├────────────────────┤
│ AuthError          │  Authentication / credential issues
│ CaptchaError       │  Server requires CAPTCHA
│ TimeLimitExceeded  │  Per-course time budget exceeded
│ APIError           │  API returned an error code
│ CourseNotFound     │  Requested course does not exist
│ ExamError          │  Exam lifecycle failure
│ TokenExpired       │  Auth token (e.g. Polymas) expired
│ ConfigError        │  Configuration is invalid
└────────────────────┘

所有自定义异常均继承自 ZHSException，使得上层代码只需捕获 ZHSException
即可统一处理所有已知的应用级错误，避免遗漏特定异常类型。
"""


class ZHSException(Exception):
    """Base exception for all fuckZHS errors.

    所有 fuckZHS 自定义异常的基类。

    继承自标准的 Exception，作为整个应用自定义异常体系的根节点。
    所有模块抛出的业务异常都应该继承此类，以确保上层可以通过
    ``except ZHSException`` 统一捕获和处理。
    """


class AuthError(ZHSException):
    """Authentication failed (bad credentials, SMS required, etc.).

    认证失败异常。

    当登录凭证无效、需要短信验证码、密码错误或其他认证流程失败时抛出。
    """


class CaptchaError(ZHSException):
    """Server requires CAPTCHA verification.

    验证码验证异常。

    当服务器要求进行验证码（CAPTCHA）验证时抛出。验证码通常需要人工介入识别，
    此类异常将通知用户手动完成验证或等待验证码服务处理。
    """


class TimeLimitExceeded(ZHSException):
    """The configured time limit for a course has been reached.

    课程时间超限异常。

    当某一门课程已达到用户配置的时间预算上限时抛出。
    用于控制自动刷课的时长，避免单门课程消耗过多时间。
    """


class APIError(ZHSException):
    """The remote API returned an unexpected error code.

    API 响应错误异常。

    当远程 API 返回非预期的错误码、响应格式不正确、或 HTTP 状态码异常时抛出。
    """


class CourseNotFound(ZHSException):
    """The specified course ID does not exist or is inaccessible.

    课程不存在异常。

    当指定的课程 ID 在用户课程列表中不存在、或当前用户无权访问时抛出。
    """


class ExamError(ZHSException):
    """Something went wrong during the exam lifecycle.

    考试生命周期异常。

    在考试相关操作（开始考试、提交答案、查询成绩等）过程中出现异常时抛出。
    """


class TokenExpired(ZHSException):
    """An auth token (Polymas / CAS) has expired and renewal failed.

    认证令牌过期异常。

    当智慧树的认证令牌（如 Polymas 或 CAS 令牌）已过期且自动续期失败时抛出。
    通常需要用户重新登录。
    """


class ConfigError(ZHSException):
    """Invalid or missing configuration.

    配置错误异常。

    当应用程序配置无效、缺少必要配置项、或配置格式不正确时抛出。
    例如：缺少 API 密钥、代理格式错误等。
    """
