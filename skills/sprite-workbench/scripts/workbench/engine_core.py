# -*- coding: utf-8 -*-
"""
精灵表一键工作台 - 核心引擎 (engine_core.py)
纯通用 2D 游戏精灵表流水线：
  1. 通用需求文档解析 (Markdown / CSV / TXT)
  2. 样图可视化框选裁切 + 智能去底垫纯绿幕 (#00FF00)
  3. 即梦 (dreamina-canvas) CLI 异步视频生成（含积分确认闸门）+ 外部 MP4 导入
  4. 视频抽帧胶片条 + 智能循环帧推荐 + 绿幕抠像去水印 + 脚底基准线对齐 + 精灵表/单帧/GIF/验收图打包
  5. 纯本地 FrameRonin 联动 + 外部精灵表回传收录 + 一键 ZIP 规范交付包
"""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import zipfile
from datetime import datetime

import cv2
import numpy as np
from PIL import Image, ImageDraw

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORKSPACE_DIR = os.path.join(BASE_DIR, "workspace")
TASKS_DIR = os.path.join(WORKSPACE_DIR, "tasks")
EXPORTS_DIR = os.path.join(WORKSPACE_DIR, "exports")
STATE_FILE = os.path.join(WORKSPACE_DIR, "state.json")

os.makedirs(TASKS_DIR, exist_ok=True)
os.makedirs(EXPORTS_DIR, exist_ok=True)

_STATE_LOCK = threading.RLock()
_JOBS_LOCK = threading.RLock()
_ACTIVE_JOBS = {}  # task_id -> job dict


# ---------------------------------------------------------------------------
# Workspace state persistence
# ---------------------------------------------------------------------------
def _default_state():
    return {
        "projectName": "未命名游戏美术项目",
        "tasks": [],
        "docCatalog": None,
        "updatedAt": _now_str(),
    }


def _now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_state():
    with _STATE_LOCK:
        if not os.path.exists(STATE_FILE):
            st = _default_state()
            save_state(st)
            return st
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return _default_state()


def save_state(state):
    with _STATE_LOCK:
        state["updatedAt"] = _now_str()
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)


def get_task_dir(task_id):
    d = os.path.join(TASKS_DIR, task_id)
    os.makedirs(d, exist_ok=True)
    return d


def find_task(state, task_id):
    for t in state["tasks"]:
        if t["id"] == task_id:
            return t
    return None


# ---------------------------------------------------------------------------
# Safe filename / slug helpers
# ---------------------------------------------------------------------------
_COMMON_CN_MAP = {
    "主角": "player", "英雄": "hero", "角色": "char", "侠客": "hero",
    "小怪": "mob", "敌人": "enemy", "怪物": "monster", "首领": "boss", "精英": "elite",
    "待机": "idle", "站立": "idle", "呼吸": "idle",
    "行走": "walk", "走路": "walk", "移动": "walk", "挪步": "walk", "拖步": "walk",
    "奔跑": "run", "疾走": "run", "跑步": "run", "冲刺": "dash", "闪避": "dash",
    "攻击": "atk", "挥刀": "slash", "斩击": "slash", "施法": "cast",
    "受击": "hurt", "死亡": "die", "濒死": "lowhp", "飞行": "fly", "振翅": "fly",
    "漂浮": "float", "特效": "vfx", "刀光": "slash", "火焰": "fire", "雷电": "lightning",
}


def make_safe_code(name, existing_codes=None, fallback_idx=1):
    """Build a clean ASCII lowercase filename code for any asset name."""
    raw = (name or "").strip()
    # If user already provided a clean English token inside text, prefer it
    eng = re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", raw)
    if eng:
        base = re.sub(r"[^a-z0-9_]+", "_", eng[0].lower()).strip("_")
    else:
        parts = []
        for k, v in _COMMON_CN_MAP.items():
            if k in raw and v not in parts:
                parts.append(v)
        if parts:
            base = "_".join(parts[:3])
        else:
            base = f"sprite_{fallback_idx:02d}"
    if existing_codes:
        cand = base
        n = 2
        while cand in existing_codes:
            cand = f"{base}_{n:02d}"
            n += 1
        return cand
    return base


def build_default_prompt(task):
    """Generate a high-consistency green-screen animation prompt for any 2D game asset."""
    name = task.get("name", "角色")
    action = (task.get("action") or "原地循环奔跑").strip()
    direction = task.get("direction", "朝右")
    style_note = (task.get("notes") or "").strip()
    extra = f"额外要求：{style_note}。" if style_note else ""
    return (
        f"2D游戏精灵动画素材，固定正侧面平视镜头，镜头绝对静止不推进不缩放不晃动。"
        f"画面中央的「{name}」保持原始画风、服装轮廓、线条质感与配色完全一致，面向{direction}，在原地做流畅自然的「{action}」无缝循环动作，角色身体居中且脚底始终保持在同一水平位置不漂移出画。"
        f"背景保持100%纯平亮绿色绿幕(#00FF00)，无地面阴影、无背景景物、无烟雾光晕、无文字水印。{extra}"
    )


def create_task_record(name, code="", action="原地循环移动", frames=4, cell_size=160, fps=10,
                       direction="朝右", category="角色/怪物", notes="", existing_codes=None, idx=1):
    tid = f"t_{uuid.uuid4().hex[:8]}"
    safe_code = re.sub(r"[^a-z0-9_]+", "_", (code or "").lower()).strip("_")
    if not safe_code:
        safe_code = make_safe_code(f"{name} {action}", existing_codes=existing_codes, fallback_idx=idx)
    rec = {
        "id": tid,
        "name": name.strip() or f"精灵素材 {idx}",
        "code": safe_code,
        "category": (category or "角色/怪物").strip(),
        "action": (action or "原地循环移动").strip(),
        "direction": (direction or "朝右").strip(),
        "targetFrames": int(max(1, min(16, frames))),
        "cellSize": int(max(32, min(512, cell_size))),
        "fps": int(max(1, min(30, fps))),
        "footBaseline": 0.92,
        "notes": (notes or "").strip(),
        "prompt": "",
        "status": "draft",  # draft -> green_ready -> video_ready -> video_confirmed -> done
        "sampleImage": None,
        "sampleSize": None,
        "cropBox": None,
        "greenImage": None,
        "greenMode": "auto_cutout",
        "samples": [],
        "activeSampleId": None,
        "videoFile": None,
        "videoMeta": None,
        "videoConfirmed": False,
        "dreamina": {},
        "selectedFrames": [],
        "extractSettings": {
            "greenTolerance": 56,
            "removeWatermark": True,
            "despill": True,
            "flipH": False,
            "usableRatio": 0.84,
            "footBaseline": 0.92,
            "cellSize": int(max(32, min(512, cell_size))),
            "fps": int(max(1, min(30, fps))),
        },
        "deliverables": None,
        "createdAt": _now_str(),
        "updatedAt": _now_str(),
    }
    rec["prompt"] = build_default_prompt(rec)
    return rec


# ---------------------------------------------------------------------------
# Generic Requirement Document Parser (.md / .csv / .txt)
# ---------------------------------------------------------------------------
def _extract_int_from_text(text, patterns, default):
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
    return default


