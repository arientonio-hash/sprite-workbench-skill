---
name: sprite-workbench
description: >-
  End-to-end 2D game sprite-sheet production workflow and local workbench setup.
  Use when the user wants to configure/install local sprite-making tools (Python imaging deps,
  local-only FrameRonin, optional Dreamina CLI check), start the local 4-step Sprite Workbench
  web app, parse a requirement doc selectively, prepare multi-image green-screen references,
  confirm generated motion videos, extract foot-aligned transparent sprite sheets, or invoke
  local FrameRonin for fine sprite refinement and standardized ZIP delivery.
---

# Sprite Workbench · 2D 精灵表通用制作管线

本 Skill 封装了一套纯通用、面向 2D 游戏美术团队的精灵表制作工作台与本地工具链配置流程。

## 硬性原则（必须遵守）

1. **FrameRonin 仅允许纯本地运行**：严禁引导、打开或回退到任何在线版 FrameRonin 网页链接。若用户机器尚未部署本地 FrameRonin，须先检查 `git` 与 `node/npm` 并在本地克隆安装启动；若缺少 `git` 或 `node`，明确告知缺失项并提示本地安装，绝不改用在线版。
2. **需求文档按需勾选，不强制批量**：导入 `.md` / `.csv` / `.txt` 需求文档后，先展示解析出的条目清单，由用户确认本次具体要跑哪几项，再加入工作区。
3. **视频生成必须尊重人工确认与积分闸门**：
   - 使用即梦 CLI (`dreamina-canvas`) 遇到积分确认要求时，必须把最高消耗积分展示给用户并经用户明确同意后再继续；非会员账号默认仅支持 `seedance_pro_fast`（`720p` 单张图），多图或高阶模型需 VIP，未装 CLI 或非会员多图需求时使用「导出绿幕 + 复制提示词 + 拖入外部 MP4」通用通道。
   - 多张样图默认按**灵活参考角色**（角色外观 / 画风笔触 / 动作姿势 / 武器细节 / 首帧 / 尾帧）组织提示词，不强制假定为首尾帧关系。
   - 视频生成或导入后，须经用户确认动作与画风满意，再进入抽静帧出表阶段。
4. **存储路径友好**：在 Windows 环境下，如存在 `D:\` 盘，工具克隆目录与缓存目录优先放在 `D:\Antigravity\` 下（或通过 `FRAMERONIN_DIR` 环境变量指定），避免把大型依赖与缓存堆在 `C:` 盘。

---

## 标准执行流程

### 阶段 0：使用前环境体检与工具自动配置（必做）

在启动工作台或调用任何处理脚本前，先运行环境体检脚本：

```bash
python scripts/setup_env.py --check
```

按 JSON 回执处理缺项：

1. **缺少 Python 图像库**（`pillow` / `numpy` / `opencv-python`）：
   ```bash
   python scripts/setup_env.py --install-python-deps
   ```
2. **需要本地 FrameRonin 且尚未安装**（仅在检测到 `git` + `node` + `npm` 齐全时执行）：
   ```bash
   python scripts/setup_env.py --install-frameronin
   ```
   - 若 `--check` 显示缺少 `git` 或 `node`/`npm`，直接告诉用户先在本机安装 Git / Node.js LTS 后再重试，**绝不提供在线版链接**。
   - 本地安装与启动排障细节见 [references/frameronin-local-guide.md](./references/frameronin-local-guide.md)。
3. **即梦 CLI (`dreamina-canvas`) 状态**：
   - 已安装并登录：汇报账号名、会员状态与可用积分，工作台内可直接一键提交视频；
   - 未安装或未登录：告知用户无需强制安装，工作台自动运行于「通用手动 MP4 模式」（导出绿幕图 + 复制灵活提示词 → 任意工具生视频 → 拖回 MP4 继续抽帧）。

---

### 阶段 1：启动本地工作台与本地 FrameRonin

一键启动可视化 4 步工作台（如已装本地 FrameRonin 可加 `--with-frameronin` 同步拉起本地 `127.0.0.1:5173`）：

```bash
python scripts/start_workbench.py --open --with-frameronin
```

常用参数：
- `--port 8765`：指定端口（默认自动从 8765 起找空闲端口）
- `--lan`：监听 `0.0.0.0`，方便同局域网同学通过浏览器直接访问，无需每人装 Python
- `--with-frameronin`：同步检测并拉起本地 FrameRonin（若未安装则提示先执行 `--install-frameronin`）

工作台网页启动后，引导用户完成 4 步可视化制作：
1. **载入需求文档 & 勾选要做的项**：支持 `.md` / `.csv` / `.txt`，或下载 [resources/通用需求清单模板.csv](./resources/通用需求清单模板.csv)。
2. **上传多张样图 & 垫纯绿幕**：支持一次多选/分批上传，鼠标框选目标，单张或批量生成 `1024×1024` 纯绿幕（`#00FF00`）。
3. **灵活生成提示词 & 确认视频**：给每张图选角色标签、生成定制提示词，直连即梦或拖入外部 MP4，慢放确认满意后放行。
4. **抽静帧 / 送进本地 FrameRonin 精修 & 看板打包**：
   - 可直接在工作台内智能推荐循环帧、调绿幕容差/去水印/零紫边/脚底红线，并实时在暗底/亮底/透明格/64px 剪影下试播，一键出表；
   - 也可点击「送进本地 FrameRonin 精修」在本地 `127.0.0.1:5173` 中手调像素/抠像，导出 PNG 后点「回传精灵表」自动录入看板；
   - 最终在「精灵表图标看板」检查全项目素材并一键导出标准化交付 `.zip`。

---

### 阶段 2：纯对话 / 命令行代跑模式（可选）

当用户希望由 Agent 直接在对话里跑完某个素材、而不想手动点网页时，可直接调用 [scripts/cli_pipeline.py](./scripts/cli_pipeline.py)：

1. **解析需求文档（只列清单，不自动全量执行）**：
   ```bash
   python scripts/cli_pipeline.py parse-doc --file "<需求文档路径>"
   ```
2. **样图裁切并垫纯绿幕（1024×1024 `#00FF00`）**：
   ```bash
   python scripts/cli_pipeline.py prep-green --input "<样图路径>" --out-dir "<输出目录>" --mode auto_cutout --crop 0.36,0.275,0.278,0.246
   ```
3. **确认视频后自动抽循环帧、抠绿去水印、脚底对齐并产出完整交付包**：
   ```bash
   python scripts/cli_pipeline.py extract --video "<MP4路径>" --out-dir "<输出目录>" --code "<英文代号>" --frames 4 --cell-size 160 --fps 10 --foot 0.92
   ```
   如需指定精确帧号，可加 `--indices 24,28,34,39`；如需先让用户把 MP4 送进本地 FrameRonin 精修，运行 `python scripts/setup_env.py --start-frameronin` 并打开本地 `http://127.0.0.1:5173/`。

---

## 交付与验收标准

无论通过网页工作台还是命令行产出，交付物均须符合 [references/delivery-spec.md](./references/delivery-spec.md)：
- 标准横排透明底精灵表 `{code}_sheet_{N}f.png` + 等大脚底对齐单帧序列 `{code}_01.png ~ {code}_0N.png`
- 循环预览 `{code}_preview.gif` + 暗底/亮底/64px 实寸/64px 纯黑剪影四合一验收图 `{code}_qa_board.png`
- 一行交接规格单 `{code}_spec.txt`（`列×行 / 单格像素 / 建议帧率 / 脚底基准线`）
- 最终核验生成文件存在且目视检查 `qa_board.png` 无绿边、无水印、无脚底上下跳动后再交付用户。
