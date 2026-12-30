import { Binary, BookOpen, Clock3, Database, Film, HardDrive, Image, Images, Info, KeyRound, Languages, MapPin, MessageCircle, MessagesSquare, Plug, Puzzle, ScanLine, Search, Settings } from 'lucide-react'

export const catalog = [
  { id: 'timestamp', name: '时间戳转换', description: 'Unix、Apple、FILETIME 与标准日期互转', icon: Clock3, group: 'data', local: true, legacyId: 11 },
  { id: 'sql', name: 'SQL 文档转换', description: '从 SQL 文件导出 CSV、Excel、Markdown 和 HTML', icon: Database, group: 'data', local: true },
  { id: 'coordinates', name: '经纬度定位', description: '用离线行政区边界查询坐标归属', icon: MapPin, group: 'data', local: true, legacyId: 26 },
  { id: 'translate', name: '中英翻译', description: '使用 Hy-MT2 本地模型翻译文本与文档', icon: Languages, group: 'data', local: false, legacyId: 27 },
  { id: 'zero-width', name: '零宽字符隐写', description: '编码、识别和还原文本中的零宽字符', icon: Binary, group: 'data', local: true, legacyId: 25 },
  { id: 'mnemonic-autocomplete', name: '助记词大全与自动补全', description: '在本地 BIP39 英文词表中查找和补全单词', icon: KeyRound, group: 'data', local: true, legacyId: 24 },
  { id: 'jigsaw', name: '全流程拼图', description: '智能碎块还原、批量拼接、正方形转换与拼图排序', icon: Puzzle, group: 'image', local: false, legacyId: 1 },
  { id: 'ocr-barcode', name: '二维码与 OCR 识别', description: '识别图片中的二维码、条码和文字', icon: ScanLine, group: 'image', local: false, legacyId: 13 },
  { id: 'exif', name: 'EXIF 信息查看', description: '读取图片、文档和媒体文件元数据', icon: Info, group: 'image', local: false, legacyId: 14 },
  { id: 'image-dimensions', name: '图片长宽修复', description: '检查与修复图片宽高信息', icon: Image, group: 'image', local: false, legacyId: 10 },
  { id: 'image-combine', name: '双图组合', description: '拼接、叠加、差异对比和盲水印处理', icon: Images, group: 'image', local: false, legacyId: 15 },
  { id: 'gif-extract', name: 'GIF 动图分解', description: '导出 GIF 的各帧和帧清单', icon: Film, group: 'image', local: false, legacyId: 16 },
  { id: 'lsb', name: 'LSB 提取', description: '读取图片低位通道中的数据', icon: Binary, group: 'image', local: false, legacyId: 9 },
  { id: 'global-search', name: '全局搜索', description: '按名称、类型和位置查找本地文件', icon: Search, group: 'files', local: false, legacyId: 18 },
  { id: 'aim-mount', name: 'AIM 镜像挂载', description: '使用 Arsenal Image Mounter 挂载磁盘镜像', icon: HardDrive, group: 'files', local: false, legacyId: 5 },
  { id: 'notebook', name: '做题笔记', description: '本地 Markdown 笔记、双向链接和关系图谱', icon: BookOpen, group: 'files', local: false, legacyId: 6 },
  { id: 'group-chat', name: '群聊', description: '通过局域网 WebSocket 服务进行多人聊天', icon: MessagesSquare, group: 'service', local: false, legacyId: 7 },
  { id: 'single-chat', name: '单聊', description: '通过信令服务建立 WebRTC 会话', icon: MessageCircle, group: 'service', local: false, legacyId: 8 },
  { id: 'mcp', name: 'MCP 服务', description: '查看和复制本地 HTTP 与 stdio 配置', icon: Plug, group: 'service', local: false, legacyId: 22 },
] as const

export const groups = [
  { id: 'data', name: '文本与数据', color: 'ochre' },
  { id: 'image', name: '图像与媒体', color: 'teal' },
  { id: 'files', name: '文件与磁盘', color: 'blue' },
  { id: 'service', name: '连接与服务', color: 'plum' },
] as const

export const utilityPages = [
  { id: 'settings', name: '设置', description: '主题、字体与工作区背景', icon: Settings, local: false },
  { id: 'about', name: '关于', description: '版本信息和项目纪念图片', icon: Info, local: false },
  { id: 'projects', name: '更多项目', description: '作者博客和项目链接', icon: BookOpen, local: false },
] as const

export const pages = [...catalog, ...utilityPages]
export type ToolId = (typeof pages)[number]['id']