def parse_requirements_text(filename, text):
    """
    Parse ANY generic Markdown table, CSV, or line-based text requirement document
    into a list of sprite-sheet task drafts. Zero hardcoded game assumptions!
    """
    ext = os.path.splitext(filename or "")[1].lower()
    raw_items = []
    text = text.lstrip("\ufeff")

    # 1) CSV mode
    if ext == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            name = (
                norm.get("名称") or norm.get("资产名称") or norm.get("角色名称")
                or norm.get("敌人名称") or norm.get("name") or norm.get("title") or ""
            )
            if not name:
                # Fallback first non-empty value
                vals = [v for v in norm.values() if v]
                name = vals[0] if vals else ""
            if not name:
                continue
            code = norm.get("英文代号") or norm.get("命名") or norm.get("code") or norm.get("filename") or ""
            action = norm.get("动作") or norm.get("动作描述") or norm.get("状态") or norm.get("action") or "原地循环移动"
            frames_s = norm.get("帧数") or norm.get("frames") or norm.get("帧/张") or "4"
            size_s = norm.get("画布") or norm.get("单格尺寸") or norm.get("尺寸") or norm.get("size") or "160"
            fps_s = norm.get("帧率") or norm.get("fps") or "10"
            cat = norm.get("类别") or norm.get("分类") or norm.get("category") or "角色/怪物"
            notes = norm.get("备注") or norm.get("说明") or norm.get("要求") or norm.get("notes") or ""
            frames = _extract_int_from_text(frames_s, [r"(\d+)\s*[×xX]\s*1", r"(\d+)\s*帧", r"(\d+)"], 4)
            cell = _extract_int_from_text(size_s, [r"(?:–|-|~)\s*(\d+)", r"(\d{2,3})"], 160)
            fps = _extract_int_from_text(fps_s, [r"(\d+)"], 10)
            raw_items.append({
                "name": name, "code": code, "action": action,
                "frames": max(2, min(12, frames)),
                "cellSize": cell if 32 <= cell <= 512 else 160,
                "fps": fps if 1 <= fps <= 30 else 10,
                "category": cat, "notes": notes,
            })
        return raw_items

    # 2) Markdown tables detection
    lines = text.splitlines()
    table_parsed = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-\|]+\|$", lines[i + 1].strip()):
            headers = [re.sub(r"[*_`]", "", c).strip() for c in line.strip("|").split("|")]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cols = [re.sub(r"[*`]|<br\s*/?>", " ", c).strip() for c in lines[i].strip().strip("|").split("|")]
                i += 1
                if len(cols) < 2:
                    continue
                row_map = {headers[k]: cols[k] if k < len(cols) else "" for k in range(len(headers))}
                row_full = " ".join(cols)
                # Only treat as sprite-sheet/animation row if table looks like asset list
                # Find best name column
                name = ""
                for hk, hv in row_map.items():
                    if any(w in hk for w in ["名称", "资产", "角色", "敌人", "状态", "素材", "Name", "name"]):
                        if hv and not re.match(r"^[A-Za-z]-\d+$", hv):
                            name = hv
                            break
                if not name:
                    # Pick col 1 if col 0 is an ID like A-01 / 1
                    name = cols[1] if (re.match(r"^([A-Za-z]-?\d+|\d+)$", cols[0]) and len(cols) > 1) else cols[0]
                if not name or any(skip in name for skip in ["总计", "合计", "小计", "全游"]):
                    continue
                # Find frames: only import animated items if the document explicitly distinguishes static vs spritesheet,
                # OR if it's a short custom list, import all rows!
                is_static_explicit = ("静态单图" in row_full or "单张静态" in row_full) and ("精灵表" not in row_full and "帧" not in row_full)
                if is_static_explicit:
                    continue
                # Extract frame count
                frames = _extract_int_from_text(row_full, [r"(\d+)\s*[×xX]\s*1", r"(\d+)\s*帧"], 0)
                if frames == 0:
                    # Check if a column specifically mentions sprite/action
                    if "精灵表" in row_full or "循环" in row_full:
                        frames = 4
                    else:
                        # Skip non-animation metadata rows in huge docs (like style comparison tables)
                        if any(h in " ".join(headers) for h in ["水墨", "强光", "优势", "验收项", "阶段", "AI 可以"]):
                            continue
                        frames = 4
                # Extract code
                code = ""
                for hk, hv in row_map.items():
                    if any(w in hk for w in ["命名", "代号", "code", "文件"]):
                        m = re.search(r"[a-z][a-z0-9_]{3,}", hv)
                        if m:
                            code = re.sub(r"_sheet_\d+f$", "", m.group(0))
                            break
                # Extract canvas size
                cell = 160
                for hk, hv in row_map.items():
                    if any(w in hk for w in ["画布", "单格", "规格", "尺寸"]):
                        c_val = _extract_int_from_text(hv, [r"(?:–|-|~)\s*(\d{2,3})", r"(\d{2,3})\s*[×xX]", r"(\d{2,3})"], 0)
                        if 32 <= c_val <= 512:
                            cell = c_val
                            break
                # Extract fps if present in row or fps column
                fps_val = 10
                for hk, hv in row_map.items():
                    if any(w in hk for w in ["帧率", "fps", "FPS"]):
                        f_v = _extract_int_from_text(hv, [r"(\d+)"], 0)
                        if 1 <= f_v <= 30:
                            fps_val = f_v
                            break
                # Extract action/notes
                action = "原地循环移动"
                notes_parts = []
                for hk, hv in row_map.items():
                    if any(w in hk for w in ["交付", "动作", "拆解", "形态"]) and hv:
                        action = hv[:40]
                    elif any(w in hk for w in ["行为", "造型", "剪影", "要点", "要求", "说明", "备注"]) and hv:
                        notes_parts.append(hv[:80])
                table_parsed.append({
                    "name": name[:36],
                    "code": code,
                    "action": action,
                    "frames": max(2, min(12, frames)),
                    "cellSize": cell,
                    "fps": fps_val,
                    "category": "文档导入",
                    "notes": "；".join(notes_parts)[:140],
                })
        else:
            i += 1

    if table_parsed:
        return table_parsed

    # 3) Plain bullet / line list fallback (works for ANY simple text brief!)
    for raw_line in lines:
        s = re.sub(r"^[\s\-\*\d\.、]+", "", raw_line).strip()
        if not s or s.startswith("#") or len(s) < 2:
            continue
        frames = _extract_int_from_text(s, [r"(\d+)\s*[×xX]\s*1", r"(\d+)\s*帧"], 4)
        cell = _extract_int_from_text(s, [r"(\d{2,3})\s*px", r"(\d{2,3})\s*[×xX]\s*\d{2,3}"], 160)
        if not (32 <= cell <= 512):
            cell = 160
        fps = _extract_int_from_text(s, [r"(\d+)\s*fps"], 10)
        parts = re.split(r"[:：|｜/，,]+", s, maxsplit=2)
        name = parts[0].strip()[:32]
        action = parts[1].strip()[:40] if len(parts) > 1 else "原地循环移动"
        notes = parts[2].strip()[:120] if len(parts) > 2 else ""
        raw_items.append({
            "name": name, "code": "", "action": action,
            "frames": max(2, min(12, frames)), "cellSize": cell,
            "fps": fps if 1 <= fps <= 30 else 10,
            "category": "文本导入", "notes": notes,
        })
    return raw_items


# ---------------------------------------------------------------------------
# Image I/O helpers (Chinese path safe on Windows)
# ---------------------------------------------------------------------------
def read_image_bgra(path):
    arr = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"无法读取图片: {path}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    elif img.shape[2] == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    return img


