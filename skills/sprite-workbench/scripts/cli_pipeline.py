# -*- coding: utf-8 -*-
"""
Sprite Workbench Skill · 纯命令行 / 对话代跑管线 (cli_pipeline.py)

子命令：
  1. parse-doc  : 解析任意 .md / .csv / .txt 需求文档，输出 JSON 候选清单（只读不自动批跑）
  2. prep-green : 裁切样图并智能去底垫 1024×1024 纯绿幕 (#00FF00)
  3. extract    : 从确认后的绿幕 MP4 自动抽循环帧（或指定帧号）、抠绿去水印、脚底对齐，
                  产出完整规范交付包（精灵表 + 对齐单帧 + GIF + 四合一验收图 + spec.txt）
"""

import argparse
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
WORKBENCH_DIR = os.path.join(SCRIPT_DIR, "workbench")
sys.path.insert(0, WORKBENCH_DIR)


def cmd_parse_doc(args):
    import engine_core as core

    fpath = os.path.abspath(args.file)
    if not os.path.isfile(fpath):
        raise FileNotFoundError(f"找不到需求文档：{fpath}")
    with open(fpath, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("gb18030", errors="replace")

    items = core.parse_requirements_text(os.path.basename(fpath), text)
    seen = set()
    for idx, it in enumerate(items, 1):
        it["index"] = idx
        it["code"] = core.make_safe_code(
            it.get("code") or f"{it['name']} {it.get('action', '')}",
            existing_codes=seen,
            fallback_idx=idx,
        )
        seen.add(it["code"])
    print(json.dumps({"ok": True, "file": fpath, "count": len(items), "items": items}, ensure_ascii=False, indent=2))


def cmd_prep_green(args):
    import engine_core as core

    in_path = os.path.abspath(args.input)
    if not os.path.isfile(in_path):
        raise FileNotFoundError(f"找不到输入样图：{in_path}")
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    crop_box = None
    if args.crop:
        parts = [float(p.strip()) for p in args.crop.split(",")]
        if len(parts) != 4:
            raise ValueError("--crop 参数格式须为 x,y,w,h（0~1 归一化小数）")
        crop_box = {"x": parts[0], "y": parts[1], "w": parts[2], "h": parts[3]}

    info = core.prepare_green_screen(
        in_path,
        out_dir,
        crop_box=crop_box,
        mode=args.mode,
        bg_tol=args.bg_tol,
        height_ratio=args.height,
        foot_y_ratio=args.foot_y,
        canvas_size=args.size,
        out_cutout_name=args.cutout_name,
        out_green_name=args.green_name,
    )
    print(json.dumps({"ok": True, **info}, ensure_ascii=False, indent=2))


def cmd_extract(args):
    from PIL import Image
    import engine_core as core

    video_path = os.path.abspath(args.video)
    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"找不到视频文件：{video_path}")
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    code = core.make_safe_code(args.code or "sprite_01")
    all_frames, vid_fps = core._read_all_video_frames(video_path)
    total = len(all_frames)

    if args.indices:
        raw_indices = [int(x.strip()) for x in args.indices.split(",") if x.strip()]
    else:
        raw_indices = core._recommend_cycle_frames(all_frames, target_count=args.frames)
    valid_indices = [max(0, min(total - 1, i)) for i in raw_indices]
    if not valid_indices:
        raise ValueError("未选出有效视频帧号")

    keyed = [
        core.chroma_key_frame(
            all_frames[idx],
            green_tolerance=args.tol,
            remove_watermark=(not args.no_wm),
            despill=(not args.no_despill),
            flip_h=args.flip_h,
        )
        for idx in valid_indices
    ]
    cells = core._align_cells_from_keyed(
        keyed,
        cell_size=args.cell_size,
        foot_baseline=args.foot,
        usable_ratio=args.usable,
    )

    n = len(cells)
    sheet = Image.new("RGBA", (args.cell_size * n, args.cell_size), (0, 0, 0, 0))
    for k, cell in enumerate(cells):
        sheet.alpha_composite(cell, (k * args.cell_size, 0))

    sheet_name = f"{code}_sheet_{n}f.png"
    sheet_path = os.path.join(out_dir, sheet_name)
    sheet.save(sheet_path, format="PNG")

    singles = []
    for k, cell in enumerate(cells):
        sf = f"{code}_{k + 1:02d}.png"
        sp = os.path.join(out_dir, sf)
        cell.save(sp, format="PNG")
        singles.append(sp)

    gif_name = f"{code}_preview.gif"
    gif_path = os.path.join(out_dir, gif_name)
    core._save_gif(cells, args.fps, gif_path)

    qa_name = f"{code}_qa_board.png"
    qa_path = os.path.join(out_dir, qa_name)
    core._build_qa_board(cells, args.cell_size, args.foot, qa_path)

    spec_line = f"{n}×1 / 单格 {args.cell_size}×{args.cell_size} / {args.fps}fps / 脚底 {int(round(args.foot * 100))}%"
    spec_name = f"{code}_spec.txt"
    spec_path = os.path.join(out_dir, spec_name)
    with open(spec_path, "w", encoding="utf-8") as f:
        f.write(
            f"资产名称：{args.name or code}\n"
            f"标准命名：{sheet_name}\n"
            f"交付规格：{spec_line}\n"
            f"整图尺寸：{args.cell_size * n}×{args.cell_size} px（透明 PNG）\n"
            f"单帧序列：{', '.join(os.path.basename(s) for s in singles)}\n"
            f"来源视频帧号：{valid_indices}\n"
            f"视频总帧数/帧率：{total} 帧 / {round(vid_fps, 2)} fps\n"
        )

    print(json.dumps({
        "ok": True,
        "code": code,
        "specLine": spec_line,
        "frameIndices": valid_indices,
        "videoTotalFrames": total,
        "sheetPath": sheet_path,
        "singles": singles,
        "gifPath": gif_path,
        "qaBoardPath": qa_path,
        "specPath": spec_path,
    }, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Sprite Workbench 纯命令行管线")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("parse-doc", help="解析 .md / .csv / .txt 需求文档（只列清单不自动批跑）")
    p_doc.add_argument("--file", required=True, help="需求文档路径")
    p_doc.set_defaults(func=cmd_parse_doc)

    p_green = sub.add_parser("prep-green", help="裁切样图并生成 1024×1024 纯绿幕参考图")
    p_green.add_argument("--input", required=True, help="原始样图路径")
    p_green.add_argument("--out-dir", required=True, help="输出目录")
    p_green.add_argument("--crop", default=None, help="可选归一化裁切框 x,y,w,h（如 0.36,0.275,0.278,0.246）")
    p_green.add_argument("--mode", default="auto_cutout", choices=["auto_cutout", "alpha_direct", "keep_bg"])
    p_green.add_argument("--bg-tol", type=float, default=14.0, help="去底色差容差（默认 14）")
    p_green.add_argument("--height", type=float, default=0.58, help="角色占画布高度比例（默认 0.58）")
    p_green.add_argument("--foot-y", type=float, default=0.80, help="脚底线高度比例（默认 0.80）")
    p_green.add_argument("--size", type=int, default=1024, help="输出正方形边长（默认 1024）")
    p_green.add_argument("--cutout-name", default="cutout.png")
    p_green.add_argument("--green-name", default="green_1024.png")
    p_green.set_defaults(func=cmd_prep_green)

    p_ext = sub.add_parser("extract", help="从确认后的绿幕视频抽静帧并生成标准精灵表交付包")
    p_ext.add_argument("--video", required=True, help="绿幕动作视频路径 (MP4/MOV/WebM)")
    p_ext.add_argument("--out-dir", required=True, help="交付包输出目录")
    p_ext.add_argument("--code", required=True, help="标准英文小写代号（如 hero_run_r）")
    p_ext.add_argument("--name", default="", help="中文资产名称（可选，写入 spec.txt）")
    p_ext.add_argument("--frames", type=int, default=4, help="智能推荐抽帧数（指定 --indices 时忽略）")
    p_ext.add_argument("--indices", default=None, help="手动指定帧号列表，逗号分隔（如 24,28,34,39）")
    p_ext.add_argument("--cell-size", type=int, default=160, help="单格像素尺寸（默认 160）")
    p_ext.add_argument("--fps", type=int, default=10, help="预览 GIF 与规格建议帧率（默认 10）")
    p_ext.add_argument("--foot", type=float, default=0.92, help="脚底对齐基准线（默认 0.92）")
    p_ext.add_argument("--usable", type=float, default=0.84, help="角色占单格可用高度比例（默认 0.84）")
    p_ext.add_argument("--tol", type=float, default=56.0, help="绿幕抠像容差（默认 56）")
    p_ext.add_argument("--no-wm", action="store_true", help="禁用右下角 AI 水印区域清除")
    p_ext.add_argument("--no-despill", action="store_true", help="禁用绿边溢色净化")
    p_ext.add_argument("--flip-h", action="store_true", help="水平翻转所有输出帧")
    p_ext.set_defaults(func=cmd_extract)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
