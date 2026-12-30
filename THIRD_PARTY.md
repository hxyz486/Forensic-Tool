# HXY 工具箱与第三方组件

Copyright © 2026 hxyz486

HXY 工具箱自有代码按 GNU Affero General Public License 第 3 版（AGPL-3.0-only）发布，完整条款见同目录 LICENSE。软件按原样提供，无任何担保。下载对应源码和构建说明请访问 https://github.com/hxyz486/Forensic-Tool/tree/v1.1.1 。

第三方组件和素材各自沿用原许可和版权声明。

- 拼图算法 gaps © 2017 Nemanja Milićević，MIT 许可全文见 toolbox/gaps-main/LICENSE。
- 腾讯 Hy-MT2-1.8B GGUF 离线翻译模型的 Apache-2.0 许可、来源和校验值见源码 docs/third_party/Hy-MT2 或安装目录 engine/THIRD_PARTY_NOTICES/Hy-MT2。
- 安装目录 engine/python/LICENSE.txt 为 Python 许可。Python 包清单见 engine/THIRD_PARTY_NOTICES/Python-packages.txt，组件随附声明位于 python/Lib/site-packages 和 toolbox/ocr_barcode/vendor。
- 文件搜索使用 voidtools Everything 和 es，见 https://www.voidtools.com/ 。元数据读取使用 Phil Harvey 的 ExifTool，见 https://exiftool.org/ 。
- 只读镜像解析使用 Fox-IT 的 Dissect 系列组件（AGPL-3.0-or-later），源码见 https://github.com/fox-it/dissect.target 及相应 dissect.* 项目。可选盘符功能调用用户另行安装的 Dokan 2，见 https://github.com/dokan-dev/dokany 。本软件不分发 Dokan 驱动或 DLL。
- Rust 和前端依赖版本见 frontend/src-tauri/Cargo.lock 与 frontend/package-lock.json。桌面端基于 Tauri、React，使用 Lucide 图标及 Shoelace 组件。
- 笔记编辑器使用 CodeMirror、Lezer、react-markdown、remark-gfm、unist-util-visit 和 D3 Force。前端生产依赖的许可声明见 docs/third_party/frontend.txt 或安装目录 engine/THIRD_PARTY_NOTICES/frontend.txt。
- 地图边界来自 DataV.GeoAtlas，处理说明见 frontend/src/data/china-city-boundaries-source.md。英文单词表采用 BIP39 英文词表。图片、壁纸和图标的版权归各自权利人所有。
