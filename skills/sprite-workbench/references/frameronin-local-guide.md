# 本地 FrameRonin 部署、启动与衔接指南（纯本地模式）

> **强约束**：本工作流中的 **FrameRonin** 仅允许在用户本机部署与运行（`http://127.0.0.1:5173/`），**不使用也不跳转到任何在线版网页**。

## 1. 运行前提

部署本地 FrameRonin 前，电脑须已安装以下两项工具：
- **Git**：https://git-scm.com/downloads
- **Node.js 18+（自带 npm）**：https://nodejs.org/ （推荐 LTS 长期支持版）

通过环境脚本检查是否齐备：
```bash
python scripts/setup_env.py --check
```

## 2. 一键本地部署与启动

### 自动安装本地 FrameRonin
```bash
python scripts/setup_env.py --install-frameronin
```
说明：
- 默认在 Windows 有 `D:` 盘时安装到 `D:\Antigravity\FrameRonin`，缓存置于 `D:\Antigravity\cache\npm`（不占 C 盘）；其他系统默认安装到工作区旁的 `FrameRonin/` 目录；
- 可通过设置环境变量 `FRAMERONIN_DIR` 自定义本地 FrameRonin 根目录。

### 启动本地 FrameRonin 服务
```bash
python scripts/setup_env.py --start-frameronin
```
启动成功后服务监听 **`http://127.0.0.1:5173/`**。也可在启动精灵表工作台时加 `--with-frameronin` 一次拉起两个本地服务：
```bash
python scripts/start_workbench.py --open --with-frameronin
```

## 3. 与精灵表工作台的双向衔接

1. 在工作台第 3 步点击 **「🗡 送进本地 FrameRonin 精修」**：
   - 若本地 FrameRonin 已启动，直接打开 `http://127.0.0.1:5173/`；
   - 若已安装但未启动，工作台后台自动拉起本地服务后再打开；
   - 同时在资源管理器中打开当前任务的视频文件夹（内含 `video_raw.mp4`）。
2. 将 `video_raw.mp4` 拖入本地 FrameRonin 进行精细抠像、逐帧筛选或像素化处理，导出横排透明 PNG 精灵表。
3. 回到工作台点击 **「⬆ 回传 FrameRonin 导出的精灵表」**，上传导出的 PNG，工作台将自动切片生成对齐单帧、GIF、四合一暗亮底验收图与规格说明，并汇总至第 4 步总览看板与 ZIP 交付包。

## 4. 常见排障

- **提示缺少 Git / Node.js**：请先安装对应工具并重开终端，再执行 `setup_env.py --install-frameronin`。
- **npm 安装缓慢**：脚本在检测到 `npm` 安装失败时可手动切换国内镜像源（`npm config set registry https://registry.npmmirror.com`）后重试。
- **5173 端口被占用**：先关闭已有的 Vite/FrameRonin 进程，或确认 `http://127.0.0.1:5173/` 是否已在运行。
