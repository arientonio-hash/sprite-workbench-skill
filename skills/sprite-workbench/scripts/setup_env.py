# -*- coding: utf-8 -*-
r"""
Sprite Workbench Skill · 环境体检与本地工具链配置脚本 (setup_env.py)

严格原则：
  - FrameRonin 仅支持纯本地部署与本地启动 (http://127.0.0.1:5173/)，
    绝不提供、不打开、不回退至任何在线版网页链接。
  - Windows 存在 D: 盘时，默认把 FrameRonin 源码与 pip/npm 缓存放到 D:\Antigravity\，避免占用 C: 盘。
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
WORKBENCH_DIR = os.path.join(SCRIPT_DIR, "workbench")
FRAMERONIN_REPO_URL = "https://github.com/systemchester/FrameRonin.git"


def _has_d_drive():
    return os.name == "nt" and os.path.isdir("D:\\")


def get_default_cache_dir(kind):
    if _has_d_drive():
        d = os.path.join("D:\\Antigravity\\cache", kind)
    else:
        d = os.path.join(WORKBENCH_DIR, "workspace", f".{kind}_cache")
    os.makedirs(d, exist_ok=True)
    return d


def find_local_frameronin_dir(custom_dir=None):
    """
    Search standard local directories for an installed FrameRonin repo.
    Returns (existing_dir_or_None, preferred_install_dir).
    """
    candidates = []
    if custom_dir:
        candidates.append(os.path.abspath(os.path.expanduser(custom_dir)))
    env_dir = os.environ.get("FRAMERONIN_DIR", "").strip()
    if env_dir:
        candidates.append(os.path.abspath(os.path.expanduser(env_dir)))
    candidates.extend([
        os.path.join(WORKBENCH_DIR, "frameronin"),
        os.path.abspath(os.path.join(SKILL_DIR, "..", "..", "FrameRonin")),
    ])
    if _has_d_drive():
        candidates.append(r"D:\Antigravity\FrameRonin")
    candidates.append(os.path.expanduser("~/FrameRonin"))

    seen = []
    for c in candidates:
        norm = os.path.normcase(os.path.abspath(c))
        if norm not in seen:
            seen.append(norm)
            if os.path.isfile(os.path.join(c, "frontend", "package.json")):
                return os.path.abspath(c), os.path.abspath(c)

    if custom_dir:
        preferred = os.path.abspath(os.path.expanduser(custom_dir))
    elif env_dir:
        preferred = os.path.abspath(os.path.expanduser(env_dir))
    elif _has_d_drive():
        preferred = r"D:\Antigravity\FrameRonin"
    else:
        preferred = os.path.join(WORKBENCH_DIR, "frameronin")
    return None, preferred


def _http_is_ok(url, timeout=0.8):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _run_cmd_quiet(cmd, timeout=15):
    try:
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as e:
        return -1, "", str(e)


def _find_dreamina_exe():
    found = shutil.which("dreamina-canvas")
    if found:
        return found
    for cand in [
        r"D:\Antigravity\bin\dreamina-canvas.exe",
        os.path.join(WORKBENCH_DIR, "dreamina-canvas.exe"),
    ]:
        if os.path.isfile(cand):
            return cand
    return None


def check_environment(custom_fr_dir=None, fr_port=5173):
    """Collect full structured health check of local Python, FrameRonin, and Dreamina CLI."""
    py_deps = {
        "pillow": importlib.util.find_spec("PIL") is not None,
        "numpy": importlib.util.find_spec("numpy") is not None,
        "opencv-python": importlib.util.find_spec("cv2") is not None,
    }
    missing_py = [k for k, ok in py_deps.items() if not ok]

    git_exe = shutil.which("git")
    node_exe = shutil.which("node")
    npm_exe = shutil.which("npm")
    ffmpeg_exe = shutil.which("ffmpeg")

    node_ver = ""
    if node_exe:
        rc, out, _ = _run_cmd_quiet([node_exe, "-v"], timeout=5)
        if rc == 0:
            node_ver = out

    found_fr, preferred_fr = find_local_frameronin_dir(custom_fr_dir)
    fr_url = f"http://127.0.0.1:{fr_port}/"
    fr_online = _http_is_ok(fr_url)
    node_modules_ok = bool(found_fr and os.path.isdir(os.path.join(found_fr, "frontend", "node_modules")))

    # Optional Dreamina CLI status
    dm_exe = _find_dreamina_exe()
    dm_info = {
        "installed": bool(dm_exe),
        "loggedIn": False,
        "accountName": "",
        "isVip": False,
        "credits": None,
        "defaultModel": "seedance_pro_fast",
        "mode": "manual_mp4",
    }
    if dm_exe:
        rc, out, err = _run_cmd_quiet([dm_exe, "auth", "account", "--format", "json"], timeout=12)
        blob = out if "{" in out else err
        if rc == 0 and "{" in blob:
            try:
                acc = json.loads(blob[blob.index("{"):])
                if acc.get("ok"):
                    d = acc.get("data") or {}
                    u = d.get("account") or d.get("user") or d
                    dm_info["loggedIn"] = True
                    dm_info["accountName"] = (
                        d.get("displayName") or u.get("displayName") or u.get("nickname") or "已登录"
                    )
                    dm_info["isVip"] = bool(u.get("isVip") or d.get("isVip"))
                    cr = d.get("availableCredits") or d.get("credits") or u.get("credits")
                    if isinstance(cr, dict):
                        dm_info["credits"] = cr.get("available") or cr.get("total")
                    elif cr is not None:
                        dm_info["credits"] = str(cr)
                    dm_info["defaultModel"] = "seedance_2.5" if dm_info["isVip"] else "seedance_pro_fast"
                    dm_info["mode"] = "cli_direct"
            except Exception:
                pass

    actions_needed = []
    if missing_py:
        actions_needed.append("运行 `python scripts/setup_env.py --install-python-deps` 安装 Python 图像库")
    if not found_fr or not node_modules_ok:
        missing_tools = []
        if not git_exe:
            missing_tools.append("Git (https://git-scm.com/downloads)")
        if not node_exe or not npm_exe:
            missing_tools.append("Node.js 18+ LTS (https://nodejs.org/)")
        if missing_tools:
            actions_needed.append(
                f"如需本地 FrameRonin 精修，请先本机安装 {' 与 '.join(missing_tools)}，再运行 `python scripts/setup_env.py --install-frameronin`（仅支持本地部署）"
            )
        else:
            actions_needed.append("如需本地 FrameRonin 精修，运行 `python scripts/setup_env.py --install-frameronin` 一键本地部署")

    return {
        "ok": True,
        "python": {
            "executable": sys.executable,
            "version": sys.version.split()[0],
            "deps": py_deps,
            "missing": missing_py,
            "ready": len(missing_py) == 0,
        },
        "tools": {
            "git": bool(git_exe),
            "node": bool(node_exe),
            "nodeVersion": node_ver,
            "npm": bool(npm_exe),
            "ffmpeg": bool(ffmpeg_exe),
        },
        "frameRonin": {
            "localOnly": True,
            "localDir": found_fr or preferred_fr,
            "localDirExists": bool(found_fr),
            "nodeModulesInstalled": node_modules_ok,
            "localOnline": fr_online,
            "localUrl": fr_url,
            "readyToLaunch": bool(found_fr and node_modules_ok and npm_exe),
        },
        "dreamina": dm_info,
        "workbenchDir": WORKBENCH_DIR,
        "actionsNeeded": actions_needed,
    }


def install_python_deps():
    req_file = os.path.join(WORKBENCH_DIR, "requirements.txt")
    cache_dir = get_default_cache_dir("pip")
    base_cmd = [sys.executable, "-m", "pip", "install", "--cache-dir", cache_dir]
    if os.path.isfile(req_file):
        pkg_args = ["-r", req_file]
    else:
        pkg_args = ["pillow>=10.0.0", "numpy>=1.24.0", "opencv-python>=4.8.0"]

    print(f"[setup_env] 使用 pip 缓存目录：{cache_dir}", file=sys.stderr, flush=True)
    cmd_tuna = base_cmd + pkg_args + ["-i", "https://pypi.tuna.tsinghua.edu.cn/simple"]
    rc = subprocess.run(cmd_tuna).returncode
    if rc != 0:
        print("[setup_env] 清华镜像失败，回退默认 PyPI 源重试...", file=sys.stderr, flush=True)
        rc = subprocess.run(base_cmd + pkg_args).returncode
    return {
        "ok": rc == 0,
        "cacheDir": cache_dir,
        "message": "Python 图像依赖安装完成" if rc == 0 else "Python 依赖安装失败，请检查网络连接或 Python 权限",
    }


def install_local_frameronin(custom_dir=None):
    git_exe = shutil.which("git")
    node_exe = shutil.which("node")
    npm_exe = shutil.which("npm")
    missing = []
    if not git_exe:
        missing.append("Git (https://git-scm.com/downloads)")
    if not node_exe or not npm_exe:
        missing.append("Node.js 18+ LTS (https://nodejs.org/)")
    if missing:
        return {
            "ok": False,
            "missing": missing,
            "message": (
                f"缺少本地部署前提：{'、'.join(missing)}。"
                "本工具链的 FrameRonin 强制纯本地运行，请先在本机安装上述软件并重启终端，再重新执行 --install-frameronin。"
            ),
        }

    found_fr, target_dir = find_local_frameronin_dir(custom_dir)
    if not found_fr:
        os.makedirs(os.path.dirname(target_dir), exist_ok=True)
        if os.path.isdir(target_dir) and os.listdir(target_dir):
            return {
                "ok": False,
                "localDir": target_dir,
                "message": f"目标目录 {target_dir} 已存在且非空，但未找到 frontend/package.json，请用 --dir 指定其他目录。",
            }
        print(f"[setup_env] 正在克隆 FrameRonin 到本地目录：{target_dir}", file=sys.stderr, flush=True)
        rc_clone = subprocess.run([git_exe, "clone", "--depth", "1", FRAMERONIN_REPO_URL, target_dir]).returncode
        if rc_clone != 0:
            return {
                "ok": False,
                "localDir": target_dir,
                "message": "git clone FrameRonin 失败，请检查 GitHub 网络连接或代理设置后重试。",
            }

    frontend_dir = os.path.join(target_dir, "frontend")
    if not os.path.isfile(os.path.join(frontend_dir, "package.json")):
        return {
            "ok": False,
            "localDir": target_dir,
            "message": f"在 {frontend_dir} 下未找到 package.json，仓库结构可能已变化。",
        }

    npm_cache = get_default_cache_dir("npm")
    print(f"[setup_env] 正在安装 FrameRonin 前端依赖（npm 缓存：{npm_cache}）...", file=sys.stderr, flush=True)
    npm_cmd = [npm_exe, "install", "--cache", npm_cache]
    rc_npm = subprocess.run(npm_cmd, cwd=frontend_dir).returncode
    if rc_npm != 0:
        print("[setup_env] 默认 npm 源失败，尝试 npmmirror 国内镜像重试...", file=sys.stderr, flush=True)
        rc_npm = subprocess.run(
            npm_cmd + ["--registry=https://registry.npmmirror.com"],
            cwd=frontend_dir,
        ).returncode
    if rc_npm != 0:
        return {
            "ok": False,
            "localDir": target_dir,
            "message": "npm install 失败，请检查 Node.js 版本（需 18+）与网络后重试。",
        }

    return {
        "ok": True,
        "localDir": target_dir,
        "localUrl": "http://127.0.0.1:5173/",
        "message": f"本地 FrameRonin 安装完成：{target_dir}",
    }


def start_local_frameronin(custom_dir=None, port=5173, wait_seconds=20):
    url = f"http://127.0.0.1:{port}/"
    if _http_is_ok(url):
        found_fr, _ = find_local_frameronin_dir(custom_dir)
        return {
            "ok": True,
            "alreadyRunning": True,
            "localDir": found_fr or "",
            "url": url,
            "message": f"本地 FrameRonin 已在运行：{url}",
        }

    npm_exe = shutil.which("npm")
    if not npm_exe:
        return {
            "ok": False,
            "url": None,
            "message": "本机未检测到 Node.js / npm。FrameRonin 仅允许本地运行，请先安装 Node.js 18+ LTS 后再执行 --install-frameronin。",
        }

    found_fr, preferred_fr = find_local_frameronin_dir(custom_dir)
    if not found_fr:
        return {
            "ok": False,
            "url": None,
            "localDir": preferred_fr,
            "message": (
                "未检测到已安装的本地 FrameRonin。"
                "请先运行 `python scripts/setup_env.py --install-frameronin` 完成本地安装（本工作流仅支持本地版）。"
            ),
        }

    frontend_dir = os.path.join(found_fr, "frontend")
    if not os.path.isdir(os.path.join(frontend_dir, "node_modules")):
        return {
            "ok": False,
            "url": None,
            "localDir": found_fr,
            "message": f"本地 FrameRonin 缺少 node_modules，请先运行 `python scripts/setup_env.py --install-frameronin --dir \"{found_fr}\"`。",
        }

    if os.name == "nt":
        cmd = ["cmd", "/c", "npm", "run", "dev", "--", "--port", str(port), "--host", "127.0.0.1"]
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
        popen_kwargs = {"creationflags": creationflags}
    else:
        cmd = [npm_exe, "run", "dev", "--", "--port", str(port), "--host", "127.0.0.1"]
        popen_kwargs = {"start_new_session": True}

    try:
        subprocess.Popen(
            cmd,
            cwd=frontend_dir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **popen_kwargs,
        )
    except Exception as e:
        return {"ok": False, "url": None, "message": f"启动本地 FrameRonin 失败：{e}"}

    deadline = time.time() + max(3, int(wait_seconds))
    while time.time() < deadline:
        if _http_is_ok(url, timeout=0.6):
            return {
                "ok": True,
                "alreadyRunning": False,
                "localDir": found_fr,
                "url": url,
                "message": f"本地 FrameRonin 已启动：{url}",
            }
        time.sleep(0.5)

    return {
        "ok": False,
        "localDir": found_fr,
        "url": url,
        "message": f"本地 FrameRonin 正在后台启动，但在 {wait_seconds} 秒内未监听到 {url}，请稍后刷新重试或检查 5173 端口。",
    }


def main():
    parser = argparse.ArgumentParser(description="Sprite Workbench Skill 环境体检与纯本地工具配置")
    parser.add_argument("--check", action="store_true", help="检查 Python 依赖、纯本地 FrameRonin 与即梦 CLI 状态")
    parser.add_argument("--install-python-deps", action="store_true", help="安装 pillow / numpy / opencv-python")
    parser.add_argument("--install-frameronin", action="store_true", help="克隆并安装纯本地 FrameRonin（需 Git + Node.js 18+）")
    parser.add_argument("--start-frameronin", action="store_true", help="在后台启动纯本地 FrameRonin (127.0.0.1:5173)")
    parser.add_argument("--dir", default=None, help="自定义本地 FrameRonin 目录（默认优先 D:\\Antigravity\\FrameRonin）")
    parser.add_argument("--port", type=int, default=5173, help="本地 FrameRonin 端口（默认 5173）")
    args = parser.parse_args()

    if not (args.check or args.install_python_deps or args.install_frameronin or args.start_frameronin):
        args.check = True

    overall_ok = True
    results = {}

    if args.install_python_deps:
        res = install_python_deps()
        results["installPythonDeps"] = res
        overall_ok = overall_ok and res["ok"]

    if args.install_frameronin:
        res = install_local_frameronin(custom_dir=args.dir)
        results["installFrameRonin"] = res
        overall_ok = overall_ok and res["ok"]

    if args.start_frameronin:
        res = start_local_frameronin(custom_dir=args.dir, port=args.port)
        results["startFrameRonin"] = res
        overall_ok = overall_ok and res["ok"]

    if args.check:
        results["check"] = check_environment(custom_fr_dir=args.dir, fr_port=args.port)

    out = results["check"] if list(results.keys()) == ["check"] else {"ok": overall_ok, **results}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if overall_ok else 1)


if __name__ == "__main__":
    main()
