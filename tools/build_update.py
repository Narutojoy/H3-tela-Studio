# -*- coding: utf-8 -*-
"""做更新包：比较两个干净的发布目录，把变了的程序文件打成签过名的更新包。

  python build_update.py --base <基线发布目录> --target <新发布目录> --output <输出目录> \\
      --url https://.../H3-tela-Studio-1.0.1-update.zip [--url 备用线路] [--notes "更新说明"] \\
      [--patch-base <上一版发布目录> --patch-url https://.../H3-tela-Studio-1.0.0-to-1.0.1-patch.zip]

产出（--output 目录）：
  H3-tela-Studio-<新版本>-update.zip      累计包：基线 → 新版本，所有不低于基线的版本都能装
  H3-tela-Studio-<旧>-to-<新>-patch.zip   小补丁包（可选）：只给正好是上一版的用户，体积最小
  update.json                             签过名的版本清单，传到各条发布线路的固定地址
  files.json                              这次改了哪些文件（自己看的）

版本号从两个目录的 webui/version.json 里读。先传更新包，确认能下载，最后再传 update.json。
"""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import zipfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEY = HERE / "private" / "update-signing-key.xml"
PRODUCT = "h3-tela-studio"
EXE = "小肥猴H3-tela Studio.exe"
EXACT = {EXE.lower(), "使用说明.txt", "webui/启动.bat", "webui/start_mobile_studio.ps1", "webui/update-sources.json", "webui/update-trust.json"}
PREFIX = ("webui/static/", "webui/mobile/", "desktop/lib/", "python/", "bin/", "presets/", "assets/", "lib/", "include/", "ffmpeg/")


def allowed(path):
    low = path.lower()
    if any(p.startswith(".") or p == "__pycache__" for p in low.split("/")) or low.endswith((".pyc", ".pyo", ".log")):
        return False
    return low in EXACT or low.startswith(PREFIX) or bool(re.fullmatch(r"webui/[^/]+\.py", low))


def digest(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sign(data):
    """用本机私钥签名，返回 {"manifest": base64, "signature": base64} 的字节。"""
    if not KEY.exists():
        raise SystemExit(f"找不到签名私钥 {KEY}。先运行 tools/launcher/build.py。")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "m.txt", Path(tmp) / "s.json"
        src.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        ps = ("$r=New-Object System.Security.Cryptography.RSACryptoServiceProvider;$r.PersistKeyInCsp=$false;"
              f"$r.FromXmlString([IO.File]::ReadAllText('{KEY}'));$b=[IO.File]::ReadAllBytes('{src}');"
              "$s=$r.SignData($b,[Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'));"
              "$e='{\"manifest\":\"'+[Convert]::ToBase64String($b)+'\",\"signature\":\"'+[Convert]::ToBase64String($s)+'\"}';"
              f"[IO.File]::WriteAllText('{dst}',$e,(New-Object Text.UTF8Encoding($false)));$r.Dispose()")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("签名失败：" + r.stderr)
        return dst.read_bytes()


def short(v):
    """对外的版本号只写两段：1.1.0 → 1.1（第三段不是 0 时照原样）。"""
    return v[:-2] if v.count(".") == 2 and v.endswith(".0") else v


def version_of(d):
    return str(json.loads((d / "webui" / "version.json").read_text(encoding="utf-8-sig"))["version"])


def program_files(d):
    out = {}
    for p in sorted(d.rglob("*")):
        if p.is_file():
            rel = p.relative_to(d).as_posix()
            if allowed(rel):
                out[rel] = p
    return out


def pack(base, target, out_zip):
    """base → target 变了的文件打成一个包。返回 (文件清单, 包大小, 包 sha256)。"""
    version, minimum = version_of(target), version_of(base)
    old, new = program_files(base), program_files(target)
    files = []
    for rel, p in new.items():
        h = digest(p)
        if rel in old and digest(old[rel]) == h:
            continue
        files.append({"path": rel, "sha256": h, "size": p.stat().st_size})
    if not files:
        raise SystemExit("没有程序文件发生变化。")
    gone = [r for r in old if r not in new]
    if gone:
        # 更新只加不删：新版本不再用的旧文件会留在用户那里，不影响运行
        print("提示：这些文件在新版本里没有了，更新不会去删用户那边的：", ", ".join(gone[:8]), "…" if len(gone) > 8 else "")
    if out_zip.exists():
        raise SystemExit(f"不覆盖已有的更新包：{out_zip}")
    manifest = {"product": PRODUCT, "version": version, "minimumVersion": minimum, "files": files}
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", sign(manifest))
        for f in files:
            z.write(new[f["path"]], "payload/" + f["path"])
    return files, out_zip.stat().st_size, digest(out_zip)


def mirrors(urls):
    def name(u, i):
        return "GitHub" if u.startswith("https://github.com/") else "Cloudflare R2" if ("img.fei-hou.net" in u or "dl.fei-hou.net" in u) else "香港服务器" if "auth.fei-hou.net" in u else f"备用线路 {i + 1}"
    return [{"id": f"source-{i + 1}", "name": name(u, i), "url": u} for i, u in enumerate(urls)]


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--base", required=True, type=Path)
    a.add_argument("--target", required=True, type=Path)
    a.add_argument("--output", required=True, type=Path)
    a.add_argument("--url", action="append", default=[])
    a.add_argument("--notes", default="程序更新。")
    a.add_argument("--patch-base", type=Path)
    a.add_argument("--patch-url", action="append", default=[])
    a.add_argument("--allow-http", action="store_true", help="只给本机自测用")
    o = a.parse_args()
    base, target = o.base.resolve(), o.target.resolve()
    version, minimum = version_of(target), version_of(base)
    vt = lambda v: tuple(int(x) for x in v.split("."))
    if vt(version) <= vt(minimum):
        raise SystemExit(f"新版本 {version} 必须比基线 {minimum} 高。先改 webui/version.json。")
    if not o.allow_http and any(not u.startswith("https://") for u in o.url + o.patch_url):
        raise SystemExit("下载地址必须是 HTTPS。")
    o.output.mkdir(parents=True, exist_ok=True)
    files, size, sha = pack(base, target, o.output / f"H3-tela-Studio-{short(version)}-update.zip")
    (o.output / "files.json").write_text(json.dumps({"version": version, "minimumVersion": minimum, "size": size, "sha256": sha, "files": files}, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"version": version, "minimumVersion": minimum, "files": len(files), "bytes": size}
    release = {"product": PRODUCT, "version": version, "minimumVersion": minimum, "date": str(date.today()), "notes": o.notes,
               "size": size, "sha256": sha, "mirrors": mirrors(o.url)}
    if o.patch_base:
        pb = o.patch_base.resolve()
        pfrom = version_of(pb)
        pf, psize, psha = pack(pb, target, o.output / f"H3-tela-Studio-{short(pfrom)}-to-{short(version)}-patch.zip")
        report["patch"] = {"from": pfrom, "files": len(pf), "bytes": psize}
        if o.patch_url and psize < size:
            release["patches"] = [{"from": pfrom, "size": psize, "sha256": psha, "mirrors": mirrors(o.patch_url)}]
    if o.url:
        (o.output / "update.json").write_bytes(sign(release))
        report["feed"] = str(o.output / "update.json")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