def save_pil_png(pil_img, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pil_img.save(path, format="PNG")


# ---------------------------------------------------------------------------
# Step 1: Prepare clean 1024x1024 chroma-green reference image
# ---------------------------------------------------------------------------
def ensure_task_samples(task):
    """Ensure task has normalized multi-sample array (backwards compatible with legacy single-image tasks)."""
    if "samples" not in task or not isinstance(task["samples"], list):
        task["samples"] = []
    if not task["samples"] and task.get("sampleImage"):
        sid = "s_legacy"
        task["samples"].append({
            "id": sid,
            "file": task["sampleImage"],
            "origName": os.path.basename(task["sampleImage"]),
            "size": task.get("sampleSize") or [0, 0],
            "cropBox": task.get("cropBox"),
            "greenFile": task.get("greenImage"),
            "greenMode": task.get("greenMode") or "auto_cutout",
            "role": "appearance",
            "useForVideo": True,
        })
        task["activeSampleId"] = sid
    if task["samples"] and not any(s["id"] == task.get("activeSampleId") for s in task["samples"]):
        task["activeSampleId"] = task["samples"][0]["id"]
    return task["samples"]


def sync_primary_sample_fields(task):
    """Keep legacy sampleImage/greenImage mirrored to active sample for sidebar thumbnails & compat."""
    samples = ensure_task_samples(task)
    if not samples:
        task["sampleImage"] = None
        task["sampleSize"] = None
        task["cropBox"] = None
        task["greenImage"] = None
        task["activeSampleId"] = None
        return
    act = next((s for s in samples if s["id"] == task.get("activeSampleId")), samples[0])
    task["sampleImage"] = act["file"]
    task["sampleSize"] = act.get("size")
    task["cropBox"] = act.get("cropBox")
    # Prefer active sample's greenFile, else first available greenFile
    first_green = act.get("greenFile") or next((s.get("greenFile") for s in samples if s.get("greenFile")), None)
    task["greenImage"] = first_green
    task["greenMode"] = act.get("greenMode") or "auto_cutout"


def prepare_green_screen(sample_path, out_dir, crop_box=None, mode="auto_cutout",
                         bg_tol=14.0, height_ratio=0.58, foot_y_ratio=0.80, canvas_size=1024,
                         out_cutout_name="cutout.png", out_green_name="green_1024.png"):
    """
    Crop sample image (optional normalized crop_box={x,y,w,h} in 0..1),
    optionally perform padded floodFill + GrabCut cutout, and place cleanly
    on a pure #00FF00 green screen (1024x1024 RGB PNG).
    """
    bgra = read_image_bgra(sample_path)
    H, W = bgra.shape[:2]

    if crop_box and all(k in crop_box for k in ("x", "y", "w", "h")):
        x1 = max(0, min(W - 2, int(round(float(crop_box["x"]) * W))))
        y1 = max(0, min(H - 2, int(round(float(crop_box["y"]) * H))))
        x2 = max(x1 + 2, min(W, int(round((float(crop_box["x"]) + float(crop_box["w"])) * W))))
        y2 = max(y1 + 2, min(H, int(round((float(crop_box["y"]) + float(crop_box["h"])) * H))))
        crop = bgra[y1:y2, x1:x2].copy()
    else:
        crop = bgra.copy()

    ch, cw = crop.shape[:2]
    has_real_alpha = int(crop[:, :, 3].min()) < 245

    if mode == "alpha_direct" or (mode == "auto_cutout" and has_real_alpha):
        rgba = cv2.cvtColor(crop, cv2.COLOR_BGRA2RGBA)
        alpha = rgba[:, :, 3]
        ys, xs = np.where(alpha > 20)
        if len(xs) > 10:
            rgba = rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    elif mode == "keep_bg":
        rgba = cv2.cvtColor(crop, cv2.COLOR_BGRA2RGBA)
        rgba[:, :, 3] = 255
    else:
        # auto_cutout on opaque background (padded flood-fill + GrabCut + padded hole-fill)
        bgr = crop[:, :, :3].copy()
        patch = max(4, min(20, cw // 10, ch // 10))
        corners = np.vstack([
            bgr[0:patch, 0:patch].reshape(-1, 3),
            bgr[0:patch, cw - patch:cw].reshape(-1, 3),
            bgr[ch - patch:ch, 0:patch].reshape(-1, 3),
            bgr[ch - patch:ch, cw - patch:cw].reshape(-1, 3),
        ])
        bg_bgr = np.median(corners, axis=0)
        diff = np.linalg.norm(bgr.astype(np.float32) - bg_bgr.astype(np.float32), axis=2)

        bg_cand = (diff < float(bg_tol)).astype(np.uint8)
        pad = 4
        bg_pad = cv2.copyMakeBorder(bg_cand, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=1)
        ff_mask = np.zeros((bg_pad.shape[0] + 2, bg_pad.shape[1] + 2), np.uint8)
        cv2.floodFill(bg_pad, ff_mask, (0, 0), 2)
        flood = bg_pad[pad:-pad, pad:-pad]

        fg_raw = (flood != 2).astype(np.uint8)
        fg_closed = cv2.morphologyEx(fg_raw, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg_closed, connectivity=8)

        if num_labels > 1:
            largest_label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            main_mask = (labels == largest_label).astype(np.uint8)
            # Padded interior hole fill
            inv_pad = cv2.copyMakeBorder((1 - main_mask).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=1)
            ff2 = np.zeros((inv_pad.shape[0] + 2, inv_pad.shape[1] + 2), np.uint8)
            cv2.floodFill(inv_pad, ff2, (0, 0), 2)
            solid_mask = (inv_pad[pad:-pad, pad:-pad] != 2).astype(np.uint8)

            # GrabCut refinement (safe fallback if mask covers entire image or is empty)
            try:
                gc_mask = np.where(solid_mask == 1, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)
                dilated = cv2.dilate(solid_mask, np.ones((13, 13), np.uint8))
                eroded = cv2.erode(solid_mask, np.ones((5, 5), np.uint8))
                gc_mask[dilated == 0] = cv2.GC_BGD
                gc_mask[eroded == 1] = cv2.GC_FGD
                if np.any(gc_mask == cv2.GC_FGD) and np.any(gc_mask == cv2.GC_BGD):
                    bgdModel = np.zeros((1, 65), np.float64)
                    fgdModel = np.zeros((1, 65), np.float64)
                    cv2.grabCut(bgr, gc_mask, None, bgdModel, fgdModel, 4, cv2.GC_INIT_WITH_MASK)
                    refined = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
                else:
                    refined = solid_mask
            except Exception:
                refined = solid_mask

            num_l2, l2, s2, _ = cv2.connectedComponentsWithStats(refined, connectivity=8)
            if num_l2 > 1:
                best2 = 1 + int(np.argmax(s2[1:, cv2.CC_STAT_AREA]))
                final_bin = (l2 == best2).astype(np.uint8)
            else:
                final_bin = solid_mask

            inv2_pad = cv2.copyMakeBorder((1 - final_bin).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=1)
            ff3 = np.zeros((inv2_pad.shape[0] + 2, inv2_pad.shape[1] + 2), np.uint8)
            cv2.floodFill(inv2_pad, ff3, (0, 0), 2)
            final_mask = np.where(inv2_pad[pad:-pad, pad:-pad] == 2, 0, 255).astype(np.uint8)
        else:
            final_mask = np.full((ch, cw), 255, dtype=np.uint8)

        alpha = cv2.GaussianBlur(final_mask, (3, 3), 0.7)
        alpha = np.clip((alpha.astype(np.float32) - 40.0) * (255.0 / 200.0), 0, 255).astype(np.uint8)

        ys, xs = np.where(alpha > 20)
        if len(xs) > 10:
            sub_bgr = bgr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            sub_a = alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        else:
            sub_bgr = bgr
            sub_a = np.full((ch, cw), 255, dtype=np.uint8)

        rgba = cv2.cvtColor(sub_bgr, cv2.COLOR_BGR2RGBA)
        rgba[:, :, 3] = sub_a

    os.makedirs(out_dir, exist_ok=True)
    cutout_path = os.path.join(out_dir, out_cutout_name)
    os.makedirs(os.path.dirname(cutout_path), exist_ok=True)
    Image.fromarray(rgba).save(cutout_path, format="PNG")

    # Composite centered on 1024x1024 pure chroma green (#00FF00)
    sh, sw = rgba.shape[:2]
    max_w = int(canvas_size * 0.72)
    max_h = int(canvas_size * max(0.25, min(0.85, float(height_ratio))))
    scale = min(max_h / max(1, sh), max_w / max(1, sw))
    nw = max(1, int(round(sw * scale)))
    nh = max(1, int(round(sh * scale)))
    pil_char = Image.fromarray(rgba).resize((nw, nh), Image.Resampling.LANCZOS)

    green_bg = Image.new("RGBA", (canvas_size, canvas_size), (0, 255, 0, 255))
    px = (canvas_size - nw) // 2
    py = max(16, int(canvas_size * float(foot_y_ratio)) - nh)
    green_bg.alpha_composite(pil_char, (px, py))

    green_path = os.path.join(out_dir, out_green_name)
    os.makedirs(os.path.dirname(green_path), exist_ok=True)
    green_bg.convert("RGB").save(green_path, format="PNG")
    return {
        "cutoutPath": cutout_path,
        "greenPath": green_path,
        "greenRel": out_green_name.replace("\\", "/"),
        "cutoutSize": [sw, sh],
        "placedSize": [nw, nh],
    }


# ---------------------------------------------------------------------------
# Step 2: Dreamina CLI Bridge (Safe, optional for teammates without CLI)
# ---------------------------------------------------------------------------
def _find_dreamina_exe():
    found = shutil.which("dreamina-canvas")
    if found:
        return found
    for cand in [
        r"D:\Antigravity\bin\dreamina-canvas.exe",
        os.path.join(BASE_DIR, "dreamina-canvas.exe"),
    ]:
        if os.path.exists(cand):
            return cand
    return None


def _run_dreamina(args, timeout=180):
    exe = _find_dreamina_exe()
    if not exe:
        return -1, None, "未检测到 dreamina-canvas CLI（同学可直接使用“导出绿幕+复制提示词”并拖入 MP4）"
    cmd = [exe] + args
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        parsed = None
        for blob in (stdout, stderr):
            if "{" in blob:
                try:
                    parsed = json.loads(blob[blob.index("{"):])
                    break
                except Exception:
                    pass
        return proc.returncode, parsed, (stderr or stdout)
    except subprocess.TimeoutExpired:
        return -2, None, "命令执行超时，请稍后刷新查看进度"
    except Exception as e:
        return -3, None, str(e)


def find_local_frameronin_dir():
    """Locate local FrameRonin installation across standard paths (strictly local-only)."""
    candidates = []
    env_dir = os.environ.get("FRAMERONIN_DIR", "").strip()
    if env_dir:
        candidates.append(os.path.abspath(os.path.expanduser(env_dir)))
    candidates.extend([
        os.path.join(BASE_DIR, "frameronin"),
        os.path.abspath(os.path.join(BASE_DIR, "..", "..", "..", "FrameRonin")),
    ])
    if os.name == "nt" and os.path.isdir("D:\\"):
        candidates.append(r"D:\Antigravity\FrameRonin")
    candidates.append(os.path.expanduser("~/FrameRonin"))

    for c in candidates:
        if os.path.isfile(os.path.join(c, "frontend", "package.json")):
            return os.path.abspath(c), os.path.abspath(c)

    if env_dir:
        default_dir = os.path.abspath(os.path.expanduser(env_dir))
    elif os.name == "nt" and os.path.isdir("D:\\"):
        default_dir = r"D:\Antigravity\FrameRonin"
    else:
        default_dir = os.path.join(BASE_DIR, "frameronin")
    return None, default_dir


def _is_local_frameronin_online(port=5173):
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def get_environment_status():
    """Inspect local Dreamina CLI & local-only FrameRonin availability for UI status pills."""
    exe = _find_dreamina_exe()
    dreamina_info = {
        "installed": bool(exe),
        "loggedIn": False,
        "accountName": "",
        "credits": None,
        "isVip": False,
        "canvasId": "",
        "canvasName": "",
        "canvasUrl": "",
        "defaultModel": "seedance_pro_fast",
        "message": "",
    }
    if exe:
        rc, acc, raw = _run_dreamina(["auth", "account", "--format", "json"], timeout=15)
        if rc == 0 and isinstance(acc, dict) and acc.get("ok"):
            d = acc.get("data") or {}
            user = d.get("account") or d.get("user") or d
            dreamina_info["loggedIn"] = True
            dreamina_info["accountName"] = (
                d.get("displayName") or user.get("displayName") or user.get("nickname")
                or user.get("name") or user.get("userName") or "已登录"
            )
            dreamina_info["isVip"] = bool(user.get("isVip") or d.get("isVip"))
            credits = d.get("availableCredits") or d.get("credits") or d.get("credit") or user.get("credits")
            if isinstance(credits, dict):
                dreamina_info["credits"] = credits.get("available") or credits.get("total") or credits.get("balance")
            elif credits is not None:
                dreamina_info["credits"] = str(credits)
            dreamina_info["defaultModel"] = "seedance_2.5" if dreamina_info["isVip"] else "seedance_pro_fast"

            rc2, cv_res, _ = _run_dreamina(["canvas", "current", "--format", "json"], timeout=15)
            if rc2 == 0 and isinstance(cv_res, dict) and cv_res.get("ok"):
                cc = (cv_res.get("data") or {}).get("currentCanvas")
                if isinstance(cc, dict):
                    cv = cc.get("canvas") or cc
                    dreamina_info["canvasId"] = cv.get("projectId") or cv.get("id") or ""
                    dreamina_info["canvasName"] = cv.get("name") or cv.get("title") or ""
                    dreamina_info["canvasUrl"] = cv.get("webUrl") or ""
        else:
            dreamina_info["message"] = "已安装即梦 CLI，尚未登录授权"
    else:
        dreamina_info["message"] = "未安装即梦 CLI（可使用通用手动模式：导出绿幕+提示词，再拖入 MP4）"

    # Check strictly local FrameRonin server (127.0.0.1:5173) and local folder
    found_fr, default_fr = find_local_frameronin_dir()
    fr_online = _is_local_frameronin_online(5173)
    node_modules_ok = bool(found_fr and os.path.isdir(os.path.join(found_fr, "frontend", "node_modules")))

    return {
        "dreamina": dreamina_info,
        "frameRonin": {
            "localOnly": True,
            "localDir": found_fr or default_fr,
            "localDirExists": bool(found_fr),
            "nodeModulesInstalled": node_modules_ok,
            "localOnline": fr_online,
            "localUrl": "http://127.0.0.1:5173/",
            "hasGit": bool(shutil.which("git")),
            "hasNode": bool(shutil.which("node")),
            "hasNpm": bool(shutil.which("npm")),
        },
        "ffmpeg": bool(shutil.which("ffmpeg")),
    }


def start_local_frameronin():
    """Start local-only FrameRonin dev server on 127.0.0.1:5173. Never falls back to any online URL."""
    local_url = "http://127.0.0.1:5173/"
    if _is_local_frameronin_online(5173):
        return {"ok": True, "url": local_url, "message": "本地 FrameRonin 已在线"}

    has_npm = bool(shutil.which("npm"))
    has_git = bool(shutil.which("git"))
    found_fr, default_fr = find_local_frameronin_dir()

    if not has_npm:
        return {
            "ok": False,
            "url": None,
            "localDir": found_fr or default_fr,
            "missingNode": True,
            "missingGit": not has_git,
            "message": "本机未检测到 Node.js / npm。FrameRonin 仅支持本地运行，请先安装 Node.js 18+ LTS 后再运行 `python scripts/setup_env.py --install-frameronin`。",
        }

    if not found_fr:
        return {
            "ok": False,
            "url": None,
            "localDir": default_fr,
            "missingNode": False,
            "missingGit": not has_git,
            "message": "未检测到本地 FrameRonin。请先运行 `python scripts/setup_env.py --install-frameronin` 完成本地部署（仅支持本地版）。",
        }

    local_fr = os.path.join(found_fr, "frontend")
    if not os.path.isdir(os.path.join(local_fr, "node_modules")):
        return {
            "ok": False,
            "url": None,
            "localDir": found_fr,
            "missingNode": False,
            "missingGit": not has_git,
            "message": f"本地 FrameRonin 目录 ({found_fr}) 尚未安装前端依赖，请先运行 `python scripts/setup_env.py --install-frameronin`。",
        }

    try:
        if os.name == "nt":
            cmd = ["cmd", "/c", "npm", "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1"]
            popen_kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS}
        else:
            cmd = [shutil.which("npm"), "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1"]
            popen_kwargs = {"start_new_session": True}
        subprocess.Popen(
            cmd,
            cwd=local_fr,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **popen_kwargs,
        )
        deadline = time.time() + 12.0
        while time.time() < deadline:
            if _is_local_frameronin_online(5173):
                return {"ok": True, "url": local_url, "localDir": found_fr, "message": "本地 FrameRonin 已启动"}
            time.sleep(0.4)
        return {"ok": True, "url": local_url, "localDir": found_fr, "message": "本地 FrameRonin 正在后台启动，如页面尚未加载请稍等 2 秒刷新"}
    except Exception as e:
        return {"ok": False, "url": None, "localDir": found_fr, "message": f"本地 FrameRonin 启动失败：{e}"}


def start_dreamina_video_job(task_id, prompt, model="seedance_pro_fast", duration=5,
                             ratio="1:1", resolution="720P", video_mode="auto", credit_ceiling=None):
    """
    Submit (or confirm-resume) a Dreamina video generation job for task_id.
    Supports 1 reference image (first_last_frame), 2 images (first_last_frame or m2v),
    and 3+ multi-reference images (m2v).
    Never auto-bypasses credit confirmation: exit code 10 returns needs_credit_confirm.
    """
    state = load_state()
    task = find_task(state, task_id)
    if not task:
        return {"ok": False, "error": "任务不存在"}
    tdir = get_task_dir(task_id)
    samples = ensure_task_samples(task)
    # Collect selected reference images (prefer prepared green screen; fallback to raw sample image)
    ref_files = []
    for s in samples:
        if not s.get("useForVideo", True):
            continue
        rel = s.get("greenFile") or s.get("file")
        if rel:
            abs_p = os.path.join(tdir, rel)
            if os.path.exists(abs_p):
                ref_files.append((s["id"], s.get("origName") or s["id"], abs_p, s.get("role") or "appearance"))
    if not ref_files:
        legacy_green = os.path.join(tdir, "green_1024.png")
        if os.path.exists(legacy_green):
            ref_files.append(("legacy", "green_1024.png", legacy_green, "appearance"))
    if not ref_files:
        return {"ok": False, "error": "请先在第 1 步上传至少 1 张样图并生成绿幕底图"}

    # Determine Dreamina mode cleanly: ONLY treat 2 images as first_last_frame when explicitly requested!
    n_refs = len(ref_files)
    roles = [r[3] for r in ref_files]
    is_explicit_flf = (n_refs == 2 and roles[0] == "first_frame" and roles[1] == "last_frame")
    if video_mode == "m2v":
        actual_mode = "m2v"
    elif video_mode == "first_last_frame":
        actual_mode = "first_last_frame"
        ref_files = ref_files[:2]
    else:
        # auto: 1 image -> first_last_frame; 2 images explicitly marked 首帧+尾帧 -> first_last_frame; else -> m2v!
        actual_mode = "first_last_frame" if (n_refs == 1 or is_explicit_flf) else "m2v"

    if model == "seedance_pro_fast" and (actual_mode == "m2v" or len(ref_files) > 1):
        return {
            "ok": False,
            "error": (
                f"当前勾选了 {len(ref_files)} 张参考图，而「Seedance 1.0 Fast（非会员可用）」仅支持 1 张图。"
                "请取消勾选多余图片只保留 1 张（或点「只留第1张」）；若你有即梦 VIP 会员，也可切到 Seedance 2.0 mini / 2.5 进行多图参考。"
            ),
        }

    # Normalize resolution casing per model family (seedance/vidu expect lowercase 720p/1080p; wan expects 720P/1080P)
    res_norm = resolution.lower() if (model.startswith("seedance_") or "vidu" in model) else resolution.upper()

    env = get_environment_status()["dreamina"]
    if not env["installed"]:
        return {"ok": False, "error": "本机未安装 dreamina-canvas CLI，请使用“导出绿幕 + 手动上传 MP4”通道"}
    if not env["loggedIn"]:
        return {"ok": False, "error": "即梦 CLI 尚未登录，请先在终端运行 dreamina-canvas auth login"}

    dm = task.get("dreamina") or {}
    project_id = dm.get("projectId") or env.get("canvasId") or ""
    canvas_url = dm.get("canvasUrl") or env.get("canvasUrl") or ""

    if not project_id:
        rc, res, raw = _run_dreamina(["canvas", "create", "精灵表工作台画布", "--use", "--non-interactive", "--format", "json"], timeout=30)
        if rc != 0 or not isinstance(res, dict) or not res.get("ok"):
            return {"ok": False, "error": f"自动创建即梦画布失败：{raw[:300]}"}
        proj = (res.get("data") or {}).get("project") or {}
        project_id = proj.get("projectId") or ""
        canvas_url = proj.get("webUrl") or ""

    # Case A: User is confirming an existing paused credit-gated node (reuse nodeId + submitId!)
    if credit_ceiling is not None and dm.get("pendingNodeId") and dm.get("pendingSubmitId"):
        node_id = dm["pendingNodeId"]
        submit_id = dm["pendingSubmitId"]
        rc, res, raw = _run_dreamina([
            "node", "run", node_id,
            "--project-id", project_id,
            "--submit-id", submit_id,
            "--credit-ceiling", str(int(credit_ceiling)),
            "--non-interactive", "--format", "json",
        ], timeout=60)
    else:
        # Step 1: Upload all selected reference images (cache by file path + mtime)
        uploaded_cache = dm.get("uploadedNodes") or {}
        node_ids = []
        for sid, orig_name, abs_p, _role in ref_files:
            mtime = os.path.getmtime(abs_p)
            cache_key = f"{project_id}|{abs_p}|{mtime}"
            img_node_id = uploaded_cache.get(cache_key)
            if not img_node_id:
                rc_u, res_u, raw_u = _run_dreamina([
                    "resource", "upload",
                    "--file", abs_p,
                    "--project-id", project_id,
                    "--type", "image",
                    "--import-kind", "local_upload",
                    "--name", f"{task['code']}_{sid}.png",
                    "--non-interactive", "--format", "json",
                ], timeout=60)
                if rc_u != 0 or not isinstance(res_u, dict) or not res_u.get("ok"):
                    return {"ok": False, "error": f"上传参考图「{orig_name}」失败：{raw_u[:300]}"}
                res_obj = (res_u.get("data") or {}).get("resource") or (res_u.get("data") or {})
                res_id = res_obj.get("resourceId") or res_obj.get("id")
                if not res_id:
                    return {"ok": False, "error": f"上传未返回 resourceId：{raw_u[:300]}"}

                rc_n, res_n, raw_n = _run_dreamina([
                    "node", "create", "image",
                    "--project-id", project_id,
                    "--resource-id", res_id,
                    "--import-kind", "local_upload",
                    "--title", f"{task['name']}_参考图_{sid}",
                    "--non-interactive", "--format", "json",
                ], timeout=60)
                if rc_n != 0 or not isinstance(res_n, dict) or not res_n.get("ok"):
                    return {"ok": False, "error": f"创建画布图片节点失败：{raw_n[:300]}"}
                node_obj = (res_n.get("data") or {}).get("node") or (res_n.get("data") or {})
                img_node_id = node_obj.get("nodeId") or node_obj.get("id")
                uploaded_cache[cache_key] = img_node_id
            node_ids.append(img_node_id)
        dm["uploadedNodes"] = uploaded_cache

        # Step 2: Create video node & run (map human-friendly 图1/图2/图3 in prompt to real {{node:...}} tags!)
        full_prompt = prompt.strip() or task["prompt"]
        if node_ids and "{{node:" not in full_prompt:
            replaced_any = False
            for idx_n, nid in enumerate(node_ids, 1):
                tag = f"{{{{node:{nid}}}}}"
                pat = rf"(?:【)?图\s*{idx_n}(?:\([^)）】]*\))?(?:】)?"
                new_prompt, cnt = re.subn(pat, tag, full_prompt)
                if cnt > 0:
                    full_prompt = new_prompt
                    replaced_any = True
            if not replaced_any:
                if len(node_ids) == 1:
                    full_prompt = f"以 {{{{node:{node_ids[0]}}}}} 为参考，{full_prompt}"
                elif actual_mode == "first_last_frame" and len(node_ids) == 2:
                    full_prompt = f"以 {{{{node:{node_ids[0]}}}}} 为首帧、以 {{{{node:{node_ids[1]}}}}} 为尾帧，{full_prompt}"
                else:
                    refs_txt = "、".join(f"{{{{node:{nid}}}}}" for nid in node_ids)
                    full_prompt = f"综合参考 {refs_txt}，{full_prompt}"

        args = [
            "node", "create", "video",
            "--project-id", project_id,
            "--mode", actual_mode,
            "--model", model,
            "--ratio", ratio,
            "--resolution", res_norm,
            "--duration", str(int(duration)),
            "--prompt", full_prompt,
            "--title", f"{task['name']}_{task['action']}",
            "--run", "--non-interactive", "--format", "json",
        ]
        for nid in node_ids:
            args.extend(["--ref", f"node:{nid}"])
        if credit_ceiling is not None:
            args.extend(["--credit-ceiling", str(int(credit_ceiling))])
        rc, res, raw = _run_dreamina(args, timeout=60)

    # Handle credit confirmation gate (exit code 10)
    if rc == 10 and isinstance(res, dict):
        cc = res.get("creditConfirmation") or {}
        pdata = res.get("partialData") or {}
        items = pdata.get("items") or []
        pnode = (items[0].get("nodeId") if items else None) or (pdata.get("node") or {}).get("nodeId") or dm.get("pendingNodeId")
        psub = (items[0].get("submitId") if items else None) or (pdata.get("submission") or {}).get("submitId") or dm.get("pendingSubmitId")
        ceiling = cc.get("minimumCreditCeiling")
        dm.update({
            "projectId": project_id,
            "canvasUrl": canvas_url,
            "pendingNodeId": pnode,
            "pendingSubmitId": psub,
            "quotedCeiling": ceiling,
        })
        task["dreamina"] = dm
        task["prompt"] = prompt.strip() or task["prompt"]
        save_state(state)
        return {
            "ok": True,
            "status": "needs_credit_confirm",
            "minimumCreditCeiling": ceiling,
            "nodeId": pnode,
            "submitId": psub,
            "canvasUrl": canvas_url,
            "message": f"本次视频生成最多消耗约 {ceiling} 积分，请确认是否继续提交。",
        }

    if rc != 0 or not isinstance(res, dict) or not res.get("ok"):
        err_msg = ""
        if isinstance(res, dict):
            err_obj = res.get("error") or {}
            reason = res.get("reason") or err_obj.get("reason") or ""
            diags = res.get("diagnostics") or err_obj.get("diagnostics") or []
            diag_txt = "；".join(d.get("detail", "") for d in diags if isinstance(d, dict))
            if reason == "generation_vip_required" or "requires VIP" in diag_txt:
                err_msg = (
                    "所选视频模型或清晰度需要「即梦 VIP 会员」，当前账号为非会员。"
                    "① 免费/非会员直接生成：请把模型改选为「Seedance 1.0 Fast（720p）」并只勾选 1 张核心绿幕图；"
                    "② 多图参考不花会员费：点「导出绿幕底图 + 复制提示词」去 Google Flow / 网页端生成后把 MP4 拖进下方即可！"
                )
            else:
                err_msg = diag_txt or err_obj.get("message") or raw[:300]
        else:
            err_msg = raw[:300]
        return {"ok": False, "error": f"即梦提交未成功：{err_msg}"}

    # Accepted! Grab submitId and spawn background waiter thread
    data = res.get("data") or {}
    sub_obj = data.get("submission") or {}
    submit_id = sub_obj.get("submitId") or data.get("submitId") or dm.get("pendingSubmitId")
    video_node_id = (data.get("node") or {}).get("nodeId") or dm.get("pendingNodeId")

    dm.update({
        "projectId": project_id,
        "canvasUrl": canvas_url,
        "videoNodeId": video_node_id,
        "submitId": submit_id,
        "pendingNodeId": None,
        "pendingSubmitId": None,
    })
    task["dreamina"] = dm
    task["prompt"] = prompt.strip() or task["prompt"]
    save_state(state)

    with _JOBS_LOCK:
        _ACTIVE_JOBS[task_id] = {
            "status": "running",
            "stage": "任务已提交即梦，正在云端生成视频（通常 30–90 秒）...",
            "submitId": submit_id,
            "projectId": project_id,
            "canvasUrl": canvas_url,
            "startedAt": time.time(),
            "error": None,
        }

    th = threading.Thread(
        target=_wait_and_download_video_worker,
        args=(task_id, project_id, submit_id),
        daemon=True,
    )
    th.start()
    return {
        "ok": True,
        "status": "running",
        "submitId": submit_id,
        "canvasUrl": canvas_url,
        "message": "任务已成功提交即梦，正在等待视频生成完成...",
    }


def _extract_resource_id_from_wait(res):
    """Robustly locate video resourceId from Dreamina operation wait JSON."""
    if not isinstance(res, dict):
        return None
    data = res.get("data") or {}
    # Direct candidates
    for key in ("resourceId", "selectedResourceId"):
        if data.get(key):
            return data[key]
    for container_key in ("outputs", "resources", "artifacts", "items"):
        arr = data.get(container_key)
        if isinstance(arr, list):
            for it in arr:
                if isinstance(it, dict):
                    rid = it.get("resourceId") or it.get("id")
                    if rid:
                        return rid
    op = data.get("operation") or {}
    for container_key in ("outputs", "resources", "artifacts", "items"):
        arr = op.get(container_key)
        if isinstance(arr, list):
            for it in arr:
                if isinstance(it, dict):
                    rid = it.get("resourceId") or it.get("id")
                    if rid:
                        return rid
    if op.get("resourceId"):
        return op["resourceId"]
    # Deep regex fallback for UUID next to resourceId
    s = json.dumps(data, ensure_ascii=False)
    m = re.search(r'"resourceId"\s*:\s*"([0-9a-fA-F\-]{16,})"', s)
    return m.group(1) if m else None


def _wait_and_download_video_worker(task_id, project_id, submit_id):
    try:
        rc, res, raw = _run_dreamina([
            "operation", "wait", submit_id,
            "--project-id", project_id,
            "--timeout", "10m",
            "--format", "json",
        ], timeout=620)
        if rc != 0 or not isinstance(res, dict) or not res.get("ok"):
            with _JOBS_LOCK:
                _ACTIVE_JOBS[task_id]["status"] = "failed"
                _ACTIVE_JOBS[task_id]["error"] = f"视频生成未完成：{raw[:300]}"
            return

        rid = _extract_resource_id_from_wait(res)
        if not rid:
            with _JOBS_LOCK:
                _ACTIVE_JOBS[task_id]["status"] = "failed"
                _ACTIVE_JOBS[task_id]["error"] = "视频已生成，但未解析到资源 ID，请打开即梦画布手动下载 MP4 拖入。"
            return

        with _JOBS_LOCK:
            _ACTIVE_JOBS[task_id]["stage"] = "视频生成完毕，正在下载并拆解预览帧..."

        tdir = get_task_dir(task_id)
        mp4_path = os.path.join(tdir, "video_raw.mp4")
        rc_d, res_d, raw_d = _run_dreamina([
            "resource", "download", rid,
            "--project-id", project_id,
            "--output", mp4_path,
            "--format", "json",
        ], timeout=120)
        if rc_d != 0 or not os.path.exists(mp4_path):
            with _JOBS_LOCK:
                _ACTIVE_JOBS[task_id]["status"] = "failed"
                _ACTIVE_JOBS[task_id]["error"] = f"下载视频失败：{raw_d[:300]}"
            return

        meta = index_video_frames(task_id, mp4_path)
        state = load_state()
        task = find_task(state, task_id)
        if task:
            task["videoFile"] = "video_raw.mp4"
            task["videoMeta"] = meta
            task["videoConfirmed"] = False
            task["status"] = "video_ready"
            task["dreamina"]["videoResourceId"] = rid
            task["selectedFrames"] = meta.get("recommendedFrames", [])
            task["updatedAt"] = _now_str()
            save_state(state)

        with _JOBS_LOCK:
            _ACTIVE_JOBS[task_id]["status"] = "done"
            _ACTIVE_JOBS[task_id]["stage"] = "视频已就绪，请播放确认满意后进入抽帧！"
    except Exception as e:
        with _JOBS_LOCK:
            _ACTIVE_JOBS[task_id]["status"] = "failed"
            _ACTIVE_JOBS[task_id]["error"] = str(e)


def get_job_status(task_id):
    with _JOBS_LOCK:
        job = _ACTIVE_JOBS.get(task_id)
        if not job:
            return {"status": "idle"}
        out = dict(job)
        out["elapsed"] = int(time.time() - job.get("startedAt", time.time()))
        return out


# ---------------------------------------------------------------------------
# Step 3: Video Indexing, Smart Cycle Recommendation & Chroma-Key Sprite Packer
# ---------------------------------------------------------------------------
def _read_all_video_frames(mp4_path):
    cap = cv2.VideoCapture(mp4_path)
    if not cap.isOpened():
        raise ValueError("无法打开视频文件，请确认是有效的 MP4/WebM/MOV 视频")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames:
        raise ValueError("视频中未读取到有效画面帧")
    return frames, float(fps)


def _recommend_cycle_frames(frames, target_count=4):
    """
    Recommend evenly-spaced frames from the active steady-motion window
    (skipping the very first & last 12% startup/settle frames).
    """
    n = len(frames)
    target_count = max(1, min(target_count, n))
    if n <= target_count:
        return list(range(n))

    # Measure motion energy across frames to find the crispest active ~0.8s stride window
    small = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (64, 64)) for f in frames]
    diffs = [0.0] + [float(np.mean(np.abs(small[i].astype(np.float32) - small[i - 1].astype(np.float32)))) for i in range(1, n)]

    start_lo = max(0, int(n * 0.14))
    end_hi = max(start_lo + target_count, int(n * 0.72))
    # Typical 1 stride cycle in a 24fps 5s video is ~16-24 frames
    span = min(end_hi - start_lo, max(target_count * 4, int(n * 0.22)))
    best_start = start_lo
    best_energy = -1.0
    for s in range(start_lo, max(start_lo + 1, end_hi - span + 1)):
        e = sum(diffs[s:s + span])
        if e > best_energy:
            best_energy = e
            best_start = s

    # Pick evenly spaced indices in [best_start, best_start + span - 1]
    if target_count == 1:
        return [best_start]
    picks = [int(round(best_start + k * (span - 1) / (target_count - 1))) for k in range(target_count)]
    # Ensure strictly unique & in bounds
    seen = []
    for p in picks:
        p = max(0, min(n - 1, p))
        while p in seen and p + 1 < n:
            p += 1
        if p not in seen:
            seen.append(p)
    return seen


