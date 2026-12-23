# HXY 工具箱 v1.0.0

Windows x64 桌面工具箱，使用 Rust、Tauri、React 和 Python。安装后可直接使用全部 19 个工具，无需激活。2026 年 12 月 23 日发布的开源版沿用 v1.0.0 标签，替换了 6 月 16 日的同名版本。

[下载安装包](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.0.0/HXY-Tool-v1.0.0-win64-setup.exe) · [发布说明与签名](https://github.com/hxyz486/Forensic-Tool/releases/tag/v1.0.0) · [对应源码 ZIP](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.0.0/HXY-Tool-v1.0.0-source.zip) · [使用说明与图集](https://hxyz486.github.io/posts/hxy-tool.html) · [下载全部截图](https://github.com/hxyz486/Forensic-Tool/releases/download/v1.0.0/HXY-Tool-v1.0.0-screenshots.zip)

![工具目录](docs/images/v1.0.0/overview.webp)

## 安装和使用

安装包约 1.41 GB，内含 Python 运行时、OCR 组件和 Hy-MT2 1.8B 离线翻译模型。AIM 镜像挂载需要另行安装 Arsenal Image Mounter。若安装程序提示已安装更高版本，可先退出并卸载旧程序，保留个人工作区后安装本版。

安装包 SHA-256 为 `22127662f33c3b49910d6d65106706922c5240ad4d3e49ee751b8724317857d4`。发行清单签名公钥指纹为 `0C8FA55396F256282194542D7656D4CB3357D9B7`。

- 文字与数据工具支持时间戳转换、SQL 导出、离线定位、翻译、零宽字符处理和词表检索。
- 图像工具支持智能拼图、拼接、OCR 与条码、EXIF、尺寸修复、双图组合、GIF 拆帧和 LSB 查看。
- 文件与服务工具包括全局搜索、镜像挂载、做题笔记、局域网群聊、单聊和 MCP 服务。做题笔记以纯文本编辑，新文件默认为 TXT。
- 本版移除了 SSH 及其历史记录功能。点击「关于」可查看版本、许可证与对应源码。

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

安装程序和校验清单位于 `runtime/package-v1.0.0-*/artifacts`。使用发行签名脚本时需额外安装 PGPy。常规构建直接生成 SHA-256 清单。

## 许可证

Copyright © 2026 hxyz486。HXY 自有代码依据 [GNU AGPL 第 3 版](LICENSE)（`AGPL-3.0-only`）发布，按原样提供，无任何担保。第三方模型、软件、数据和素材各自沿用原许可，详见 [第三方声明](THIRD_PARTY.md)。

[历史发布记录](https://github.com/hxyz486/Forensic-Tool/releases)
