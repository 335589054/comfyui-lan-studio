# ComfyUI LAN Studio

一个面向局域网（PC / 平板 / 手机）的响应式 **ComfyUI Web 前端** 与 **桌面一键开关控制台**。

## ✨ 主要特性

- **局域网访问 + 桌面控制台**：附带 Tkinter 图形控制台（`lan_console.py`），一键同时启停 ComfyUI 后端（`127.0.0.1:8188`）与 Web 前端（`0.0.0.0:7880`），显示局域网 IP、实时日志，支持一键复制地址、打开 `output` 目录、设置 ComfyUI 路径及 Windows 防火墙放行。
- **响应式设计**：桌面端顶部导航 + 移动端底部 Tab 栏，局部重绘画布原生支持鼠标与手机触控涂抹遮罩。
- **文生图（内置质量词与一键画风配方）**：
  - 默认使用 **`anima-turbo-v1.1`**（极速出图，自带质量正向/负向提示词开关）。
  - 预置画风配方：**Anima Turbo 默认**、**Anima Aesthetic 精绘**、**Krea-2 Turbo + `gpt2` LoRA + 琥珀黄昏 LoRA 混搭**、**MOSS-Image 二次元**。
  - 支持多 LoRA 叠加、权重滑块与触发词一键插入。
- **智能局部重绘**：
  - 内置 5 种任务预设：**人物服装修改**、**物品修改**、**手脚修复**、**面部修复**、**自定义重绘**，自动匹配重绘幅度、遮罩外扩/羽化及 LLLite 引导强度。
  - Anima 模型自动启用 **`ComfyUI-Anima-LLLite`** 专用重绘工作流，其余模型自动回退至内置 **`DifferentialDiffusion`**。
  - 默认使用 `anima-turbo-v1.1`，用户可随时切换为其他模型；重绘结果提供**前后对比滑块**。
- **生图历史、目录归档与高清放大**：
  - 生成时可选择保存到工作区 `output/<自定义文件夹>` 下，并支持随时新建文件夹。
  - 历史记录支持按文件夹筛选、查看元数据、**一键发送到局部重绘**、**2x/4x 高清放大**、复用到文生图、原图下载与删除。
- **多线程模型/LoRA 下载脚本**：`download_models.py` 支持 HTTP Range 多线程并发下载与镜像源切换（`hf-mirror.com` / `huggingface.co`）。

## 📦 目录结构

```text
.
├── config.py              # 配置加载与 ComfyUI 路径自动探测
├── config.example.json    # 配置模板（复制为 config.json 使用）
├── workflows.py           # ComfyUI 工作流构建、LoRA 与重绘预设
├── server.py              # aiohttp 后端 API + WebSocket 进度中继
├── lan_console.py         # 桌面 Tkinter 一键启停控制台
├── download_models.py     # 多线程模型 / LoRA / 放大模型下载器
├── create_shortcut.ps1    # Windows 一键创建桌面快捷方式脚本
├── requirements.txt       # Python 依赖（若直接用 ComfyUI venv 通常已自带）
└── static/                # 响应式前端页面 (index.html / styles.css / app.js)
```

## 🚀 快速开始

### 1. 环境准备
- 已安装 **ComfyUI**（Desktop 版或便携包均可）与 Python 3.10+。
- 若使用独立 Python 环境，安装依赖：
  ```bash
  pip install -r requirements.txt
  ```
  > 直接使用 ComfyUI 自带的 `.venv` 环境时，通常已包含 `aiohttp`、`Pillow` 和 `PyYAML`。

### 2. 安装 Anima 局部重绘节点（推荐）
将 [`ComfyUI-Anima-LLLite`](https://github.com/kohya-ss/ComfyUI-Anima-LLLite) 克隆到 ComfyUI 的 `custom_nodes/` 目录：
```bash
git clone https://github.com/kohya-ss/ComfyUI-Anima-LLLite.git
```

### 3. 配置路径（可选）
项目默认会自动探测 `%LOCALAPPDATA%\Comfy-Desktop` 下的 ComfyUI 安装与模型目录。如需手动指定，可复制 `config.example.json` 为 `config.json` 填入路径，或启动 `lan_console.py` 后点击 **「设置路径」**。

```json
{
  "comfy_root": "C:\\path\\to\\ComfyUI",
  "comfy_python": "C:\\path\\to\\ComfyUI\\.venv\\Scripts\\python.exe",
  "models_dir": "C:\\path\\to\\ComfyUI\\models",
  "extra_model_paths": "",
  "comfy_port": 8188,
  "web_port": 7880,
  "hf_endpoint": "https://hf-mirror.com"
}
```
也支持环境变量覆盖：`COMFY_ROOT`、`COMFY_PYTHON`、`COMFY_MODELS_DIR`、`COMFY_EXTRA_PATHS`、`COMFY_PORT`、`WEB_PORT`、`HF_ENDPOINT`。

### 4. 多线程下载 LoRA 与辅助模型（可选）
```bash
# 查看清单与本地状态
python download_models.py --list

# 仅下载 LoRA、Anima-LLLite 与高清放大模型
python download_models.py --small --workers 4

# 下载全部（含 Krea-2 Turbo NVFP4 与 Qwen3-VL 文本编码器）
python download_models.py

# 海外网络可切换为官方 Hugging Face
python download_models.py --hf-endpoint https://huggingface.co
```

### 5. 创建桌面快捷方式并启动
Windows 用户在项目目录执行：
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\create_shortcut.ps1
```
双击桌面生成的 **`ComfyUI 局域网控制台`**，点击 **「启动局域网服务」**，同一局域网下的手机/平板访问控制台显示的 `http://<你的局域网IP>:7880` 即可使用（首次访问若被拦截，可点击控制台里的 **「防火墙放行」**）。

> **提示**：Anima 模型本身支持极高的自由度，编写提示词时建议明确描述人物服饰与场景细节，以获得更稳定的构图与合规内容。

## 🔒 安全与协议说明

- **仅限可信局域网使用**：本前端默认无登录认证，**请勿直接将端口映射到公网**。
- **开源协议**：本项目代码基于 [MIT License](LICENSE) 开源。**本仓库不包含任何模型权重或生成图片**；通过 `download_models.py` 下载的模型、LoRA 与放大模型均遵循各自上游仓库的许可协议。
