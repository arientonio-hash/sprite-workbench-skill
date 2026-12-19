# sprite-workbench · 2D 精灵表一键制作 Agent Skill

一个面向 2D 游戏美术与策划团队的通用 **Agent Skill**，兼容 **Antigravity / Claude Code / Cursor / Codex** 等支持 `.agents/skills/` 标准的 AI 编程助手。

把本 Skill 放进团队项目后，同学只需对 AI 说一句：**「用 sprite-workbench 配好环境并打开精灵表工作台」**，AI 就会在干活前自动完成依赖体检、本地 **FrameRonin** 安装与拉起、即梦 CLI 检测，并启动可视化 4 步网页工作台。

## 核心能力

1. **使用前自动环境配置（`setup_env.py`）**
   - 自动检查并安装 Python 图像处理依赖（`pillow` / `numpy` / `opencv-python`）；
   - 自动检测、克隆、安装并启动 **纯本地 FrameRonin**（`http://127.0.0.1:5173/`，**仅本地运行，不跳转在线版**）；
   - 自动检测本机是否配置 `dreamina-canvas`（即梦 CLI）：已登录可直连一键生成视频，未装 CLI 的同学无缝使用「导出绿幕 + 提示词 + 拖入 MP4」通用通道。
2. **纯通用 4 步可视化工作台（`start_workbench.py`）**
   - **① 需求文档按需勾选 + 多张样图垫纯绿幕**：解析任意 `.md` / `.csv` / `.txt` 需求文档，弹窗勾选本次只跑哪几个（不强制批量）；支持一次上传多张样图、鼠标拖红框裁切、一键批量去底垫 `1024×1024` 纯绿幕（`#00FF00`）。
   - **② 灵活多图提示词 + 视频确认闸门**：每张参考图可自由标注用途（角色外观 / 画风笔触 / 动作姿势 / 武器细节 / 首帧 / 尾帧），一键生成对应提示词；视频播放慢放验收，人工确认满意后再抽帧。
   - **③ 内置抽静帧 + 纯本地 FrameRonin 联动**：胶片条选帧 + 智能循环帧推荐 + 工作室级抠绿/去水印/零紫边/脚底红线对齐，可实时切暗底/亮底/透明格/64px 纯黑剪影试播；也可一键送进本地 FrameRonin 精修并回传 PNG。
   - **④ 精灵表图标看板 + 一键打包规范交付包（`.zip`）**：卡片墙动态预览全项目所有精灵表，一键导出含 `03_export/sheets`、`singles`、`specs`、`05_review` 四合一验收图与 `交付清单_MANIFEST.csv` 的规范压缩包。
3. **支持纯对话/命令行代跑（`cli_pipeline.py`）**
   - AI 也可跳过网页，直接按脚本参数替同学执行绿幕预处理、视频抽帧拼表与验收图生成。

## 给同学的安装方式

### 方式一：放入项目工作区（推荐团队共用）
将仓库中的 `skills/sprite-workbench/` 文件夹复制到你项目的 `.agents/skills/sprite-workbench/` 目录下：

```text
你的项目目录/
└── .agents/
    └── skills/
        └── sprite-workbench/
            ├── SKILL.md
            ├── scripts/
            ├── references/
            └── resources/
```

### 方式二：放入本机全局 Skill 目录
- **Antigravity**：复制到 `~/.gemini/config/skills/sprite-workbench/`
- **通用 `.agents` 客户端**：复制到 `~/.agents/skills/sprite-workbench/`

## 运行前提（纯本地）

- **Python 3.10+**（安装时勾选 `Add Python to PATH`）
- **Git + Node.js 18+（含 npm）**：用于本地部署与启动 **FrameRonin**（本 Skill 强制纯本地运行，不使用在线网页版）
- *可选*：`dreamina-canvas` CLI（用于一键直连即梦云端生视频；未安装也可直接使用网页/外部工具生成的 MP4）
