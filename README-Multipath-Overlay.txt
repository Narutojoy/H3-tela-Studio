小肥猴 H3-tela Studio 2.0.0 多模型目录增量补丁（免 Git 版）

适用范围
- Studio version.json 必须为 2.0.0。
- 本机 server.py、app.js、index.html 必须与已核验基线 SHA256 一致。
- 内置 Tela 必须为 0.5.20。
- 不重装整个 Studio，不覆盖手机端文件，不改动长视频 / latent 二阶段逻辑。
- 不包含视频元数据修复实验，不引入 WireGuard 依赖。

功能
- 设置 > 常规增加多模型目录（每行一个，按优先级排列）。
- 主模型、LoRA、文本编码器、视频 VAE、RefMod、latent 放大、ControlNet、dial 和像素超分模型跨目录扫描。
- 安装时保留原模型目录，并追加：
  C:\Users\joyna\AppData\Local\Comfy-Desktop\ComfyUI-Shared\models
  E:\0programs\comfort_ui_model
  F:\models

安装（无需安装 Git）
1. 完全退出小肥猴 Studio。
2. 解压整个补丁 ZIP。
3. 在解压目录打开 PowerShell，运行：
   powershell -ExecutionPolicy Bypass -File .\scripts\Install-Multipath.ps1 -StudioPath "E:\0programs\小肥猴H3-tela Studio-1.7"
4. 安装器先核对原始文件哈希、手机控制标记、Studio/Tela 版本、补丁文件哈希和运行库依赖；全部通过后才备份并覆盖。
5. 成功后重新启动 Studio。

备份与回滚
- 原始 server.py、app.js、tela.exe 和 settings.json 保存到：
  <Studio目录>\.multipath-backups\<时间戳>\
- 回滚命令：
  powershell -ExecutionPolicy Bypass -File .\scripts\Rollback-Multipath.ps1 -StudioPath "E:\0programs\小肥猴H3-tela Studio-1.7"
- 回滚后重新启动 Studio。

安全说明
- 不移动、复制或重命名模型权重文件。
- 不覆盖手机端文件。
- 不要求本机安装 Git；Git 仅用于 GitHub Actions 构建阶段。
- 若使用自定义 Tela 程序，安装器会停止，不会替换未被使用的 bin\tela.exe。
