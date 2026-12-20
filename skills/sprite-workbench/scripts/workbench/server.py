# -*- coding: utf-8 -*-
"""
精灵表一键工作台 - 本地 Web 服务端 (server.py)
纯 Python 标准库 ThreadingHTTPServer，零额外 Web 框架依赖，兼容 Python 3.9–3.14。
"""

import json
import mimetypes
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import engine_core as core

STATIC_DIR = os.path.join(core.BASE_DIR, "static")


def _safe_join(root, rel_path):
    rel_path = urllib.parse.unquote(rel_path).lstrip("/\\")
    full = os.path.abspath(os.path.join(root, rel_path))
    root_abs = os.path.abspath(root)
    if not full.startswith(root_abs):
        return None
    return full


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # Quiet console except errors
        pass

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _read_raw(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        return self.rfile.read(length) if length > 0 else b""

    def _send_file(self, filepath, download_name=None):
        if not filepath or not os.path.isfile(filepath):
            self.send_error(404, "File not found")
            return
        size = os.path.getsize(filepath)
        ctype, _ = mimetypes.guess_type(filepath)
        if filepath.lower().endswith(".mp4"):
            ctype = "video/mp4"
        elif filepath.lower().endswith(".gif"):
            ctype = "image/gif"
        elif filepath.lower().endswith(".png"):
            ctype = "image/png"
        elif filepath.lower().endswith(".zip"):
            ctype = "application/zip"
        elif filepath.lower().endswith(".txt"):
            ctype = "text/plain; charset=utf-8"
        elif filepath.lower().endswith(".csv"):
            ctype = "text/csv; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"

        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            try:
                spec = range_hdr.replace("bytes=", "").split(",")[0].strip()
                s_str, e_str = spec.split("-")
                start = int(s_str) if s_str else 0
                end = int(e_str) if e_str else size - 1
                start = max(0, min(start, size - 1))
                end = max(start, min(end, size - 1))
                chunk_len = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(chunk_len))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with open(filepath, "rb") as f:
                    f.seek(start)
                    rem = chunk_len
                    while rem > 0:
                        buf = f.read(min(65536, rem))
                        if not buf:
                            break
                        self.wfile.write(buf)
                        rem -= len(buf)
                return
            except Exception:
                pass

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            enc = urllib.parse.quote(download_name)
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{enc}")
        self.end_headers()
        with open(filepath, "rb") as f:
            while True:
                buf = f.read(65536)
                if not buf:
                    break
                self.wfile.write(buf)

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            return self._send_file(os.path.join(STATIC_DIR, "index.html"))
        if path.startswith("/static/"):
            fp = _safe_join(STATIC_DIR, path[len("/static/"):])
            return self._send_file(fp)
        if path.startswith("/files/"):
            fp = _safe_join(core.TASKS_DIR, path[len("/files/"):])
            dl = qs.get("download", [None])[0]
            return self._send_file(fp, download_name=dl)
        if path.startswith("/exports/"):
            fp = _safe_join(core.EXPORTS_DIR, path[len("/exports/"):])
            dl = os.path.basename(fp) if fp else None
            return self._send_file(fp, download_name=dl)

        if path == "/api/state":
            return self._send_json({"ok": True, "state": core.load_state()})
        if path == "/api/env":
            return self._send_json({"ok": True, "env": core.get_environment_status()})
        if path == "/api/template-csv":
            csv_txt = (
                "\ufeff名称,英文代号,分类,动作描述,帧数,单格尺寸,帧率,备注\n"
                "主角疾走,char_hero_run_r,主角,朝右原地疾走循环,4,160,10,保持服装线条稳定、脚底对齐\n"
                "基础小怪移动,en_01_mob_walk_r,怪物,朝右原地快跑循环,4,128,10,剪影清晰\n"
                "挥刀特效,vfx_slash_arc,特效,横向水墨弧光挥斩,4,256,12,黑白灰度方便染色\n"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Length", str(len(csv_txt)))
            enc = urllib.parse.quote("通用需求清单模板.csv")
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{enc}")
            self.end_headers()
            self.wfile.write(csv_txt)
            return

        # Job status: /api/tasks/<id>/job
        parts = [p for p in path.split("/") if p]
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "job":
            tid = parts[2]
            return self._send_json({"ok": True, "job": core.get_job_status(tid), "state": core.load_state()})

        self.send_error(404, "Not found")

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        parts = [p for p in path.split("/") if p]

        try:
            # Update project name
            if path == "/api/project":
                body = self._read_json()
                st = core.load_state()
                if "projectName" in body:
                    st["projectName"] = (body["projectName"] or "未命名游戏美术项目").strip()
                core.save_state(st)
                return self._send_json({"ok": True, "state": st})

            # Parse requirement document ONLY (save into docCatalog for selective checkbox confirmation)
            if path == "/api/parse-doc":
                fname = urllib.parse.unquote(self.headers.get("X-Filename", "requirements.txt"))
                raw = self._read_raw()
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("gb18030", errors="replace")
                items = core.parse_requirements_text(fname, text)
                if not items:
                    return self._send_json({"ok": False, "error": "未能从该文档中识别出素材条目，请检查格式或下载通用 CSV 模板。"}, 400)
                # Assign stable preview codes so user can see exact filenames before confirming
                seen = set()
                for idx, it in enumerate(items, 1):
                    it["code"] = core.make_safe_code(
                        it.get("code") or f"{it['name']} {it.get('action', '')}",
                        existing_codes=seen,
                        fallback_idx=idx,
                    )
                    seen.add(it["code"])
                st = core.load_state()
                st["docCatalog"] = {
                    "filename": fname,
                    "loadedAt": core._now_str(),
                    "items": items,
                }
                core.save_state(st)
                return self._send_json({"ok": True, "catalog": st["docCatalog"], "state": st})

            # Add ONLY user-checked items from requirement doc into workspace tasks
            if path == "/api/tasks/add-selected":
                body = self._read_json()
                selected = body.get("items") or []
                if not selected:
                    return self._send_json({"ok": False, "error": "请至少勾选 1 个素材任务"}, 400)
                st = core.load_state()
                existing_codes = {t["code"] for t in st["tasks"]}
                added = []
                for idx, it in enumerate(selected, start=len(st["tasks"]) + 1):
                    rec = core.create_task_record(
                        name=it.get("name", f"素材 {idx}"),
                        code=it.get("code", ""),
                        action=it.get("action", "原地循环移动"),
                        frames=it.get("frames", 4),
                        cell_size=it.get("cellSize", 160),
                        fps=it.get("fps", 10),
                        category=it.get("category", "文档导入"),
                        notes=it.get("notes", ""),
                        existing_codes=existing_codes,
                        idx=idx,
                    )
                    existing_codes.add(rec["code"])
                    st["tasks"].append(rec)
                    added.append(rec)
                core.save_state(st)
                return self._send_json({
                    "ok": True,
                    "addedCount": len(added),
                    "firstTaskId": added[0]["id"],
                    "state": st,
                })

            # Parse & import requirement document (.md / .csv / .txt) directly (legacy/API helper)
            if path == "/api/import-doc":
                fname = urllib.parse.unquote(self.headers.get("X-Filename", "requirements.txt"))
                raw = self._read_raw()
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("gb18030", errors="replace")
                items = core.parse_requirements_text(fname, text)
                if not items:
                    return self._send_json({"ok": False, "error": "未能从该文档中识别出素材条目，请检查格式或下载通用 CSV 模板。"}, 400)
                st = core.load_state()
                existing_codes = {t["code"] for t in st["tasks"]}
                added = []
                for idx, it in enumerate(items, start=len(st["tasks"]) + 1):
                    rec = core.create_task_record(
                        name=it["name"], code=it.get("code", ""), action=it.get("action", "原地循环移动"),
                        frames=it.get("frames", 4), cell_size=it.get("cellSize", 160),
                        fps=it.get("fps", 10), category=it.get("category", "文档导入"),
                        notes=it.get("notes", ""), existing_codes=existing_codes, idx=idx,
                    )
                    existing_codes.add(rec["code"])
                    st["tasks"].append(rec)
                    added.append(rec)
                core.save_state(st)
                return self._send_json({"ok": True, "addedCount": len(added), "state": st})

            # Create a single task manually
            if path == "/api/tasks":
                body = self._read_json()
                st = core.load_state()
                existing_codes = {t["code"] for t in st["tasks"]}
                rec = core.create_task_record(
                    name=body.get("name", "新精灵素材"),
                    code=body.get("code", ""),
                    action=body.get("action", "原地循环移动"),
                    frames=body.get("targetFrames", 4),
                    cell_size=body.get("cellSize", 160),
                    fps=body.get("fps", 10),
                    direction=body.get("direction", "朝右"),
                    category=body.get("category", "角色/怪物"),
                    notes=body.get("notes", ""),
                    existing_codes=existing_codes,
                    idx=len(st["tasks"]) + 1,
                )
                st["tasks"].append(rec)
                core.save_state(st)
                return self._send_json({"ok": True, "task": rec, "state": st})

            # Clear all tasks (reset workspace)
            if path == "/api/tasks/clear":
                st = core.load_state()
                for t in st["tasks"]:
                    tdir = os.path.join(core.TASKS_DIR, t["id"])
                    if os.path.isdir(tdir):
                        shutil.rmtree(tdir, ignore_errors=True)
                st["tasks"] = []
                core.save_state(st)
                return self._send_json({"ok": True, "state": st})

            # Launch local FrameRonin
            if path == "/api/frameronin/launch":
                res = core.start_local_frameronin()
                return self._send_json({"ok": True, "result": res})

            # Export all done sprite sheets as a standardized ZIP
            if path == "/api/export-zip":
                zip_path, zip_name = core.export_delivery_zip()
                return self._send_json({
                    "ok": True,
                    "zipName": zip_name,
                    "downloadUrl": f"/exports/{urllib.parse.quote(zip_name)}",
                })

            # Open local folder in Windows Explorer
            if path == "/api/open-folder":
                body = self._read_json()
                tid = body.get("taskId")
                sub = body.get("sub", "")
                if tid:
                    target = core.get_task_dir(tid)
                    if sub:
                        cand = _safe_join(target, sub)
                        if cand and os.path.isdir(cand):
                            target = cand
                else:
                    target = core.EXPORTS_DIR if sub == "exports" else core.WORKSPACE_DIR
                if os.name == "nt" and os.path.isdir(target):
                    subprocess.Popen(["explorer", target])
                return self._send_json({"ok": True, "path": target})

            # Task-specific endpoints: /api/tasks/<id>/<action>
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks":
                tid, action = parts[2], parts[3]

                if action == "update":
                    body = self._read_json()
                    st = core.load_state()
                    t = core.find_task(st, tid)
                    if not t:
                        return self._send_json({"ok": False, "error": "任务不存在"}, 404)
                    for k in ("name", "code", "category", "action", "direction", "notes", "prompt"):
                        if k in body and isinstance(body[k], str):
                            t[k] = body[k].strip()
                    for k in ("targetFrames", "cellSize", "fps"):
                        if k in body:
                            t[k] = int(body[k])
                    if body.get("regenPrompt"):
                        t["prompt"] = core.build_default_prompt(t)
                    t["updatedAt"] = core._now_str()
                    core.save_state(st)
                    return self._send_json({"ok": True, "task": t, "state": st})

                if action == "delete":
                    st = core.load_state()
                    st["tasks"] = [x for x in st["tasks"] if x["id"] != tid]
                    tdir = os.path.join(core.TASKS_DIR, tid)
                    if os.path.isdir(tdir):
                        shutil.rmtree(tdir, ignore_errors=True)
                    core.save_state(st)
                    return self._send_json({"ok": True, "state": st})

                if action == "upload-sample":
                    st = core.load_state()
                    t = core.find_task(st, tid)
                    if not t:
                        return self._send_json({"ok": False, "error": "任务不存在"}, 404)
                    fname = urllib.parse.unquote(self.headers.get("X-Filename", "sample.png"))
                    ext = os.path.splitext(fname)[1].lower()
                    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                        ext = ".png"
                    raw = self._read_raw()
                    tdir = core.get_task_dir(tid)
                    sdir = os.path.join(tdir, "samples")
                    os.makedirs(sdir, exist_ok=True)
                    sid = f"s_{core.uuid.uuid4().hex[:8]}"
                    rel_file = f"samples/{sid}_orig{ext}"
                    save_path = os.path.join(tdir, rel_file)
                    with open(save_path, "wb") as f:
                        f.write(raw)
                    img = core.read_image_bgra(save_path)
                    h, w = img.shape[:2]
                    samples = core.ensure_task_samples(t)
                    sample_rec = {
                        "id": sid,
                        "file": rel_file,
                        "origName": os.path.basename(fname),
                        "size": [w, h],
                        "cropBox": None,
                        "greenFile": None,
                        "greenMode": "auto_cutout",
                        "role": "appearance",
                        "useForVideo": True,
                    }
                    samples.append(sample_rec)
                    t["activeSampleId"] = sid
                    core.sync_primary_sample_fields(t)
                    t["updatedAt"] = core._now_str()
                    core.save_state(st)
                    return self._send_json({"ok": True, "sample": sample_rec, "task": t, "state": st})

                if action == "sample-action":
                    body = self._read_json()
                    st = core.load_state()
                    t = core.find_task(st, tid)
                    if not t:
                        return self._send_json({"ok": False, "error": "任务不存在"}, 404)
                    samples = core.ensure_task_samples(t)
                    sid = body.get("sampleId")
                    op = body.get("op")
                    idx = next((i for i, s in enumerate(samples) if s["id"] == sid), -1)
                    if idx < 0:
                        return self._send_json({"ok": False, "error": "样图不存在"}, 404)
                    if op == "select":
                        t["activeSampleId"] = sid
                    elif op == "toggle_video":
                        samples[idx]["useForVideo"] = not bool(samples[idx].get("useForVideo", True))
                    elif op == "set_role":
                        samples[idx]["role"] = str(body.get("role") or "appearance")
                    elif op == "move_left" and idx > 0:
                        samples[idx - 1], samples[idx] = samples[idx], samples[idx - 1]
                    elif op == "move_right" and idx < len(samples) - 1:
                        samples[idx + 1], samples[idx] = samples[idx], samples[idx + 1]
                    elif op == "delete":
                        rem = samples.pop(idx)
                        tdir = core.get_task_dir(tid)
                        for rk in ("file", "greenFile"):
                            if rem.get(rk):
                                p = _safe_join(tdir, rem[rk])
                                if p and os.path.isfile(p):
                                    try:
                                        os.remove(p)
                                    except Exception:
                                        pass
                        if t.get("activeSampleId") == sid:
                            t["activeSampleId"] = samples[0]["id"] if samples else None
                    core.sync_primary_sample_fields(t)
                    t["updatedAt"] = core._now_str()
                    core.save_state(st)
                    return self._send_json({"ok": True, "task": t, "state": st})

                if action == "prepare-green":
                    body = self._read_json()
                    st = core.load_state()
                    t = core.find_task(st, tid)
                    if not t:
                        return self._send_json({"ok": False, "error": "任务不存在"}, 404)
                    samples = core.ensure_task_samples(t)
                    if not samples:
                        return self._send_json({"ok": False, "error": "请先上传至少 1 张角色/素材样图"}, 400)
                    tdir = core.get_task_dir(tid)
                    mode = body.get("mode", "auto_cutout")
                    bg_tol = float(body.get("bgTol", 14.0))
                    height_ratio = float(body.get("heightRatio", 0.58))
                    foot_y_ratio = float(body.get("footYRatio", 0.80))
                    run_all = bool(body.get("all", False))

                    if run_all:
                        targets = samples
                    else:
                        sid = body.get("sampleId") or t.get("activeSampleId")
                        target = next((s for s in samples if s["id"] == sid), samples[0])
                        target["cropBox"] = body.get("cropBox")
                        targets = [target]

                    last_info = None
                    for s in targets:
                        sample_path = os.path.join(tdir, s["file"])
                        if not os.path.exists(sample_path):
                            continue
                        info = core.prepare_green_screen(
                            sample_path,
                            tdir,
                            crop_box=s.get("cropBox"),
                            mode=mode,
                            bg_tol=bg_tol,
                            height_ratio=height_ratio,
                            foot_y_ratio=foot_y_ratio,
                            out_cutout_name=f"samples/{s['id']}_cutout.png",
                            out_green_name=f"samples/{s['id']}_green.png",
                        )
                        s["greenFile"] = info["greenRel"]
                        s["greenMode"] = mode
                        last_info = info

                    core.sync_primary_sample_fields(t)
                    if t["status"] == "draft" and t.get("greenImage"):
                        t["status"] = "green_ready"
                    t["updatedAt"] = core._now_str()
                    core.save_state(st)
                    return self._send_json({"ok": True, "info": last_info, "processedCount": len(targets), "task": t, "state": st})

                if action == "generate-video":
                    body = self._read_json()
                    res = core.start_dreamina_video_job(
                        task_id=tid,
                        prompt=body.get("prompt", ""),
                        model=body.get("model", "seedance_pro_fast"),
                        duration=int(body.get("duration", 5)),
                        ratio=body.get("ratio", "1:1"),
                        resolution=body.get("resolution", "720P"),
                        video_mode=body.get("videoMode", "auto"),
                        credit_ceiling=body.get("creditCeiling"),
                    )
                    return self._send_json(res, 200 if res.get("ok") else 400)

                if action == "upload-video":
                    st = core.load_state()
                    t = core.find_task(st, tid)
                    if not t:
                        return self._send_json({"ok": False, "error": "任务不存在"}, 404)
                    raw = self._read_raw()
                    tdir = core.get_task_dir(tid)
                    mp4_path = os.path.join(tdir, "video_raw.mp4")
                    with open(mp4_path, "wb") as f:
                        f.write(raw)
                    meta = core.index_video_frames(tid, mp4_path)
                    t["videoFile"] = "video_raw.mp4"
                    t["videoMeta"] = meta
                    t["videoConfirmed"] = False
                    t["status"] = "video_ready"
                    t["selectedFrames"] = meta.get("recommendedFrames", [])
                    t["updatedAt"] = core._now_str()
                    core.save_state(st)
                    return self._send_json({"ok": True, "meta": meta, "task": t, "state": st})

                if action == "confirm-video":
                    body = self._read_json()
                    st = core.load_state()
                    t = core.find_task(st, tid)
                    if not t or not t.get("videoFile"):
                        return self._send_json({"ok": False, "error": "请先生成或上传视频"}, 400)
                    confirmed = bool(body.get("confirmed", True))
                    t["videoConfirmed"] = confirmed
                    if confirmed and t["status"] in ("draft", "green_ready", "video_ready"):
                        t["status"] = "video_confirmed"
                    t["updatedAt"] = core._now_str()
                    core.save_state(st)
                    return self._send_json({"ok": True, "task": t, "state": st})

                if action == "preview-sheet":
                    body = self._read_json()
                    res = core.build_sprite_sheet_bundle(
                        tid,
                        frame_indices=body.get("frameIndices", []),
                        settings=body.get("settings"),
                        preview_only=True,
                    )
                    return self._send_json({"ok": True, "preview": res})

                if action == "build-sheet":
                    body = self._read_json()
                    deliv = core.build_sprite_sheet_bundle(
                        tid,
                        frame_indices=body.get("frameIndices", []),
                        settings=body.get("settings"),
                        preview_only=False,
                    )
                    return self._send_json({"ok": True, "deliverables": deliv, "state": core.load_state()})

                if action == "import-sheet":
                    raw = self._read_raw()
                    cols = qs.get("cols", [None])[0]
                    fps = int(qs.get("fps", ["10"])[0])
                    foot = float(qs.get("foot", ["0.92"])[0])
                    deliv = core.import_external_spritesheet(
                        tid, raw, cols=(int(cols) if cols and cols.isdigit() else None),
                        fps=fps, foot_baseline=foot,
                    )
                    return self._send_json({"ok": True, "deliverables": deliv, "state": core.load_state()})

            self.send_error(404, "Unknown endpoint")
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 500)