def index_video_frames(task_id, mp4_path):
    """Extract lightweight filmstrip thumbnails so user can scrub & pick ANY frame visually."""
    tdir = get_task_dir(task_id)
    thumbs_dir = os.path.join(tdir, "thumbs")
    if os.path.exists(thumbs_dir):
        shutil.rmtree(thumbs_dir, ignore_errors=True)
    os.makedirs(thumbs_dir, exist_ok=True)

    frames, fps = _read_all_video_frames(mp4_path)
    total = len(frames)
    h, w = frames[0].shape[:2]

    # Cap filmstrip to at most 90 thumbnails for instant browser rendering (map index accurately)
    step = max(1, int(np.ceil(total / 90.0)))
    indexed = []
    for idx in range(0, total, step):
        f = frames[idx]
        th = 112
        tw = max(1, int(round(w * (th / float(h)))))
        small = cv2.resize(f, (tw, th), interpolation=cv2.INTER_AREA)
        fname = f"f_{idx:04d}.jpg"
        ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if ok:
            buf.tofile(os.path.join(thumbs_dir, fname))
        indexed.append({"index": idx, "file": fname, "timeSec": round(idx / max(1.0, fps), 2)})

    state = load_state()
    task = find_task(state, task_id)
    target_cnt = (task.get("targetFrames", 4) if task else 4)
    rec_raw = _recommend_cycle_frames(frames, target_cnt)
    # Snap recommended indices onto available filmstrip thumbnails so UI highlights match 1-to-1
    avail = [it["index"] for it in indexed]
    snapped = []
    for r in rec_raw:
        nearest = min(avail, key=lambda a: abs(a - r))
        if nearest not in snapped:
            snapped.append(nearest)
    while len(snapped) < min(target_cnt, len(avail)):
        for a in avail:
            if a not in snapped:
                snapped.append(a)
                break
    snapped.sort()

    return {
        "width": w,
        "height": h,
        "fps": round(fps, 2),
        "totalFrames": total,
        "durationSec": round(total / max(1.0, fps), 2),
        "step": step,
        "thumbs": indexed,
        "recommendedFrames": snapped,
    }


