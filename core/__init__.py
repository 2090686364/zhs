"""
Core components: crypto, session, config, exceptions, logger.

core —— 核心功能模块

该模块封装了 fuckZHS 应用中所有通用的核心基础设施，包括：

- config:      应用配置的加载、校验与迁移管理
- crypto:      智慧树平台所需的加解密工具（AES-CBC、WatchPoint、ev 签名）
- exceptions:  自定义异常层次结构，覆盖认证、验证码、API 错误等场景
- logger:      多级别文件日志记录器，支持按级别分文件输出
- progress:    终端进度条显示工具
- session:     统一的 HTTP 会话管理（Cookie 存储、代理、重试策略）
"""
