# -*- coding: utf-8 -*-
"""Assemble a standalone Windows 3.2 package from the official 3.0 runtime base,
the 3.2 integration source tree, and the separately built custom Tela engine."""
import json, os, shutil, subprocess, sys
from pathlib import Path

src = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
work = Path(os.environ["RUNNER_TEMP"]).resolve()
base = work / "base"
package = base / "小肥猴H3-tela Studio"
engine = work / "engine"
if not (package / "webui" / "version.json").exists():
    raise SystemExit(f"Official base package layout not found: {package}")
if not (engine / "bin" / "tela.exe").exists():
    raise SystemExit(f"Custom Tela engine not found: {engine / 'bin' / 'tela.exe'}")

# Overlay the complete 3.2 integration WebUI while preserving runtime/user-data folders.
def ignore(_directory, names):
    return {n for n in names if n in {"data", "inputs", "outputs", "cache", ".updates", "__pycache__"} or n.endswith((".pyc", ".pyo", ".log"))}
shutil.copytree(src / "webui", package / "webui", dirs_exist_ok=True, ignore=ignore)

version_data = json.loads((package / "webui" / "version.json").read_text(encoding="utf-8-sig"))
version = version_data["version"]
if version != "3.2.0":
    raise SystemExit(f"Expected 3.2.0 source, got {version}")

# Keep the official updater trust root from the 3.0 full package. Rebuild only the
# launcher executable with 3.2 version metadata; do not mint a new signing key.
trust_path = package / "webui" / "update-trust.json"
trust = json.loads(trust_path.read_text(encoding="utf-8-sig"))
modulus, exponent = trust["modulus"], trust["exponent"]
launcher = src / "tools" / "launcher"
(launcher / "UpdateTrust.cs").write_text(
    'public static class UpdateTrust { public const string PublicKey = @"<RSAKeyValue><Modulus>'
    + modulus + '</Modulus><Exponent>' + exponent + '</Exponent></RSAKeyValue>"; }\n',
    encoding="utf-8")
(launcher / "AssemblyInfo.cs").write_text(
    'using System.Reflection;\n'
    '[assembly: AssemblyTitle("小肥猴 H3-tela Studio")]\n'
    '[assembly: AssemblyDescription("小肥猴 H3-tela Studio：本地 MiniMax H3 视频生成工作台")]\n'
    '[assembly: AssemblyCompany("小肥猴 FeiHou")]\n'
    '[assembly: AssemblyProduct("小肥猴 H3-tela Studio")]\n'
    '[assembly: AssemblyCopyright("Copyright © 2026 小肥猴 FeiHou")]\n'
    f'[assembly: AssemblyVersion("{version}.0")]\n'
    f'[assembly: AssemblyFileVersion("{version}.0")]\n'
    f'[assembly: AssemblyInformationalVersion("{version}")]\n',
    encoding="utf-8")
lib = package / "desktop" / "lib"
lib.mkdir(parents=True, exist_ok=True)
for name in ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll"):
    shutil.copy2(launcher / "webview2" / name, lib / name)

csc = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
exe = package / "小肥猴H3-tela Studio.exe"
cmd = [str(csc), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/utf8output",
       f"/out:{exe}", f"/win32manifest:{launcher / 'launcher.manifest'}",
       f"/win32icon:{launcher / 'launcher.ico'}"]
for ref in ("System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
            "System.Web.Extensions.dll", "System.IO.Compression.dll", "System.IO.Compression.FileSystem.dll"):
    cmd.append(f"/reference:{ref}")
cmd += [f"/reference:{launcher / 'webview2' / 'Microsoft.Web.WebView2.Core.dll'}",
        f"/reference:{launcher / 'webview2' / 'Microsoft.Web.WebView2.WinForms.dll'}",
        f"/resource:{launcher / 'splash-mascot.png'},splash-mascot.png"]
cmd += [str(launcher / n) for n in ("AssemblyInfo.cs", "UpdateCore.cs", "UpdateTrust.cs", "Launcher.cs")]
p = subprocess.run(cmd, capture_output=True, text=True)
if p.returncode:
    raise SystemExit("Launcher compile failed:\n" + p.stdout + "\n" + p.stderr)

# Replace only the bundled engine. Keep the rest of the official runtime intact.
bin_dir = package / "bin"
if bin_dir.exists():
    shutil.rmtree(bin_dir)
shutil.copytree(engine / "bin", bin_dir)
for name in ("LICENSE", "THIRD_PARTY_NOTICES.txt", "LICENSE.LGPL-2.1"):
    candidate = engine / name
    if candidate.exists():
        shutil.copy2(candidate, bin_dir / {
            "LICENSE": "LICENSE-tela.txt",
            "THIRD_PARTY_NOTICES.txt": "THIRD_PARTY_NOTICES-tela.txt",
            "LICENSE.LGPL-2.1": "LICENSE-LGPL-2.1-tela.txt",
        }[name])
patches = sorted((src / "third_party").glob("tela-serve-preview-0.6.3.patch"))
if patches:
    shutil.copy2(patches[-1], bin_dir / "tela-modifications.patch")

note = package / "整合版说明.txt"
note.write_text(
    "小肥猴 H3-tela Studio 3.2 定制整合版\n\n"
    "包含三项定制功能：\n"
    "1. 手机局域网控制（LAN 内使用，不要求 WireGuard 或 HTTPS 证书）。\n"
    "2. 多目录模型搜索。\n"
    "3. 长视频窗口化 + Latent 二阶段采样。\n"
    "4. 续写任务自动跳过 latent 二采，续写出片后可在历史记录中单独放大。\n\n"
    "基于官方 3.2 程序文件，使用已验证的 Tela 0.6.3 Windows CUDA 12.8 / SM89 引擎（面向 RTX 4060；不含 RTX 50 系 sm_121 NVFP4 编译目标）。\n"
    "模型不包含在安装包中；请在设置中配置现有 ComfyUI models 目录。\n"
    "本包为独立目录，不会覆盖其他 H3-tela Studio 安装。\n"
    "尚需在目标 RTX 4060 机器上完成 GPU 生成与手机连接实机验证。\n",
    encoding="utf-8")
# Basic package assertions.
assert exe.exists() and (bin_dir / "tela.exe").exists()
assert (package / "webui" / "mobile" / "app.js").exists(), "Mobile web UI missing"
assert (package / "webui" / "server.py").exists()
print(json.dumps({"version": version, "package": str(package), "exe_bytes": exe.stat().st_size,
                  "tela_bytes": (bin_dir / "tela.exe").stat().st_size}, ensure_ascii=True))
