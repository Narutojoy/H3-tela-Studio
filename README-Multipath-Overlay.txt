小肥猴 H3-tela Studio 2.0.0 多模型目录增量补丁

适用范围
- Studio version.json 必须为 2.0.0。
- 三个本机文件必须与已核验的安装基线 SHA256 完全一致（安装器会逐项核对 server.py、app.js、index.html）。该基线在 CI 中由 mobile-studio-mvp 提交 213b69f9ab689b529520026919f0f9fd0b6994f6 复现并验证。
- 安装器会严格核对 server.py、app.js、index.html 的 SHA256；与你之前提供的本机哈希一致才继续，任何一个不同都会停止，不会强行覆盖。
- 内置 Tela 必须为 0.5.20。
- 不重装整个 Studio，不覆盖手机端文件，不改动长视频 / latent 二阶段逻辑。
- 不包含视频元数据修复实验，不引入 WireGuard 依赖。

功能
1. 设置 > 常规增加多模型目录（每行一个，按优先级排列）。
2. 主模型、LoRA、文本编码器、视频 VAE、RefMod、latent 放大、ControlNet、dial 和像素超分模型跨目录扫描。
3. 额外模型根目录通过 TELA_MODEL_PATHS 传给补丁版 Tela。
4. 安装时保留现有模型目录，并追加：
   C:\Users\joyna\AppData\Local\Comfy-Desktop\ComfyUI-Shared\models
   E:\0programs\comfort_ui_model
   F:\models

安装
1. 完全退出小肥猴 Studio。
2. 解压整个补丁 ZIP。
3. 在 PowerShell 运行：
   powershell -ExecutionPolicy Bypass -File .\scripts\Install-Multipath.ps1 -StudioPath "E:\0programs\小肥猴H3-tela Studio-1.7"
4. 安装器先核对三个本机文件的 SHA256 与 mobile-studio-mvp 基线完全一致，再在临时目录预演全部补丁。补丁上下文必须全部匹配，才会备份和修改正式文件。
5. 安装器核对 Studio 2.0.0、Tela 0.5.20、自定义引擎设置和 DLL 依赖。检查失败会停止。
6. 成功后重新启动 Studio。

备份与回滚
- 原始 server.py、app.js、tela.exe 和 settings.json 保存到：
  <Studio目录>\.multipath-backups\<时间戳>\
- 回滚命令：
  powershell -ExecutionPolicy Bypass -File .\scripts\Rollback-Multipath.ps1 -StudioPath "E:\0programs\小肥猴H3-tela Studio-1.7"
- 可用 -BackupPath 指定某次备份目录。
- 回滚后重新启动 Studio。

安全说明
- 不移动、复制或重命名模型权重文件。
- 保留原有 models_dir 作为第一优先级，然后追加三个目录。
- 若设置里使用自定义 Tela 程序，安装器会停止，不会替换未被使用的 bin\tela.exe。
- 安装器需要 Windows Git 的 git apply。补丁不匹配时，正式安装文件不会被改动。