def chroma_key_frame(bgr, green_tolerance=56.0, remove_watermark=True, despill=True, flip_h=False):
    """
    Studio-grade chroma-green keying + neutral-preserving despill + optional watermark removal.
    Zero purple cast on silver/white, zero green halo on dark ink outlines.
    """
    work = bgr.copy()
    h, w = work.shape[:2]

    if remove_watermark:
        # Mask bottom-right AI watermark zone with pure green so it keys out cleanly
        work[int(h * 0.87):h, int(w * 0.70):w] = (0, 255, 0)

    b = work[:, :, 0].astype(np.float32)
    g = work[:, :, 1].astype(np.float32)
    r = work[:, :, 2].astype(np.float32)

    max_rb = np.maximum(r, b)
    g_excess = g - max_rb

    hsv = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)
    hue = hsv[:, :, 0].astype(np.float32)
    sat = hsv[:, :, 1].astype(np.float32)

    in_green_hue = (hue >= 32) & (hue <= 90) & (sat > 42)
    high_t = max(24.0, float(green_tolerance))
    low_t = max(8.0, high_t * 0.25)

    green_prob = np.clip((g_excess - low_t) / max(1.0, (high_t - low_t)), 0.0, 1.0)
    green_prob = np.where(in_green_hue, green_prob, 0.0)
    alpha = 1.0 - green_prob

    # Keep primary foreground components (drop tiny isolated stray speckles/watermarks)
    fg_bin = (alpha > 0.35).astype(np.uint8)
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    num_l, labels, stats, _ = cv2.connectedComponentsWithStats(fg_bin, connectivity=8)
    if num_l > 1:
        areas = stats[1:, cv2.CC_STAT_AREA]
        max_area = int(areas.max())
        keep = np.zeros_like(fg_bin)
        # Keep main body + any sizeable secondary part (e.g. detached floating weapon/orb >= 4% of main area)
        for lbl in range(1, num_l):
            if stats[lbl, cv2.CC_STAT_AREA] >= max(80, int(max_area * 0.035)):
                keep[labels == lbl] = 1
        keep = cv2.dilate(keep, np.ones((5, 5), np.uint8))
        alpha = alpha * keep

    alpha = np.clip((alpha - 0.12) / 0.80, 0.0, 1.0)

    if despill:
        neutral_cap = (r + b) * 0.5 + 1.0
        excess_mask = (g > max_rb) & (in_green_hue | (alpha < 0.99))
        despill_g = np.where(excess_mask, np.minimum(g, neutral_cap), g)
        silver_spill = (g > max_rb + 4.0) & (max_rb > 130.0)
        avg_rb = (r + b) * 0.5
        r_out = np.where(silver_spill, avg_rb, r)
        g_out = np.where(silver_spill, avg_rb, despill_g)
        b_out = np.where(silver_spill, avg_rb, b)
        edge_zone = (alpha > 0.02) & (alpha < 0.80)
        r_out = np.where(edge_zone, r_out * 0.84, r_out)
        g_out = np.where(edge_zone, g_out * 0.84, g_out)
        b_out = np.where(edge_zone, b_out * 0.84, b_out)
    else:
        r_out, g_out, b_out = r, g, b

    rgba = np.dstack([
        np.clip(r_out, 0, 255).astype(np.uint8),
        np.clip(g_out, 0, 255).astype(np.uint8),
        np.clip(b_out, 0, 255).astype(np.uint8),
        np.clip(alpha * 255.0, 0, 255).astype(np.uint8),
    ])
    if flip_h:
        rgba = np.ascontiguousarray(rgba[:, ::-1, :])
    return rgba


