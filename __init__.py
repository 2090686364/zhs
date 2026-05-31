"""fuckZHS — 智慧树自动刷课工具。

Refactored package structure:

* :mod:`fuckzhs.core` — crypto, config, session, exceptions, logger
* :mod:`fuckzhs.api` — API gateway (Hike, Polymas)
* :mod:`fuckzhs.auth` — Authentication (QR, password)
* :mod:`fuckzhs.course` — Course-fucking strategies
* :mod:`fuckzhs.exam` — Exam lifecycle and AI answer engine
* :mod:`fuckzhs.models` — Data classes (Course, Video, Question, …)
* :mod:`fuckzhs.ui` — Console output utilities
* :mod:`fuckzhs.utils` — Helpers, signing, push notifications
"""

__version__ = "3.0.0"
