# -*- coding: utf-8 -*-
"""做一份干净的发布目录（不含模型、素材、成片、设置、历史、开发工具）。

  python make_release.py <输出目录> [--zip] [--refresh] [--ffmpeg <目录>] [--no-ffmpeg] [--no-engine]

产出：<输出目录>/<版本>/小肥猴H3-tela Studio/   ← 这个文件夹就是给用户的完整包，也是做更新包时的 --target / --base
  --zip        同时压一个 H3-tela-Studio-Win-<版本>-full.zip
  ffmpeg.exe、ffprobe.exe 默认一起带上（用本机 PATH 里的那份，也可以用 --ffmpeg 指定目录；--no-ffmpeg 不带）
  --no-engine  不带 bin（tela 引擎，约 1GB），只验证流程时用

模型不在包里：用户把单独下载的模型包解压到「小肥猴H3-tela Studio/models」。
每个发过的版本的发布目录都要留着，下次做更新包要拿它当基线。
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "小肥猴H3-tela Studio"
sys.path.insert(0, str(HERE / "launcher"))
import build as launcher_build  # noqa: E402

SKIP_NAMES = {"__pycache__", ".updates", "_backup", "mockup", "data", "inputs", "outputs", "cache"}

README = """小肥猴 H3-tela Studio
====================

怎么用
1. 把单独下载的模型包解压到本文件夹里的 models 文件夹。解压后应该是：
     models\\diffusion_models\\...   主模型（只支持剪枝版 pruned）
     models\\loras\\...              LoRA
     models\\text_encoders\\... 、models\\vae\\... 等
   已经有 ComfyUI 的话，也可以不解压：打开软件 → 右上角设置 → 模型目录，填 ComfyUI 的 models 文件夹。
   也可以在「模型目录」里每行填写一个完整路径，配置多个硬盘上的模型根目录；按填写顺序搜索，不需要复制或移动模型。
2. 双击「小肥猴H3-tela Studio.exe」。关掉窗口，后台和 tela 会一起停。

手机端 Mobile Studio（实验版）
手机网关随桌面程序自动启动和退出。点击桌面顶部的「手机控制」图标，用手机相机扫描二维码即可打开手机网页并自动登录，不需要单独运行脚本或手动输入令牌。
二维码在本机生成，不会向第三方二维码服务发送令牌。二维码本身包含一次性登录令牌，请勿公开分享。每次启动桌面程序都会生成新令牌。
本服务只提供 HTTP。如需 HTTPS，请使用已有反向代理终止 TLS；证书由反向代理管理。普通 HTTP 下浏览器可能不启用 PWA 安装和离线缓存。
不要把手机服务端口暴露到不可信网络。PWA 只缓存网页静态外壳，不缓存 API、历史视频或生成结果。远程网络接入由用户现有网络自行负责，软件不配置或检测任何 VPN。详细说明见项目源码仓库的 docs/MOBILE_STUDIO_MVP.md。

更新
设置 → 软件更新 → 检查更新。只更新程序文件，models、素材、成片和设置都不会动。
没有网络时，可以在同一个地方选「从本地更新包安装」。

电脑要求
Windows 10/11 64 位，NVIDIA 显卡。窗口用的是系统自带的 WebView2（Win11 自带；Win10 一般随 Edge 装好）。
没有 WebView2 时会自动改用浏览器打开。

AI 控制（MCP）
支持 MCP 的 AI（Claude、Cursor、Codex 等）可以直接控制这个软件。设置 → AI 控制（MCP）→ 复制配置，
粘贴进 AI 客户端的 MCP 设置就行。用的时候软件窗口要开着。

文件夹说明
  models\\    模型（自己放）
  webui\\     程序和你的数据：inputs 素材、outputs 成片、data 设置和历史
  bin\\       tela 引擎
  python\\    自带的 Python，不用另装
  ffmpeg\\    自带的 ffmpeg，截取视频、截帧用
  .updates\\  下载的更新包和回滚备份，可以不管