def _align_cells_from_keyed(keyed_list, cell_size=160, foot_baseline=0.92, usable_ratio=0.84):
    """Lock unified scale, torso horizontal centroid, and foot baseline across ALL frames."""
    bboxes, centers_x, foot_ys = [], [], []
    for rgba in keyed_list:
        a = rgba[:, :, 3]
        ys, xs = np.where(a > 40)
        if len(xs) < 5:
            h, w = a.shape
            bboxes.append((0, 0, w - 1, h - 1))
            centers_x.append(w // 2)
            foot_ys.append(h - 1)
            continue
        bboxes.append((int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())))
        y_cut = int(ys.min()) + int((int(ys.max()) - int(ys.min())) * 0.65)
        upper = ys <= y_cut
        cx = int(np.median(xs[upper])) if np.any(upper) else int(np.median(xs))
        centers_x.append(cx)
        foot_ys.append(int(ys.max()))

    max_left = max(cx - bb[0] for cx, bb in zip(centers_x, bboxes))
    max_right = max(bb[2] - cx for cx, bb in zip(centers_x, bboxes))
    max_up = max(fy - bb[1] for fy, bb in zip(foot_ys, bboxes))
    max_span_w = max(1, max(max_left, max_right) * 2)
    max_span_h = max(1, max_up)

    usable = cell_size * max(0.45, min(0.96, float(usable_ratio)))
    scale = min(usable / max_span_w, usable / max_span_h)
    foot_anchor_y = int(round(cell_size * max(0.55, min(0.98, float(foot_baseline)))))
    center_x = cell_size // 2

    cells = []
    for rgba, cx, fy, bb in zip(keyed_list, centers_x, foot_ys, bboxes):
        sub = rgba[bb[1]:bb[3] + 1, bb[0]:bb[2] + 1]
        sh, sw = sub.shape[:2]
        nw = max(1, int(round(sw * scale)))
        nh = max(1, int(round(sh * scale)))
        pil_sub = Image.fromarray(sub).resize((nw, nh), Image.Resampling.LANCZOS)
        rel_cx = (cx - bb[0]) * scale
        rel_fy = (fy - bb[1]) * scale
        px = int(round(center_x - rel_cx))
        py = int(round(foot_anchor_y - rel_fy))
        cell = Image.new("RGBA", (cell_size, cell_size), (0, 0, 0, 0))
        cell.alpha_composite(pil_sub, (px, py))
        cells.append(cell)
    return cells


