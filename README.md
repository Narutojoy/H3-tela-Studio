# 小肥猴 H3-tela Studio

给 [tela](https://github.com/sfumato-ai/tela)（MiniMax-H3 推理引擎）做的本地工作台：一个窗口里做多图参考生视频、首尾帧、人物替换、生图，带素材管理、历史记录和在线更新。Windows 10/11 64 位，NVIDIA 显卡；显卡驱动要求以对应 Tela 引擎发行包说明为准。

免费，仅限非商业使用。

## 下载

到 [Releases](https://github.com/FX-FeiHou/H3-tela-Studio/releases/latest) 下载 `H3-tela-Studio-Win-<版本>-full.zip`，解压后双击 `小肥猴H3-tela Studio.exe`。

模型不在包里：

- 把模型包解压到程序文件夹里的 `models`（结构和 ComfyUI 的 `models` 一样），或者
- 在 设置 → 模型目录 里填已有的 ComfyUI `models` 文件夹。

支持多个硬盘上的模型目录：在 设置 → 模型目录 中每行填写一个完整路径，按从上到下的顺序搜索。可以同时使用 ComfyUI 默认模型目录和其他磁盘目录，无需搬迁、复制模型。

## 手机控制

手机网页版与桌面端分离，桌面程序启动时会自动启动独立手机网关。点击桌面顶部的「手机控制」图标，用手机相机扫描本机生成的二维码即可登录；每次启动都会生成新的短期令牌。网关只监听检测到的本机局域网 IPv4（私有 IPv4）地址，不绑定 `0.0.0.0`，也不会修改防火墙或配置、检测任何 VPN。远程网络连通由用户现有网络负责。

服务只提供 HTTP；如需 HTTPS，请使用已有反向代理终止 TLS。不要将手机服务暴露到不可信网络，也不要公开分享二维码或访问令牌。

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
