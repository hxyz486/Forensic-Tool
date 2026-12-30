# HXY 工具箱 v1.1.0

Windows x64 桌面工具箱，使用 Rust、Tauri、React 和 Python。安装后可直接使用全部 19 个工具，无需激活。v1.1.0 更新了本地笔记工作区，优化了大图预览、拼图、文件搜索和批量导出。

[下载安装包](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.1.0/HXY-Tool-v1.1.0-win64-setup.exe) · [发布说明与校验值](https://github.com/hxyz486/Forensic-Tool/releases/tag/v1.1.0) · [对应源码 ZIP](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.1.0/HXY-Tool-v1.1.0-source.zip) · [使用说明与图集](https://hxyz486.github.io/posts/hxy-tool.html) · [下载全部截图](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.1.0/HXY-Tool-v1.1.0-screenshots.zip)

![工具目录](docs/images/v1.0.0/overview.webp)

## 安装和使用

安装包内含 Python 运行时、OCR 组件和 Hy-MT2 1.8B 离线翻译模型。AIM 镜像挂载需要另行安装 Arsenal Image Mounter。若安装程序提示已安装更高版本，可先退出并卸载旧程序，保留个人工作区后安装本版。

下载同一版本的 [SHA-256 清单](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.1.0/HXY-Tool-1.1.0-SHA256SUMS.txt)，用 PowerShell 的 `Get-FileHash -Algorithm SHA256` 校验文件。本次发布未附 PGP 签名。

- 文字与数据工具支持时间戳转换、SQL 导出、离线定位、翻译、零宽字符处理和词表检索。
- 图像工具支持智能拼图、拼接、OCR 与条码、EXIF、尺寸修复、双图组合、GIF 拆帧和 LSB 查看。
- 文件与服务工具包括全局搜索、镜像挂载、做题笔记、局域网群聊、单聊和 MCP 服务。点击「关于」可查看版本、许可证与对应源码。

## 本地笔记

打开「做题笔记」，从左下角选择笔记库文件夹。新建文件默认使用 Markdown，原有 `.txt` 和 `.markdown` 文件仍可编辑。笔记和粘贴的图片保存在本地。输入停止约 700 毫秒后自动保存为 UTF-8。如遇外部修改，先核对内容，再选择重新加载或覆盖保存。

- 输入 `[[笔记名称]]`、`[[笔记名称|显示文字]]` 或 `[[笔记名称#标题]]`。在编辑区按住 Ctrl 单击链接，或在阅读视图直接点击。重名笔记可写库内路径。移动或改名后请同步检查引用。
- 使用 `#标签` 归类。右栏显示大纲、反向链接和出站链接。阅读视图可勾选任务，支持表格、代码块和库内图片。外部图片不会自动联网加载。
- 使用 `Ctrl+N` 新建、`Ctrl+O` 快速切换、`Ctrl+P` 打开命令面板、`Ctrl+E` 切换编辑与阅读、`Ctrl+G` 查看图谱、`Ctrl+Shift+F` 搜索全库、`Ctrl+S` 保存、`Ctrl+W` 关闭笔记标签。`Ctrl+K` 保留给工具箱搜索。

![笔记阅读](docs/images/v1.1.0/notebook.webp)

![深色分栏](docs/images/v1.1.0/notebook-dark.webp)

![关系图谱](docs/images/v1.1.0/notebook-graph.webp)

## 性能更新

- LSB 切换通道与位平面时复用已解码的图像，直接传输 PNG，合并连续点击。提取按块处理，保留原图像素和通道顺序。
- 优化智能拼图的边缘比较和候选排序、双图组合、GIF 拆帧和 PNG 尺寸修复，减少大图中间数据。
- 全局搜索仅渲染可见行和少量缓冲行。SQL 导出复用写入缓冲区，笔记库按文件变更更新链接索引。

![智能拼图](docs/images/v1.0.0/jigsaw.webp)

## 从源码构建

使用 Windows x64、Python 3.11 x64、Node.js 和 npm、Rust MSVC 工具链、Visual Studio C++ 构建工具及 WebView2。以下命令在项目根目录用 PowerShell 运行。

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -B -m unittest discover -s backend/tests
cd frontend
npm ci
npm run desktop:build
cd ..
.\start_hxy_rust.bat
```

完整功能及发行打包所需的第三方二进制、模型、壁纸和图片随本版安装包提供。安装本版后将下方路径改为实际安装位置，复制资源到源码目录。也可用 7-Zip 将安装包中的 engine 目录解压后指定其路径。依赖的实测版本见 engine/THIRD_PARTY_NOTICES/Python-packages.txt。

```powershell
$engineDir = 'E:\download\HXY 工具箱\engine'
foreach ($item in @('HXY', '壁纸纪念册', 'toolbox\everything', 'toolbox\exiftool', 'toolbox\ocr_barcode', 'toolbox\translate')) {
    $targetDir = Split-Path (Join-Path $PWD $item) -Parent
    Copy-Item -LiteralPath (Join-Path $engineDir $item) -Destination $targetDir -Recurse -Force
}
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/package_release.ps1
```

安装程序和校验清单位于 `runtime/package-v1.1.0-*/artifacts`。使用发行签名脚本时需额外安装 PGPy。常规构建直接生成 SHA-256 清单。

## 许可证

Copyright © 2026 hxyz486。HXY 自有代码依据 [GNU AGPL 第 3 版](LICENSE)（`AGPL-3.0-only`）发布，按原样提供，无任何担保。第三方模型、软件、数据和素材各自沿用原许可，详见 [第三方声明](THIRD_PARTY.md)。

[历史发布记录](https://github.com/hxyz486/Forensic-Tool/releases)
