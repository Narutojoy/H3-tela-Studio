# 小肥猴 H3-tela Studio

给 [tela](https://github.com/sfumato-ai/tela)（MiniMax-H3 推理引擎）做的本地工作台：一个窗口里做多图参考生视频、首尾帧、人物替换、生图，带素材管理、历史记录和在线更新。Windows 10/11 64 位，NVIDIA 显卡，显卡驱动 580 或更新（自带的 tela 内核为 CUDA 12.8 定制构建版）。

本整合分支以官方 v2.3 为基线，额外集成局域网手机控制、多模型根目录扫描，以及长视频窗口化与 Latent split 二阶段采样共存补丁。免费，仅限非商业使用；上游许可条款不因本整合而改变。

## 下载

完整整合包由本仓库的 GitHub Actions 构建，下载对应的 `H3-tela-Studio-Win-2.3.0-mobile-multipath-latent-full.zip`。官方 v2.3 没有独立完整包，构建流程以官方 v2.1 完整包为底，再校验并应用官方 v2.3 累积更新，最后叠加本整合功能。

模型不在包里：

- 把模型包解压到程序文件夹里的 `models`（结构和 ComfyUI 的 `models` 一样），或者
- 在 设置 → 模型目录 里每行填一个已有的 ComfyUI `models` 文件夹，支持不同硬盘上的多个目录。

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

## 数据迁移

新包请解压到独立目录。要保留旧版素材库、历史和成片，将旧版 `webui/data`、`webui/inputs`、`webui/outputs` 复制到新版本的对应目录；不要复制旧版 `server.py`、`static`、`mobile` 或 `bin`。自定义整合版暂时不要直接安装官方在线更新，以免覆盖整合功能。

## 手机控制

桌面端启动后，点击右上角手机图标即可查看二维码和局域网访问地址。手机浏览器扫码打开，输入配对令牌后即可控制生成、查看素材与历史。服务只监听检测到的局域网 IPv4 地址，使用 HTTP，不要求额外网络组件或 HTTPS 证书；电脑与手机之间的网络连通由现有网络环境提供。

## 长视频与 Latent 二采

保留官方长视频多窗口、窗口重叠与融合，并在引擎中加入按窗口截断第一阶段 sigma schedule 的处理，使 Latent split（S1+S2）二采可以在窗口化长视频中继续执行第二阶段。不是简单删除兼容性报错，也不要求关闭长视频窗口化。构建通过后仍需在 RTX 4060 实机上验证完整长视频出片。

## 更新

此自定义整合版暂时关闭官方在线更新源，避免官方更新覆盖手机控制、多目录扫描和引擎补丁。后续应使用同一整合分支生成的更新包；不要直接安装官方 v2.4 或其他上游更新包。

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