def _build_qa_board(cells, cell_size, foot_baseline, out_path):
    """Build 3-row QA verification image: Dark bg / Light bg / 64px real size + 64px pure silhouette."""
    n = len(cells)
    disp = min(160, max(96, cell_size))
    row_w = max(560, 40 + n * disp)
    row_h = disp + 24
    board_h = row_h * 2 + 108
    board = Image.new("RGB", (row_w, board_h), (245, 242, 235))
    draw = ImageDraw.Draw(board)

    # Row 1: Dark paper (#22211F) + red foot baseline
    y1 = 14
    draw.rectangle([20, y1, 20 + n * disp, y1 + disp], fill=(34, 33, 31))
    for k, c in enumerate(cells):
        cr = c.resize((disp, disp), Image.Resampling.LANCZOS) if c.size[0] != disp else c
        bg = Image.new("RGBA", (disp, disp), (34, 33, 31, 255))
        bg.alpha_composite(cr)
        board.paste(bg.convert("RGB"), (20 + k * disp, y1))
    fy1 = y1 + int(disp * foot_baseline)
    draw.line([20, fy1, 20 + n * disp, fy1], fill=(184, 59, 40), width=1)

    # Row 2: Light paper (#F3EFE6) + red foot baseline
    y2 = y1 + disp + 14
    draw.rectangle([20, y2, 20 + n * disp, y2 + disp], fill=(243, 239, 230))
    for k, c in enumerate(cells):
        cr = c.resize((disp, disp), Image.Resampling.LANCZOS) if c.size[0] != disp else c
        bg = Image.new("RGBA", (disp, disp), (243, 239, 230, 255))
        bg.alpha_composite(cr)
        board.paste(bg.convert("RGB"), (20 + k * disp, y2))
    fy2 = y2 + int(disp * foot_baseline)
    draw.line([20, fy2, 20 + n * disp, fy2], fill=(184, 59, 40), width=1)

    # Row 3: 64px real-size dark, light, and pure black silhouette
    y3 = y2 + disp + 16
    sample_cells = cells[:min(4, n)]
    # Dark 64px
    dark_w = max(140, 16 + len(sample_cells) * 68)
    draw.rectangle([20, y3, 20 + dark_w, y3 + 80], fill=(34, 33, 31))
    for k, c in enumerate(sample_cells):
        c64 = c.resize((64, 64), Image.Resampling.LANCZOS)
        b1 = Image.new("RGBA", (64, 64), (34, 33, 31, 255))
        b1.alpha_composite(c64)
        board.paste(b1.convert("RGB"), (28 + k * 68, y3 + 8))

    # Light 64px (first 2 frames)
    lx = 28 + dark_w
    draw.rectangle([lx, y3, lx + 148, y3 + 80], fill=(243, 239, 230))
    for k, c in enumerate(sample_cells[:2]):
        c64 = c.resize((64, 64), Image.Resampling.LANCZOS)
        b2 = Image.new("RGBA", (64, 64), (243, 239, 230, 255))
        b2.alpha_composite(c64)
        board.paste(b2.convert("RGB"), (lx + 10 + k * 68, y3 + 8))

    # Pure black silhouette 64px (first 2 frames)
    sx = lx + 156
    if sx + 148 <= row_w:
        draw.rectangle([sx, y3, sx + 148, y3 + 80], fill=(255, 255, 255))
        for k, c in enumerate(sample_cells[:2]):
            c64 = c.resize((64, 64), Image.Resampling.LANCZOS)
            arr = np.array(c64)
            sil = np.zeros_like(arr)
            sil[:, :, 3] = arr[:, :, 3]
            b3 = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
            b3.alpha_composite(Image.fromarray(sil))
            board.paste(b3.convert("RGB"), (sx + 10 + k * 68, y3 + 8))

    board.save(out_path, format="PNG")


def _save_gif(cells, fps, out_path):
    dur = max(30, int(round(1000.0 / max(1, fps))))
    gif_frames = []
    for c in cells:
        bg = Image.new("RGBA", c.size, (34, 33, 31, 255))
        bg.alpha_composite(c)
        gif_frames.append(bg.convert("P", palette=Image.Palette.ADAPTIVE))
    gif_frames[0].save(
        out_path,
        save_all=True,
        append_images=gif_frames[1:],
        duration=dur,
        loop=0,
    )


