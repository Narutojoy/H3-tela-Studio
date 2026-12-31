# -*- coding: utf-8 -*-
"""编译启动器 exe（用系统自带的 .NET Framework 4 编译器，不用装别的）。

python build.py            编译到项目根目录：小肥猴H3-tela Studio.exe
python build.py <目录>     编译到别的目录（打发布包、测试时用）

第一次运行会生成更新签名密钥 tools/private/update-signing-key.xml。
这把私钥只留在本机：丢了或换了，已经发出去的客户端就再也认不了新的更新包。
"""
import base64
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent                       # .../H3-tela
PRIVATE = HERE.parent / "private"
KEY = PRIVATE / "update-signing-key.xml"
EXE = "小肥猴H3-tela Studio.exe"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
WV2 = HERE / "webview2"                         # Microsoft.Web.WebView2.*.dll + WebView2Loader.dll
WV2_FILES = ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll")


def ps(script):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("PowerShell 出错：" + r.stderr)
    return r.stdout.strip()


def ensure_key():
    PRIVATE.mkdir(parents=True, exist_ok=True)
    if not KEY.exists():
        ps("$r=New-Object System.Security.Cryptography.RSACryptoServiceProvider(3072);$r.PersistKeyInCsp=$false;"
           f"[IO.File]::WriteAllText('{KEY}',$r.ToXmlString($true),(New-Object Text.UTF8Encoding($false)));$r.Dispose()")
        print("已生成更新签名密钥：", KEY)
    xml = KEY.read_text(encoding="utf-8")
    mod, exp = re.search(r"<Modulus>(.+?)</Modulus>", xml).group(1), re.search(r"<Exponent>(.+?)</Exponent>", xml).group(1)
    public = f"<RSAKeyValue><Modulus>{mod}</Modulus><Exponent>{exp}</Exponent></RSAKeyValue>"
    (HERE / "UpdateTrust.cs").write_text('public static class UpdateTrust { public const string PublicKey = @"' + public + '"; }\n', encoding="utf-8")
    # 后台（Python）验清单签名用的公钥。真正把关的是 exe 里编进去的那份，这份被改了也装不进东西。
    trust = ROOT / "webui" / "update-trust.json"
    trust.write_text(json.dumps({"modulus": mod, "exponent": exp}, indent=2), encoding="utf-8")
    assert len(base64.b64decode(mod)) == 384


def write_info():
    """exe 的文件信息（公司、产品、版本、描述）。没有这些、版本号 0.0.0.0 的未签名 exe 容易被杀毒软件当成木马。版本号跟 webui/version.json 走。"""
    v = json.loads((ROOT / "webui" / "version.json").read_text(encoding="utf-8-sig"))["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", v), v
    (HERE / "AssemblyInfo.cs").write_text(
        "using System.Reflection;\n"
        '[assembly: AssemblyTitle("小肥猴 H3-tela Studio")]\n'
        '[assembly: AssemblyDescription("小肥猴 H3-tela Studio：本地 MiniMax H3 视频生成工作台")]\n'
        '[assembly: AssemblyCompany("小肥猴 FeiHou")]\n'
        '[assembly: AssemblyProduct("小肥猴 H3-tela Studio")]\n'
        '[assembly: AssemblyCopyright("Copyright © 2026 小肥猴 FeiHou")]\n'
        f'[assembly: AssemblyVersion("{v}.0")]\n'
        f'[assembly: AssemblyFileVersion("{v}.0")]\n'
        f'[assembly: AssemblyInformationalVersion("{v}")]\n', encoding="utf-8")
    return v


def build(dest: Path):
    ensure_key()
    ver = write_info()
    lib = dest / "desktop" / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    for n in WV2_FILES:
        if not (WV2 / n).exists():
            raise SystemExit(f"缺少 {WV2 / n}")
        if not (lib / n).exists() or (lib / n).stat().st_size != (WV2 / n).stat().st_size:
            shutil.copy2(WV2 / n, lib / n)
    out = dest / EXE
    cmd = [str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/utf8output", f"/out:{out}",
           f"/win32manifest:{HERE / 'launcher.manifest'}", f"/win32icon:{HERE / 'launcher.ico'}"]
    cmd += [f"/reference:{n}" for n in ("System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
                                         "System.Web.Extensions.dll", "System.IO.Compression.dll", "System.IO.Compression.FileSystem.dll")]
    cmd += [f"/reference:{WV2 / WV2_FILES[0]}", f"/reference:{WV2 / WV2_FILES[1]}"]
    cmd += [f"/resource:{HERE / 'splash-mascot.png'},splash-mascot.png"]              # 启动画面的头像，编进 exe
    cmd += [str(HERE / n) for n in ("AssemblyInfo.cs", "UpdateCore.cs", "UpdateTrust.cs", "Launcher.cs")]
    r = subprocess.run(cmd, capture_output=True)
    msg = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    if r.returncode:
        raise SystemExit("编译失败：\n" + msg)
    if msg:
        print(msg)
    print("已编译：", out, f"{out.stat().st_size // 1024} KB", "版本", ver)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT)