许可
本软件免费，仅限非商业使用。源码和新版本：https://github.com/FX-FeiHou/H3-tela-Studio
包里带的第三方组件各按各的许可：
  tela 引擎    bin\\LICENSE-tela.txt（Sfumato Source-Available Community License）
               引擎用到的第三方库见 bin\\THIRD_PARTY_NOTICES-tela.txt
  FFmpeg       ffmpeg\\LICENSE.txt（GPLv3），来源见 ffmpeg\\README.txt
  Python       python\\LICENSE.txt
  WebView2     desktop\\lib\\WebView2-LICENSE.txt
"""


def short(v):
    """对外的版本号只写两段：1.1.0 → 1.1（第三段不是 0 时照原样）。"""
    return v[:-2] if v.count(".") == 2 and v.endswith(".0") else v


def copy_tree(src: Path, dst: Path, skip=()):
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if any(part in skip or part == "__pycache__" for part in rel.parts) or p.suffix in (".pyc", ".pyo", ".log", ".tmp"):
            continue
        if p.is_dir():
            (dst / rel).mkdir(parents=True, exist_ok=True)
        else:
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst / rel)


def require_bundled_python(root: Path):
    """Fail early rather than creating a release missing its documented Python runtime."""
    executable = root / "python" / "python.exe"
    if not executable.is_file():
        raise FileNotFoundError(
            f"缺少随包发布的 Python 运行时：{executable}。"
            "请先准备 python\\python.exe，再执行完整发布打包。"
        )
    return executable


FACE_MODEL_RELATIVE = Path("assets") / "face" / "face_detection_yunet_2023mar.onnx"
FACE_MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


def require_face_model(root: Path):
    """Fail release packaging if the YuNet model is missing or is an LFS pointer/corrupt file."""
    model = root / FACE_MODEL_RELATIVE
    if not model.is_file():
        raise FileNotFoundError(f"缺少脸部模糊所需的 YuNet 模型：{model}")
    digest = hashlib.sha256(model.read_bytes()).hexdigest()
    if digest != FACE_MODEL_SHA256:
        raise ValueError(f"YuNet 人脸检测模型校验失败：{model}（SHA256={digest}）")
    return model


def copy_mobile_assets(webui_src: Path, webui_dest: Path):
    """把移动网关和独立页面带入完整 Windows 发布目录。"""
    webui_dest.mkdir(parents=True, exist_ok=True)
    gateway = webui_src / "mobile_server.py"
    if not gateway.is_file():
        raise FileNotFoundError(f"缺少移动端网关：{gateway}")
    shutil.copy2(gateway, webui_dest / gateway.name)
    mobile = webui_src / "mobile"
    if not mobile.is_dir():
        raise FileNotFoundError(f"缺少移动端页面目录：{mobile}")
    copy_tree(mobile, webui_dest / "mobile")


def copy_ffmpeg_assets(ffmpeg_bin: Path, destination: Path):
    """复制 FFmpeg 可执行文件及 shared build 所需的同目录 DLL。"""
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("ffmpeg.exe", "ffprobe.exe"):
        source = ffmpeg_bin / name
        if not source.is_file():
            raise FileNotFoundError(f"FFmpeg 目录缺少 {name}：{source}")
        shutil.copy2(source, destination / name)
    for dll in ffmpeg_bin.glob("*.dll"):
        if dll.is_file():
            shutil.copy2(dll, destination / dll.name)
    for name, output in (("LICENSE", "LICENSE.txt"), ("README.txt", "README.txt")):
        source = ffmpeg_bin.parent / name
        if source.is_file():
            shutil.copy2(source, destination / output)
        else:
            print(f"提示：{source} 不在，FFmpeg 的许可或来源说明没带上")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("output", type=Path)
    a.add_argument("--zip", action="store_true")
    a.add_argument("--ffmpeg", type=Path, help="ffmpeg 的 bin 目录；不写就用本机 PATH 里的那份")
    a.add_argument("--no-ffmpeg", action="store_true")
    a.add_argument("--refresh", action="store_true", help="这个版本还没发出去、想重做时用：在原目录上覆盖")
    a.add_argument("--no-engine", action="store_true")
    o = a.parse_args()
    require_bundled_python(ROOT)
    require_face_model(ROOT)
    version = json.loads((ROOT / "webui" / "version.json").read_text(encoding="utf-8-sig"))["version"]
    sv = short(version)
    dest = o.output.resolve() / sv / NAME
    if dest.exists() and not o.refresh:
        raise SystemExit(f"已经有这个版本的发布目录了，不覆盖：{dest}\n还没发出去想重做就加 --refresh；已经发出去的请先升 webui/version.json 的版本号。")
    dest.mkdir(parents=True, exist_ok=True)
    launcher_build.build(dest)                                   # exe + desktop/lib
    web = dest / "webui"
    web.mkdir(exist_ok=True)
    for n in ("server.py", "updater.py", "启动.bat", "version.json", "update-sources.json", "update-trust.json"):
        shutil.copy2(ROOT / "webui" / n, web / n)
    for extra in (ROOT / "webui").glob("*.py"):
        if not (web / extra.name).exists():
            shutil.copy2(extra, web / extra.name)
    copy_tree(ROOT / "webui" / "static", web / "static")
    copy_mobile_assets(ROOT / "webui", web)
    for d in ("python", "assets", "presets", "lib", "include") + (() if o.no_engine else ("bin",)):
        if (ROOT / d).is_dir():
            copy_tree(ROOT / d, dest / d)
    if not o.ffmpeg and not o.no_ffmpeg and shutil.which("ffmpeg") and shutil.which("ffprobe"):
        o.ffmpeg = Path(shutil.which("ffmpeg")).parent
    if o.no_ffmpeg:
        o.ffmpeg = None
    if o.ffmpeg:
        copy_ffmpeg_assets(o.ffmpeg, dest / "ffmpeg")
    if (dest / "bin").is_dir():
        shutil.copy2(ROOT / "third_party" / "tela-LICENSE.txt", dest / "bin" / "LICENSE-tela.txt")
        if (ROOT / "third_party" / "tela-THIRD_PARTY_NOTICES.txt").is_file():      # 0.5 以后的引擎带的第三方库声明
            shutil.copy2(ROOT / "third_party" / "tela-THIRD_PARTY_NOTICES.txt", dest / "bin" / "THIRD_PARTY_NOTICES-tela.txt")
    wl = HERE / "launcher" / "webview2" / "WebView2-LICENSE.txt"
    if wl.is_file():
        shutil.copy2(wl, dest / "desktop" / "lib" / wl.name)
    (dest / "models").mkdir(exist_ok=True)
    (dest / "models" / "把模型包解压到这里.txt").write_text(
        "把单独下载的模型包解压到这个文件夹。\n解压后这里应该有 diffusion_models、loras、text_encoders、vae 等文件夹。\n", encoding="utf-8")
    (dest / "使用说明.txt").write_text(README, encoding="utf-8")
    files = [p for p in dest.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files)
    print(json.dumps({"version": version, "dir": str(dest), "files": len(files), "mb": round(size / 2**20)}, ensure_ascii=False))
    if not o.ffmpeg:
        print("提示：没带 ffmpeg。用户电脑没装 ffmpeg 的话，截取视频、截帧、裁尾巴会失败。")
    if o.zip:
        z = o.output.resolve() / sv / f"H3-tela-Studio-Win-{sv}-full.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=5, allowZip64=True) as zf:
            for p in files:
                zf.write(p, f"{NAME}/{p.relative_to(dest).as_posix()}")
            zf.writestr(f"{NAME}/models/", "")
        print("完整包：", z, f"{z.stat().st_size // 2**20} MB")


if __name__ == "__main__":
    main()