def build_sprite_sheet_bundle(task_id, frame_indices, settings=None, preview_only=False):
    """
    Key selected video frames, align foot baseline & torso center, and pack into:
      - preview sheet (fast) OR full delivery bundle (sheet + aligned singles + GIF + QA board + spec.txt).
    """
    state = load_state()
    task = find_task(state, task_id)
    if not task:
        raise ValueError("任务不存在")
    tdir = get_task_dir(task_id)
    mp4_path = os.path.join(tdir, task.get("videoFile") or "video_raw.mp4")
    if not os.path.exists(mp4_path):
        raise ValueError("尚未上传或生成视频文件")
    if not frame_indices:
        raise ValueError("请至少勾选 1 帧视频画面")

    cfg = dict(task.get("extractSettings") or {})
    if settings:
        cfg.update(settings)
    cell_size = int(max(32, min(512, cfg.get("cellSize", task.get("cellSize", 160)))))
    fps = int(max(1, min(30, cfg.get("fps", task.get("fps", 10)))))
    foot_baseline = float(max(0.55, min(0.98, cfg.get("footBaseline", 0.92))))
    usable_ratio = float(max(0.45, min(0.96, cfg.get("usableRatio", 0.84))))
    green_tol = float(max(18.0, min(110.0, cfg.get("greenTolerance", 56.0))))
    remove_wm = bool(cfg.get("removeWatermark", True))
    despill = bool(cfg.get("despill", True))
    flip_h = bool(cfg.get("flipH", False))

    all_frames, _ = _read_all_video_frames(mp4_path)
    valid_indices = [max(0, min(len(all_frames) - 1, int(i))) for i in frame_indices]
    keyed = [
        chroma_key_frame(
            all_frames[idx],
            green_tolerance=green_tol,
            remove_watermark=remove_wm,
            despill=despill,
            flip_h=flip_h,
        )
        for idx in valid_indices
    ]
    cells = _align_cells_from_keyed(keyed, cell_size=cell_size, foot_baseline=foot_baseline, usable_ratio=usable_ratio)

    n = len(cells)
    sheet = Image.new("RGBA", (cell_size * n, cell_size), (0, 0, 0, 0))
    for k, cell in enumerate(cells):
        sheet.alpha_composite(cell, (k * cell_size, 0))

    if preview_only:
        preview_path = os.path.join(tdir, "preview_sheet.png")
        sheet.save(preview_path, format="PNG")
        return {
            "previewSheet": "preview_sheet.png",
            "cols": n,
            "rows": 1,
            "cellSize": cell_size,
            "sheetWidth": cell_size * n,
            "sheetHeight": cell_size,
            "fps": fps,
            "footBaseline": foot_baseline,
            "frameIndices": valid_indices,
        }

    # Full standardized delivery bundle!
    out_dir = os.path.join(tdir, "output")
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)

    code = task["code"]
    sheet_name = f"{code}_sheet_{n}f.png"
    sheet_path = os.path.join(out_dir, sheet_name)
    sheet.save(sheet_path, format="PNG")

    singles = []
    for k, cell in enumerate(cells):
        sf = f"{code}_{k + 1:02d}.png"
        cell.save(os.path.join(out_dir, sf), format="PNG")
        singles.append(sf)

    gif_name = f"{code}_preview.gif"
    _save_gif(cells, fps, os.path.join(out_dir, gif_name))

    qa_name = f"{code}_qa_board.png"
    _build_qa_board(cells, cell_size, foot_baseline, os.path.join(out_dir, qa_name))

    spec_line = f"{n}×1 / 单格 {cell_size}×{cell_size} / {fps}fps / 脚底 {int(round(foot_baseline * 100))}%"
    spec_name = f"{code}_spec.txt"
    with open(os.path.join(out_dir, spec_name), "w", encoding="utf-8") as f:
        f.write(
            f"资产名称：{task['name']}\n"
            f"标准命名：{sheet_name}\n"
            f"交付规格：{spec_line}\n"
            f"整图尺寸：{cell_size * n}×{cell_size} px（透明 PNG）\n"
            f"单帧序列：{', '.join(singles)}\n"
            f"来源视频帧号：{valid_indices}\n"
            f"生成时间：{_now_str()}\n"
        )

    deliv = {
        "sheetFile": f"output/{sheet_name}",
        "sheetName": sheet_name,
        "gifFile": f"output/{gif_name}",
        "qaFile": f"output/{qa_name}",
        "specFile": f"output/{spec_name}",
        "singles": [f"output/{s}" for s in singles],
        "cols": n,
        "rows": 1,
        "cellSize": cell_size,
        "sheetWidth": cell_size * n,
        "sheetHeight": cell_size,
        "fps": fps,
        "footBaseline": foot_baseline,
        "specLine": spec_line,
        "source": "builtin_extractor",
        "builtAt": _now_str(),
    }

    task["selectedFrames"] = valid_indices
    task["extractSettings"] = {
        "greenTolerance": green_tol,
        "removeWatermark": remove_wm,
        "despill": despill,
        "flipH": flip_h,
        "usableRatio": usable_ratio,
        "footBaseline": foot_baseline,
        "cellSize": cell_size,
        "fps": fps,
    }
    task["cellSize"] = cell_size
    task["fps"] = fps
    task["deliverables"] = deliv
    task["status"] = "done"
    task["updatedAt"] = _now_str()
    save_state(state)
    return deliv


def import_external_spritesheet(task_id, png_bytes, cols=None, fps=10, foot_baseline=0.92):
    """
    Allow classmates who refined their sprite sheet inside FrameRonin (or PS/Aseprite)
    to drop the final horizontal transparent PNG right back into the studio gallery & bundle!
    """
    state = load_state()
    task = find_task(state, task_id)
    if not task:
        raise ValueError("任务不存在")
    tdir = get_task_dir(task_id)
    out_dir = os.path.join(tdir, "output")
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)

    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    sw, sh = img.size
    if not cols or int(cols) < 1:
        est = max(1, int(round(sw / max(1, sh))))
        cols = est
    cols = int(cols)
    cell_w = max(1, sw // cols)
    cell_h = sh

    cells = []
    singles = []
    code = task["code"]
    for k in range(cols):
        c = img.crop((k * cell_w, 0, (k + 1) * cell_w, cell_h))
        # Pad to square if slightly non-square for QA preview
        cells.append(c)
        sf = f"{code}_{k + 1:02d}.png"
        c.save(os.path.join(out_dir, sf), format="PNG")
        singles.append(sf)

    sheet_name = f"{code}_sheet_{cols}f.png"
    img.save(os.path.join(out_dir, sheet_name), format="PNG")

    gif_name = f"{code}_preview.gif"
    _save_gif(cells, int(fps), os.path.join(out_dir, gif_name))

    qa_name = f"{code}_qa_board.png"
    _build_qa_board(cells, max(cell_w, cell_h), float(foot_baseline), os.path.join(out_dir, qa_name))

    spec_line = f"{cols}×1 / 单格 {cell_w}×{cell_h} / {int(fps)}fps / 脚底 {int(round(float(foot_baseline) * 100))}%"
    spec_name = f"{code}_spec.txt"
    with open(os.path.join(out_dir, spec_name), "w", encoding="utf-8") as f:
        f.write(
            f"资产名称：{task['name']}\n"
            f"标准命名：{sheet_name}\n"
            f"交付规格：{spec_line}\n"
            f"来源：外部精修回传（FrameRonin / PS）\n"
            f"生成时间：{_now_str()}\n"
        )

    deliv = {
        "sheetFile": f"output/{sheet_name}",
        "sheetName": sheet_name,
        "gifFile": f"output/{gif_name}",
        "qaFile": f"output/{qa_name}",
        "specFile": f"output/{spec_name}",
        "singles": [f"output/{s}" for s in singles],
        "cols": cols,
        "rows": 1,
        "cellSize": cell_h,
        "cellWidth": cell_w,
        "sheetWidth": sw,
        "sheetHeight": sh,
        "fps": int(fps),
        "footBaseline": float(foot_baseline),
        "specLine": spec_line,
        "source": "frameronin_import",
        "builtAt": _now_str(),
    }
    task["deliverables"] = deliv
    task["status"] = "done"
    task["updatedAt"] = _now_str()
    save_state(state)
    return deliv


# ---------------------------------------------------------------------------
# Step 4: One-click Standardized ZIP Delivery Exporter
# ---------------------------------------------------------------------------
def export_delivery_zip():
    state = load_state()
    done_tasks = [t for t in state["tasks"] if t.get("deliverables")]
    if not done_tasks:
        raise ValueError("目前还没有已生成的精灵表可打包")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_name = f"精灵表规范交付包_{ts}.zip"
    zip_path = os.path.join(EXPORTS_DIR, zip_name)

    manifest_buf = io.StringIO()
    writer = csv.writer(manifest_buf)
    writer.writerow(["任务名称", "分类", "标准代号", "精灵表文件", "列×行", "单格像素", "建议帧率(fps)", "脚底基准线", "交付规格备注"])

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for t in done_tasks:
            tdir = get_task_dir(t["id"])
            d = t["deliverables"]
            sheet_abs = os.path.join(tdir, d["sheetFile"])
            if os.path.exists(sheet_abs):
                zf.write(sheet_abs, arcname=f"03_export/sheets/{d['sheetName']}")
            for sf in d.get("singles", []):
                s_abs = os.path.join(tdir, sf)
                if os.path.exists(s_abs):
                    zf.write(s_abs, arcname=f"03_export/singles/{t['code']}/{os.path.basename(sf)}")
            qa_abs = os.path.join(tdir, d["qaFile"])
            if os.path.exists(qa_abs):
                zf.write(qa_abs, arcname=f"05_review/{os.path.basename(qa_abs)}")
            gif_abs = os.path.join(tdir, d["gifFile"])
            if os.path.exists(gif_abs):
                zf.write(gif_abs, arcname=f"05_review/{os.path.basename(gif_abs)}")
            spec_abs = os.path.join(tdir, d["specFile"])
            if os.path.exists(spec_abs):
                zf.write(spec_abs, arcname=f"03_export/specs/{os.path.basename(spec_abs)}")

            writer.writerow([
                t["name"], t.get("category", ""), t["code"], d["sheetName"],
                f"{d['cols']}×{d['rows']}", f"{d.get('cellWidth', d['cellSize'])}×{d['cellSize']}",
                d["fps"], f"{int(round(d['footBaseline'] * 100))}%", d["specLine"],
            ])

        zf.writestr("交付清单_MANIFEST.csv", "\ufeff" + manifest_buf.getvalue())
        zf.writestr(
            "README_给程序接入说明.txt",
            "【精灵表一键工作台 · 标准美术交付包】\n"
            f"项目名称：{state.get('projectName', '未命名项目')}\n"
            f"导出时间：{_now_str()}\n"
            f"包含精灵表总数：{len(done_tasks)} 组\n\n"
            "目录说明：\n"
            "1. 03_export/sheets/   → 标准横排透明底精灵表 PNG（可直接拖进 Godot/Unity/Web 引擎）\n"
            "2. 03_export/singles/  → 与精灵表一致的等大、脚底对齐单帧透明 PNG 序列\n"
            "3. 03_export/specs/    → 每组精灵表的格数/单格尺寸/建议帧率/脚底基准线说明\n"
            "4. 05_review/          → 暗底/亮底/64px实寸/纯黑剪影四合一验收图与 GIF 动图预览\n"
            "5. 交付清单_MANIFEST.csv → Excel 可直接打开的全量交接汇总表\n"
        )

    return zip_path, zip_name
