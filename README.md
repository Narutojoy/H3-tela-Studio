# 小肥猴 H3-tela Studio

给 [tela](https://github.com/sfumato-ai/tela)（MiniMax-H3 推理引擎）做的本地工作台：一个窗口里做多图参考生视频、首尾帧、人物替换、生图，带素材管理、历史记录和在线更新。Windows 10/11 64 位，NVIDIA 显卡，显卡驱动 580 或更新（自带的 tela 内核是 CUDA 13.4 版）。

免费，仅限非商业使用。

## 下载

到 [Releases](https://github.com/FX-FeiHou/H3-tela-Studio/releases/latest) 下载 `H3-tela-Studio-Win-<版本>-full.zip`，解压后双击 `小肥猴H3-tela Studio.exe`。

模型不在包里：

- 把模型包解压到程序文件夹里的 `models`（结构和 ComfyUI 的 `models` 一样），或者
- 在 设置 → 模型目录 里填已有的 ComfyUI `models` 文件夹。

需要的模型：

| 位置 | 文件 |
| --- | --- |
| `text_encoders/` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` |
| `vae/` | `minimax_h3_video_vae_int8_convrot.safetensors`、`minimax_h3_audio_vae_fp32.safetensors`，生图另需 `minimax_h3_image_vae_fp16.safetensors` |
| `diffusion_models/` | 剪枝版（pruned）主模型，如 `minimax_h3_ref2va_pruned_int8_convrot`、`minimax_h3_fl2va_pruned_int8_convrot`、`minimax_h3_image_pruned_bf16` |
| `loras/` | 加速 LoRA 等，按需 |
| `latent_upscale_models/` | latent 二采用的放大模型，如 `minimax_h3_latent_upscaler_3d_conv_v1_bf16`，按需 |
| `model_patches/` | ControlNet-Union v2（剪枝版 `minimax_h3_fun_controlnet_union_2.0_pruned_*`），按需 |
| `dials/` | dial 风格引导向量，按需 |
| `diffusion_models/` 或 `upscale_models/` | 超分用的 RelayVSR（`relayvsr_x2_lightx2v_*`，Flash VAE 放 `vae/`）或 SeedVR2，按需 |

文本编码器和 VAE 的文件名不完全一样（比如 uncensored 版、放在子文件夹里）也能认。

## 更新

设置 → 软件更新 → 检查更新。只换程序文件，`models`、素材、成片、设置不动；装到一半出错会自动回滚。没有网络时可以「从本地更新包安装」（Releases 里的 `H3-tela-Studio-<版本>-update.zip`）。

## 手机端 Mobile Studio（实验版）

完整发布包内包含独立手机网页。先正常启动「小肥猴H3-tela Studio.exe」，再以管理员身份打开 PowerShell，在程序目录的 `webui` 文件夹中运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\\start_mobile_studio.ps1"
```

启动脚本会列出本机 IPv4 地址。如果 WireGuard 运行在 ASUS 路由器上，选择这台电脑的 LAN 地址；如果 WireGuard 运行在电脑上，则选择 WireGuard 虚拟网卡地址。随后输入手机 WireGuard peer 的来源 IP/CIDR（单个手机地址建议使用 `/32`）。脚本会临时创建仅允许该来源访问 TCP 8788 的 Windows 防火墙规则（来源范围不能宽于 /16，单个手机 peer 建议使用 /32），退出时自动删除。手机连接 WireGuard 后，打开脚本显示的地址并输入一次性访问令牌。如果 WireGuard 运行在 ASUS 路由器上，手机配置还必须把电脑所在 LAN 网段路由进隧道，并允许 VPN 客户端访问 LAN；不需要为 Mobile Studio 配置端口转发。

**安全要求：**不要把 8788 端口暴露到公网或普通局域网。默认可通过 WireGuard 隧道内的 HTTP 使用；也可在启动脚本中提供 PEM 证书和私钥启用 HTTPS。PWA 安装仅在手机信任证书、浏览器确认连接安全后可用，Service Worker 只缓存网页静态外壳，不缓存 API 或生成视频。关闭启动脚本窗口会停止移动端网关，不会停止桌面端小肥猴。

移动端支持任务提交、素材上传、历史预览、取消任务，以及部分 H3 高级选项。此功能仍属实验版，正式使用前请先备份，不要把它当作桌面端全部功能的替代品。

## AI 控制（MCP）

支持 MCP 的 AI（Claude Desktop、Claude Code、Cursor、Codex 等）可以直接控制这个软件：改生成参数、放素材、读分镜 md、提交生成、等出片、看历史、改设置、清缓存。AI 改的参数界面上马上能看到，你在界面上改的 AI 也读得到。

配置：打开软件 → 右上角设置 → 「AI 控制（MCP）」，点「复制 MCP 配置」，粘贴进 AI 客户端的 MCP 配置文件（Claude Desktop 是 `claude_desktop_config.json`，Cursor 是 `.cursor/mcp.json`）；Claude Code 点「复制 Claude Code 命令」在终端运行。配置大致是：

```json
{ "mcpServers": { "h3-tela-studio": {
    "command": "<程序目录>\\python\\python.exe",
    "args": ["<程序目录>\\webui\\mcp_server.py"] } } }
```

用的时候软件要开着（没开时 AI 可以调 `launch_app` 启动）。设置、素材库、历史、任务、引擎、缓存走后台接口；生成参数、素材格、分镜 md 和提交生成由打开着的软件界面执行，所以要有一个软件窗口开着。

## 源码

- `webui/`：后台（`server.py`，只用 Python 标准库）和页面（`static/`）
- `tools/launcher/`：启动器（C# WinForms + WebView2，用系统自带的 `csc.exe` 编译）
- `tools/make_release.py`、`tools/build_update.py`：打完整包和更新包，见 [tools/发布说明.md](tools/发布说明.md)

直接跑源码：把 tela 的 Windows 发行包（`tela-windows-x86_64-cu134.zip`，0.5.20 以上）解压到仓库根目录（得到 `bin/`、`assets/` 等），然后 `python webui/server.py`。

更新包带 RSA 签名，私钥不在仓库里。自己改了再分发的话，`python tools/launcher/build.py` 会生成你自己的密钥，并且要把 `webui/update-sources.json` 换成你自己的地址。

## 第三方组件

见 [third_party/NOTICE.md](third_party/NOTICE.md)。tela 按 Sfumato Source-Available Community License，FFmpeg 按 GPLv3。
