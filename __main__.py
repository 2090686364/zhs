"""
程序入口点 —— 支持 ``python -m fuckzhs`` 启动。

当用户使用 ``python -m fuckzhs`` 命令运行项目时，
Python 会先查找包内的 __main__.py 并执行其中的代码。

本文件扮演入口委托者的角色，将实际启动逻辑交给
fuckzhs.main 模块中的 main() 函数处理。
"""
from fuckzhs.main import main

if __name__ == "__main__":
    main()
