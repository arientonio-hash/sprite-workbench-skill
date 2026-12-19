# -*- coding: utf-8 -*-
"""
Sprite Workbench Skill · 工作台启动器 (start_workbench.py)

用法示例：
  python scripts/start_workbench.py --open
  python scripts/start_workbench.py --open --with-frameronin
  python scripts/start_workbench.py --port 8765 --lan
"""

import argparse
import importlib.util
import os
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
WORKBENCH_DIR = os.path.join(SCRIPT_DIR, "workbench")


def main():
    parser = argparse.ArgumentParser(description="启动本地 2D 精灵表一键工作台")
    parser.add_argument("--port", type=int, default=0, help="指定监听端口（默认自动从 8765 起找空闲端口）")
    parser.add_argument("--open", action="store_true", help="启动后自动打开系统浏览器")
    parser.add_argument("--lan", action="store_true", help="监听 0.0.0.0，允许同局域网同学通过浏览器共同访问")
    parser.add_argument("--with-frameronin", action="store_true", help="同步启动纯本地 FrameRonin (127.0.0.1:5173)")
    parser.add_argument("--frameronin-dir", default=None, help="自定义本地 FrameRonin 目录")
    args = parser.parse_args()

    missing = [
        pkg for mod, pkg in (("PIL", "pillow"), ("numpy", "numpy"), ("cv2", "opencv-python"))
        if importlib.util.find_spec(mod) is None
    ]
    if missing:
        print(f"[错误] 缺少 Python 图像处理库：{', '.join(missing)}")
        print("请先运行：python scripts/setup_env.py --install-python-deps")
        sys.exit(1)

    if args.with_frameronin:
        sys.path.insert(0, SCRIPT_DIR)
        import setup_env

        res = setup_env.start_local_frameronin(custom_dir=args.frameronin_dir)
        if res["ok"]:
            print(f"[FrameRonin] {res['message']}", flush=True)
        else:
            print(f"[FrameRonin 提示] {res['message']}", flush=True)
            print("[FrameRonin 提示] 工作台仍将继续启动（可直接使用内置抽帧抠像引擎）。", flush=True)

    server_py = os.path.join(WORKBENCH_DIR, "server.py")
    if not os.path.isfile(server_py):
        print(f"[错误] 未找到工作台服务端文件：{server_py}")
        sys.exit(1)

    cmd = [sys.executable, server_py]
    if args.port > 0:
        cmd.append(f"--port={args.port}")
    if args.open:
        cmd.append("--open")
    if args.lan:
        cmd.append("--lan")

    env = os.environ.copy()
    if args.frameronin_dir:
        env["FRAMERONIN_DIR"] = os.path.abspath(args.frameronin_dir)

    try:
        sys.exit(subprocess.call(cmd, cwd=WORKBENCH_DIR, env=env))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