def _find_free_port(preferred=8765, host="127.0.0.1"):
    for p in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, p))
                return p
            except OSError:
                continue
    return preferred


def _get_lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def main():
    lan_mode = "--lan" in sys.argv
    bind_host = "0.0.0.0" if lan_mode else "127.0.0.1"
    port = _find_free_port(8765, host=bind_host)
    open_browser = "--open" in sys.argv
    for arg in sys.argv[1:]:
        if arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])

    server = ThreadingHTTPServer((bind_host, port), StudioHandler)
    local_url = f"http://127.0.0.1:{port}/"
    print("=" * 60)
    print("  精灵表一键工作台 (Sprite Workbench) 已启动！")
    print(f"  本机访问地址: {local_url}")
    if lan_mode:
        print(f"  局域网共享地址: http://{_get_lan_ip()}:{port}/")
    print("  工作目录:", core.WORKSPACE_DIR)
    print("  关闭此窗口即可退出服务。")
    print("=" * 60, flush=True)

    if open_browser:
        def _open_url():
            try:
                if os.name == "nt":
                    os.startfile(local_url)
                else:
                    webbrowser.open(local_url)
            except Exception:
                try:
                    webbrowser.open(local_url)
                except Exception:
                    pass
        threading.Timer(0.6, _open_url).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
