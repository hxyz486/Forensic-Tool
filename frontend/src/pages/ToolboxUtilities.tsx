import { IntegerInput } from '../IntegerInput'
import { API_BASE, waitForNativeApi } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { BIP39_ENGLISH_WORDS } from '../data/bip39English'


type Mode = 'lsb' | 'image-dimensions' | 'timestamp' | 'ocr-barcode' | 'exif' | 'image-combine' | 'gif-extract' | 'mnemonic-autocomplete'


interface Props {
  onBack: () => void
  mode: Mode
  embedded?: boolean
}

interface ToolStatus {
  available: boolean
  root: string
  exe: string
  runtime_dir?: string
  version?: string
  message: string
  vendor?: string
  barcode_engine?: string
  ocr_engine?: string
  resources?: Record<string, boolean>
  supported_protocols?: string[]
  supported_ocr_formats?: string[]
}


async function pickFile(kind: string) {
  const api = await waitForNativeApi()
  if (api?.choose_file) return await api.choose_file(kind)
  return api?.choose_any_file ? await api.choose_any_file() : ''
}

async function pickSave(defaultName = '') {
  const api = await waitForNativeApi()
  return api?.choose_save_file ? await api.choose_save_file(defaultName) : ''
}

async function pickFolder() {
  const api = await waitForNativeApi()
  return api?.choose_folder ? await api.choose_folder() : ''
}

function parseJsonError(data: unknown) {
  if (data && typeof data === 'object' && 'detail' in data) return String((data as any).detail)
  if (data && typeof data === 'object' && 'message' in data) return String((data as any).message)
  return JSON.stringify(data)
}

function fmtBytes(size?: number | null) {
  if (!size || size <= 0) return ''
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = size
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`
}

function previewUrl(path: string, version: number) {
  return `${API_BASE}/api/images/preview?path=${encodeURIComponent(path)}&t=${version}`
}

// Reselecting the same file should reload it. Unrelated form edits should not.
function useImageInput() {
  const [image, setImage] = useState({ path: '', version: 0 })
  return [image.path, (path: string) => setImage({ path, version: Date.now() }), previewUrl(image.path, image.version)] as const
}

const GPS_EXIF_KEYS = new Set(['Composite:GPSLatitude', 'Composite:GPSLongitude', 'Composite:GPSPosition'])

function trimDmsNumber(value: string) {
  const numberValue = Number(value)
  if (!Number.isFinite(numberValue)) return value
  return Number.isInteger(numberValue) ? String(numberValue) : String(Number(numberValue.toFixed(4)))
}

function formatGpsDms(value: unknown) {
  return String(value).replace(
    /(-?\d+(?:\.\d+)?)\s*(?:deg|°)\s*(\d+(?:\.\d+)?)\s*(?:'|′)\s*(\d+(?:\.\d+)?)\s*(?:"|″)?\s*([NSEW])/gi,
    (_match, degrees, minutes, seconds, direction) =>
      `${trimDmsNumber(degrees)}°${trimDmsNumber(minutes)}′${trimDmsNumber(seconds)}″${String(direction).toUpperCase()}`,
  )
}

function formatExifValue(key: string, value: unknown) {
  if (GPS_EXIF_KEYS.has(key)) return formatGpsDms(value)
  return String(value)
}

const EXIF_GROUP_LABELS: Record<string, string> = {
  System: '文件',
  File: '文件',
  EXIF: '拍摄参数',
  ExifIFD: '拍摄参数',
  IFD0: '图像',
  GPS: 'GPS',
  GPSInfo: 'GPS',
  Composite: '综合',
  XMP: 'XMP',
  JFIF: '格式',
  ICC_Profile: '色彩',
  MakerNotes: '厂商',
  Apple: 'Apple',
  Canon: 'Canon',
  Nikon: 'Nikon',
  Sony: 'Sony',
  QuickTime: '媒体',
}

function exifMetaLabel(row: any) {
  const label = String(row?.label || row?.tag || row?.key || '').trim()
  const group = String(row?.group || '').trim()
  if (group && label) return `${EXIF_GROUP_LABELS[group] || group} / ${label}`
  if (label) return label
  if (row?.key) return String(row.key)
  return undefined
}

function formatUtcTimezoneOption(totalMinutes: number) {
  const sign = totalMinutes >= 0 ? '+' : '-'
  const absolute = Math.abs(totalMinutes)
  const hours = Math.floor(absolute / 60).toString().padStart(2, '0')
  const minutes = (absolute % 60).toString().padStart(2, '0')
  return `UTC${sign}${hours}:${minutes}`
}

const UTC_TIMEZONE_OPTIONS = Array.from(
  { length: ((14 * 60) - (-12 * 60)) / 15 + 1 },
  (_, index) => formatUtcTimezoneOption(-12 * 60 + index * 15),
)

const TIMESTAMP_INPUT_TYPE_LABELS: Record<string, string> = {
  auto: '自动识别',
  apple_auto: 'iOS / Apple 自动识别单位',
  apple: 'iOS / Apple 秒（2001 起点）',
  apple_ms: 'iOS / Apple 毫秒',
  apple_us: 'iOS / Apple 微秒',
  apple_ns: 'iOS / Apple 纳秒',
  unix: 'Unix 秒',
  unix_ms: 'Unix 毫秒',
  unix_us: 'Unix 微秒',
  unix_ns: 'Unix 纳秒',
  windows_filetime: 'Windows FILETIME',
  webkit: 'Chrome / WebKit',
  iso: 'ISO / 日期字符串',
}

type PreviewRow = {
  label: string
  value: unknown
  meta?: string
}

type PreviewSection = {
  id: string
  title: string
  badge?: string
  count?: number
  rows: PreviewRow[]
  note?: string
}

type PreviewSummaryCard = {
  label: string
  value: unknown
  meta?: string
}

type ResultPopupMode = Extract<Mode, 'timestamp' | 'ocr-barcode' | 'exif'>

type ResultDialogPayload = {
  title: string
  subtitle: string
  summaryCards: PreviewSummaryCard[]
  sections: PreviewSection[]
  emptyText: string
}

function hasPreviewValue(value: unknown) {
  if (value === null || value === undefined) return false
  if (typeof value === 'string') return value.trim().length > 0
  if (Array.isArray(value)) return value.length > 0
  return true
}

function formatPreviewValue(value: unknown): string {
  if (!hasPreviewValue(value)) return '—'
  if (Array.isArray(value)) return value.map(item => formatPreviewValue(item)).join(' / ')
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value, null, 2)
    } catch {
      return String(value)
    }
  }
  return String(value)
}

function buildTimestampSummaryCards(data: any): PreviewSummaryCard[] {
  if (!data || typeof data !== 'object') return []
  return [
    {
      label: '实际采用类型',
      value: TIMESTAMP_INPUT_TYPE_LABELS[data.input_type] || data.input_type || '自动识别',
      meta: data.input || '原始输入',
    },
    {
      label: 'UTC 时间',
      value: data.utc,
      meta: '统一时间基线',
    },
    {
      label: '目标时区',
      value: data.local,
      meta: data.timezone || 'UTC+00:00',
    },
  ].filter(item => hasPreviewValue(item.value))
}

function buildTimestampSections(data: any): PreviewSection[] {
  if (!data || typeof data !== 'object') return []
  const sections: PreviewSection[] = [
    {
      id: 'timestamp-standard',
      title: '标准时间',
      badge: 'TIME',
      rows: [
        { label: '原始输入', value: data.input },
        {
          label: '实际采用类型',
          value: TIMESTAMP_INPUT_TYPE_LABELS[data.input_type] || data.input_type || '自动识别',
        },
        { label: '选择的类型', value: TIMESTAMP_INPUT_TYPE_LABELS[data.requested_type] || data.requested_type },
        { label: '时间起点（UTC）', value: data.epoch },
        { label: 'UTC 时间', value: data.utc },
        { label: '目标时区时间', value: data.local, meta: data.timezone || 'UTC+00:00' },
      ],
      note: data.detection_note,
    },
    {
      id: 'timestamp-unix',
      title: 'Unix 时间戳',
      badge: 'UNIX',
      rows: [
        { label: '秒', value: data.unix_seconds },
        { label: '毫秒', value: data.unix_milliseconds },
        { label: '微秒', value: data.unix_microseconds },
        { label: '纳秒', value: data.unix_nanoseconds },
      ],
      note: data.precision_note,
    },
    {
      id: 'timestamp-apple',
      title: 'iOS / Apple 时间戳',
      badge: 'APPLE',
      rows: [
        { label: '秒', value: data.apple_seconds },
        { label: '毫秒', value: data.apple_milliseconds },
        { label: '微秒', value: data.apple_microseconds },
        { label: '纳秒', value: data.apple_nanoseconds },
      ],
      note: 'Apple/Cocoa（NSDate / CFAbsoluteTime）从 2001-01-01 00:00:00 UTC 起算。',
    },
    {
      id: 'timestamp-forensics',
      title: '取证兼容格式',
      badge: 'DFIR',
      rows: [
        { label: 'Windows FILETIME', value: data.windows_filetime },
        { label: 'Chrome / WebKit', value: data.chrome_webkit },
      ],
      note: '适合与注册表、浏览器、事件日志和文件系统时间字段互相校对。',
    },
  ]
  return sections
    .map(section => ({
      ...section,
      rows: section.rows.filter(row => hasPreviewValue(row.value)),
    }))
    .filter(section => section.rows.length > 0)
    .map(section => ({ ...section, count: section.rows.length }))
}

function buildExifPreviewSections(data: any): PreviewSection[] {
  if (!data || typeof data !== 'object' || !Array.isArray(data.sections)) return []
  return data.sections
    .map((section: any) => ({
      id: String(section.id || section.title || 'section'),
      title: String(section.title || '未分组信息'),
      badge: section.badge ? String(section.badge) : undefined,
      note: section.title === 'GPS 信息' ? '坐标与拍摄位置相关字段会优先显示在这里。' : undefined,
      count: Array.isArray(section.rows) ? section.rows.length : 0,
      rows: Array.isArray(section.rows)
        ? section.rows
            .filter((row: any) => hasPreviewValue(row?.value))
            .map((row: any) => ({
              label: String(row.label || row.tag || row.key || '字段'),
              value: formatExifValue(String(row.key || row.label || ''), row.value),
              meta: exifMetaLabel(row),
            }))
        : [],
    }))
    .filter((section: PreviewSection) => section.rows.length > 0)
}

function renderPreviewSummaryCards(cards: PreviewSummaryCard[]) {
  if (!cards.length) return null
  return (
    <div className="toolbox-preview-summary-grid">
      {cards.map((card, index) => (
        <div className="toolbox-preview-summary-card" key={`${card.label}-${index}`}>
          <span>{card.label}</span>
          <strong>{formatPreviewValue(card.value)}</strong>
          {card.meta ? <small>{card.meta}</small> : null}
        </div>
      ))}
    </div>
  )
}

function renderPreviewSections(sections: PreviewSection[], emptyText: string) {
  if (!sections.length) {
    return <div className="toolbox-preview-empty">{emptyText}</div>
  }
  return (
    <div className="toolbox-preview-sections">
      {sections.map(section => (
        <article className="toolbox-preview-section" key={section.id}>
          <div className="toolbox-preview-section-head">
            <div className="toolbox-preview-section-title-wrap">
              <h4 className="toolbox-preview-section-title">{section.title}</h4>
              {section.note ? <p className="toolbox-preview-section-note">{section.note}</p> : null}
            </div>
            <div className="toolbox-preview-section-meta">
              {section.badge ? <span className="toolbox-preview-badge">{section.badge}</span> : null}
              {typeof section.count === 'number' ? <span className="toolbox-preview-count">{section.count} 项</span> : null}
            </div>
          </div>
          <div className="toolbox-preview-table">
            {section.rows.map((row, index) => (
              <div className="toolbox-preview-row" key={`${section.id}-${row.label}-${index}`}>
                <div className="toolbox-preview-label">{row.label}</div>
                <div className="toolbox-preview-value">
                  <strong>{formatPreviewValue(row.value)}</strong>
                  {row.meta ? <small className="toolbox-preview-value-meta">{row.meta}</small> : null}
                </div>
              </div>
            ))}
          </div>
        </article>
      ))}
    </div>
  )
}

function renderToolboxConsole(title: string, content: string, emptyText: string, accent: 'mint' | 'amber' | 'violet' = 'mint') {
  const value = content && content.trim() ? content : emptyText
  return (
    <section className={`toolbox-console-shell is-${accent}`}>
      <div className="toolbox-console-head">
        <div>
          <h4>{title}</h4>
          <p>{accent === 'amber' ? '执行过程 / 调用摘要' : accent === 'violet' ? '结构化结果 / 原始回显' : '命令投影 / 终端风格显示'}</p>
        </div>
      </div>
      <pre className="toolbox-console-body">{value}</pre>
    </section>
  )
}

function renderPreviewResultShell(
  title: string,
  summaryCards: PreviewSummaryCard[],
  sections: PreviewSection[],
  emptyText: string,
  note?: string,
) {
  return (
    <section className="toolbox-result-shell">
      <div className="toolbox-result-head">
        <div>
          <h3>{title}</h3>
          <p>按信息分组展示，便于直接浏览，不再只看原始文本。</p>
        </div>
      </div>
      <div className="toolbox-result-body">
        {renderPreviewSummaryCards(summaryCards)}
        {renderPreviewSections(sections, emptyText)}
        {note ? <div className="toolbox-preview-note">{note}</div> : null}
      </div>
    </section>
  )
}

function buildSimpleSummaryCards(items: Array<{ label: string; value: unknown; meta?: string }>): PreviewSummaryCard[] {
  return items.filter(item => hasPreviewValue(item.value))
}

const TITLES: Record<Mode, { title: string; desc: string; source: string }> = {
  lsb: {
    title: 'LSB 提取',
    desc: '从图片最低有效位提取隐藏数据，适合 CTF/取证中的基础隐写排查。',
    source: '自写：Pillow 读取像素，后端按通道和 bit 位提取。',
  },
  'image-dimensions': {
    title: '图片长宽修复',
    desc: 'PNG 直接修复 IHDR；JPG/JPEG 可修改 SOF 宽高字段。',
    source: '自写：PNG/JPG 头部字段修复，非 PNG/JPG 使用 Pillow 重采样。',
  },
  timestamp: {
    title: '时间戳转换',
    desc: 'Unix、Windows FILETIME、Chrome/WebKit 和 ISO 时间互相转换。',
    source: '自写：Python datetime/timezone 转换。',
  },
  'ocr-barcode': {
    title: '二维码与OCR识别',
    desc: '识别图片中的二维码、条码和文字内容，支持常见图片格式。',
    source: '自写：本软件提供识别入口、结果展示与后端封装；二维码/条码使用 ZXing-C++ 和 OpenCV，OCR 使用 RapidOCR ONNXRuntime，依赖内置在 toolbox/ocr_barcode。',
  },
  exif: {
    title: 'EXIF 信息查看',
    desc: '读取图片、文档和媒体文件的 EXIF、相机、时间、GPS 与文件元数据。',
    source: '开源项目：ExifTool；本软件提供检测、调用和结果展示入口，工具内置在 toolbox/exiftool。',
  },
  'image-combine': {
    title: '双图组合',
    desc: '两张图片左右/上下拼接、透明叠加或差异对比，适合对比、取证展示和报告配图。',
    source: '自写：Pillow 读取两张图片，按组合模式输出新图片。',
  },
  'gif-extract': {
    title: 'GIF 动图分解',
    desc: '把 GIF 动图拆成逐帧图片，导出 PNG/WebP/JPG 并生成帧清单。',
    source: '自写：Pillow ImageSequence 逐帧读取并导出。',
  },
  'mnemonic-autocomplete': {
    title: '2048 助记词大全与自动补全',
    desc: '输入钱包助记词残缺单词，本地 BIP39 English 2048 词表自动补全。',
    source: '自写：前端内置官方 BIP39 English 2048 词表，只做本地离线补全，不保存、不联网、不派生钱包地址。',
  },
}

const GUIDES: Record<Mode, { title: string; items: string[] }[]> = {
  lsb: [
    { title: '操作流程', items: ['第一步：点击“加载图像”选择要分析的图片，或把图片拖到中间区域。', '第二步：从左侧选择通道和 bit 位，先用位平面预览判断是否有可疑隐藏数据。', '第三步：在右侧设置 LSB/MSB、顺序/逆序、最大字节数和输出文件名。', '第四步：点击“开始提取”，查看文本/HEX 预览；需要落盘时点击“导出数据”。'] },
    { title: '位平面预览', items: ['加载图片后，点击左侧 R/G/B/A 通道中的 bit 编号会立即生成位平面预览。', '常见隐写优先查看 RGB 的 bit 0，也可以切换 LSB/MSB 顺序。'] },
    { title: '提取与导出', items: ['设置最大字节和输出文件名后点击“开始提取”。', '点击“导出”会让你选择一个文件夹，并把提取出的二进制数据保存到该目录。'] },
  ],
  'image-dimensions': [
    { title: '操作流程', items: ['第一步：选择疑似宽高异常的 PNG/JPG 图片。', '第二步：点击“读取尺寸”，查看头部尺寸、解码尺寸和推荐修复值。', '第三步：确认或手动填写宽度、高度和输出路径。', '第四步：点击“修复/改写尺寸”，右侧查看 JSON 与图片预览。'] },
    { title: 'PNG 修复', items: ['选择损坏 PNG 后先读取尺寸，再填写正确宽高。', 'PNG 会直接修复 IHDR 宽高字段。'] },
    { title: 'JPG/其它图片', items: ['JPG/JPEG 会尝试改写 SOF 宽高字段。', '其它格式会通过 Pillow 重新采样输出。'] },
  ],
  timestamp: [
    { title: '操作流程', items: ['第一步：粘贴 Unix、iOS / Apple、FILETIME、Chrome/WebKit 或 ISO 时间字符串。', '第二步：按数据来源选择输入类型；Apple/Cocoa 时间请选择 iOS / Apple。', '第三步：确认目标 UTC 时区，默认 UTC+08:00。', '第四步：点击“转换”，结果窗口会显示实际采用类型、时间起点、UTC 和目标时区时间。'] },
    { title: 'iOS 时间', items: ['Apple/Cocoa（NSDate / CFAbsoluteTime）从 2001-01-01 UTC 起算，常见单位为秒，也支持毫秒、微秒和纳秒。', '例如 766545003 按 Apple 秒转换为北京时间 2025-04-17 09:10:03；按 Unix 秒则是 1994 年。', 'iOS 数据也可能使用 Unix 时间，应根据字段定义选择起点。'] },
    { title: '自动识别', items: ['自动识别根据位数推测单位，结果会标明实际采用类型。', '单凭数字无法区分 Unix 和 Apple 起点；已知是 Apple/Cocoa 时间时可选择“iOS / Apple 自动识别单位”，或直接选择具体单位。'] },
    { title: '取证换算', items: ['默认输出 UTC+08:00 与 UTC 时间。', '目标时区使用 UTC±HH:MM 格式，可改偏移做跨时区时间线核对。'] },
  ],
  'ocr-barcode': [
    { title: '操作流程', items: ['第一步：选择需要识别的图片。', '第二步：按需求勾选“二维码/条码识别”和“OCR 文字识别”。', '第三步：确认依赖检测状态正常后点击“开始识别”。', '第四步：右侧分别查看条码内容、OCR 文本和完整 JSON。'] },
    { title: '二维码/条码', items: ['选择图片后勾选“二维码/条码识别”，点击开始识别。', '支持 QRCode、DataMatrix、PDF417、Aztec、EAN、Code128 等常见协议。'] },
    { title: 'OCR 文字', items: ['勾选“OCR 文字识别”后会识别图片文字。', '支持 jpg、jpeg、png、webp、bmp、tif、tiff 等格式。'] },
  ],
  exif: [
    { title: '操作流程', items: ['第一步：选择图片、文档、视频或其它需要检查元数据的文件。', '第二步：确认命令投影中的 ExifTool 调用路径。', '第三步：点击“读取 EXIF / 元数据”。', '第四步：先看摘要字段，再复制完整 JSON 做报告或复核。'] },
    { title: '读取元数据', items: ['选择图片、文档或媒体文件后点击读取。', '结果会优先显示常见字段，并保留完整 JSON 方便复制。'] },
    { title: '常见字段', items: ['重点关注拍摄时间、GPS、设备型号、文件大小和 MIME 类型。', 'GPS 字段若存在，可用于定位拍摄位置。'] },
  ],
  'image-combine': [
    { title: '操作流程', items: ['第一步：分别选择图片 A 和图片 B。', '第二步：选择拼接、叠加、差异、按位运算、交错、通道混合或盲水印模式。', '第三步：普通组合按需要调整对齐、背景色和透明度；交错模式设置像素块大小；盲水印模式确认 seed、alpha 和 oldseed。', '第四步：点击“开始处理”，右侧查看输出路径、尺寸和预览。'] },
    { title: '盲水印流程', items: ['盲水印嵌入：图片 A 是原图，图片 B 是水印图，输出带盲水印图片。', '盲水印提取：图片 A 是原图，图片 B 是带水印图，必须尺寸一致。', '参考 BlindWaterMark-master 的傅里叶域算法；Python2 兼容样本可勾选 oldseed。'] },
    { title: '模式说明', items: ['左右/上下拼接会保留两张图原始尺寸，空白区域用背景色填充。', '按位 XOR/AND/OR 适合检查异或图、掩码图、隐藏位特征。', '行/列/棋盘交错适合复原被拆分或交织的图片。', '通道混合会取图片 A 的 R 通道和图片 B 的 G/B 通道。', '盲水印提取需要原图参与，不属于无原图盲提。'] },
  ],
  'gif-extract': [
    { title: '操作流程', items: ['第一步：选择 GIF 动图文件。', '第二步：选择输出目录、帧名前缀和导出格式。', '第三步：按需求设置抽帧间隔和最大帧数；留空或 0 表示不限。', '第四步：点击“分解 GIF”，右侧会显示帧清单和 manifest 报告路径。'] },
    { title: '输出说明', items: ['默认输出到 outputs/toolbox/gif_frames/原文件名。', '每一帧会记录原始帧号、持续时间、宽高和输出路径。', '需要保留透明背景时优先选择 PNG 或 WebP。'] },
  ],
  'mnemonic-autocomplete': [
    { title: '操作流程', items: ['第一步：输入残缺助记词单词，一行一个，也可以用空格、逗号或分号分隔。', '第二步：能唯一补全的词会按“片段->完整词”输出，已经是完整 BIP39 单词的会保持原样。', '第三步：多个候选时在候选区点选目标单词，右侧复制区会立即更新。', '第四步：点击“复制结果”拿到干净文本，适合继续人工核对。'] },
    { title: '匹配规则', items: ['使用官方 BIP39 English 2048 词表，按 1-2048 原始顺序标注索引。', '优先精确匹配，再按前缀匹配；也支持 `*` 表示任意字符、`?` 表示单个字符。', '唯一匹配才自动改写为箭头格式，多候选或无匹配时保持原词，避免误补。'] },
    { title: '安全边界', items: ['本功能只做本地词表补全，不保存输入、不联网、不派生种子、不查询余额。', '复制前请人工确认每个候选；完整助记词属于敏感信息，不建议在联网环境或不可信设备上处理。'] },
  ],
}

type MnemonicMatchKind = 'exact' | 'prefix' | 'wildcard' | 'fuzzy' | 'contains'

type MnemonicCompletion = {
  input: string
  word: string
  index: number
  kind: MnemonicMatchKind
}

type MnemonicLineResult = {
  input: string
  completions: MnemonicCompletion[]
  selected?: MnemonicCompletion
  output: string
  status: 'exact' | 'unique' | 'multiple' | 'none'
}

const BIP39_WORD_SET = new Set<string>(BIP39_ENGLISH_WORDS)

function splitMnemonicInput(value: string) {
  return value
    .split(/[\s,，;；、]+/g)
    .map(item => item.trim().toLowerCase())
    .filter(Boolean)
}

function normalizeMnemonicFragment(value: string) {
  return value.toLowerCase().replace(/[^a-z*?]/g, '')
}

function mnemonicPatternToRegExp(input: string) {
  const normalized = normalizeMnemonicFragment(input)
  const escaped = normalized.replace(/[.+^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`^${escaped.replace(/\*/g, '.*').replace(/\?/g, '.')}$`, 'i')
}

function mnemonicKindLabel(kind: MnemonicMatchKind) {
  const labels: Record<MnemonicMatchKind, string> = {
    exact: '完整词',
    prefix: '前缀匹配',
    wildcard: '通配符',
    fuzzy: '近似匹配',
    contains: '包含匹配',
  }
  return labels[kind]
}

function mnemonicEditDistanceWithinOne(a: string, b: string) {
  if (a === b) return true
  if (Math.abs(a.length - b.length) > 1) return false
  let i = 0
  let j = 0
  let edits = 0
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      i += 1
      j += 1
      continue
    }
    edits += 1
    if (edits > 1) return false
    if (a.length > b.length) i += 1
    else if (b.length > a.length) j += 1
    else {
      i += 1
      j += 1
    }
  }
  return edits + (i < a.length || j < b.length ? 1 : 0) <= 1
}

function findMnemonicCompletions(rawInput: string, limit = 24): MnemonicCompletion[] {
  const input = normalizeMnemonicFragment(rawInput)
  if (!input) return []
  const hasWildcard = /[*?]/.test(input)
  const pattern = hasWildcard ? mnemonicPatternToRegExp(input) : null
  const scored: Array<MnemonicCompletion & { score: number }> = []
  BIP39_ENGLISH_WORDS.forEach((wordValue, wordIndex) => {
    const word = String(wordValue)
    let kind: MnemonicMatchKind | '' = ''
    let score = 0
    if (word === input) {
      kind = 'exact'
      score = 100
    } else if (hasWildcard && pattern?.test(word)) {
      kind = 'wildcard'
      score = 92
    } else if (!hasWildcard && word.startsWith(input)) {
      kind = 'prefix'
      score = 88
    } else if (!hasWildcard && input.length >= 3 && mnemonicEditDistanceWithinOne(input, word.slice(0, Math.max(input.length, Math.min(word.length, input.length + 1))))) {
      kind = 'fuzzy'
      score = 76
    } else if (!hasWildcard && input.length >= 3 && word.includes(input)) {
      kind = 'contains'
      score = 60
    }
    if (kind) scored.push({ input: rawInput, word, index: wordIndex + 1, kind, score })
  })
  scored.sort((a, b) => b.score - a.score || a.index - b.index)

  return scored.slice(0, limit).map(({ score: _score, ...item }) => item)
}

function buildMnemonicLineResults(inputs: string[], selectedWords: Record<string, string>, limit: number): MnemonicLineResult[] {
  return inputs.map(rawInput => {
    const input = normalizeMnemonicFragment(rawInput)
    if (!input) return { input: rawInput, completions: [], output: rawInput, status: 'none' as const }
    const completions = findMnemonicCompletions(input, limit)
    const selectedWord = selectedWords[input]
    const selected = selectedWord
      ? completions.find(item => item.word === selectedWord) || (BIP39_WORD_SET.has(selectedWord) ? { input, word: selectedWord, index: BIP39_ENGLISH_WORDS.indexOf(selectedWord as any) + 1, kind: 'prefix' as const } : undefined)
      : undefined
    if (selected) return { input, completions, selected, output: `${input}->${selected.word}`, status: selected.word === input ? 'exact' as const : 'unique' as const }
    if (BIP39_WORD_SET.has(input)) return { input, completions, output: input, status: 'exact' as const }
    const prefixMatches = completions.filter(item => item.kind === 'prefix' || item.kind === 'wildcard')
    if (prefixMatches.length === 1) return { input, completions, selected: prefixMatches[0], output: `${input}->${prefixMatches[0].word}`, status: 'unique' as const }
    const fuzzyMatches = completions.filter(item => item.kind === 'fuzzy')
    if (prefixMatches.length === 0 && fuzzyMatches.length === 1) return { input, completions, selected: fuzzyMatches[0], output: `${input}->${fuzzyMatches[0].word}`, status: 'unique' as const }
    return { input, completions, output: input, status: completions.length ? 'multiple' as const : 'none' as const }
  })
}
export default function ToolboxUtilities({ onBack, mode, embedded = false }: Props) {
  const meta = TITLES[mode]
  const [statusText, setStatusText] = useState('待操作')
  const [logText, setLogText] = useState('')
  const [commandText, setCommandText] = useState('')
  const [result, setResult] = useState<any>(null)
  const resultVersion = useMemo(() => Date.now(), [result])
  const [running, setRunning] = useState(false)
  const [toolStatus, setToolStatus] = useState<ToolStatus | null>(null)
  const [showGuide, setShowGuide] = useState(false)
  const [resultPopupMode, setResultPopupMode] = useState<ResultPopupMode | ''>('')

  useEffect(() => {
    if (!showGuide) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setShowGuide(false)
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [showGuide])

  useEffect(() => {
    if (!resultPopupMode) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setResultPopupMode('')
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [resultPopupMode])

  const lsbRequest = useRef<AbortController | null>(null)
  const lsbSourceRevision = useRef(0)
  const [lsbImage, setLsbImage, lsbImageUrl] = useImageInput()
  const [lsbChannels, setLsbChannels] = useState('rgb')
  const [lsbBit, setLsbBit] = useState('0')
  const [lsbMaxBytes, setLsbMaxBytes] = useState('4096')
  const [lsbOutput, setLsbOutput] = useState('lsb_extract.bin')
  const [lsbViewMode, setLsbViewMode] = useState('original')
  const [lsbOrder, setLsbOrder] = useState<'lsb' | 'msb'>('lsb')
  const [lsbReverse, setLsbReverse] = useState(false)
  const [lsbTextDetect, setLsbTextDetect] = useState(true)
  const [lsbHexVisible, setLsbHexVisible] = useState(true)
  const [lsbPlanePreview, setLsbPlanePreview] = useState('')
  const [lsbPreviewLabel, setLsbPreviewLabel] = useState('原图')

  const [dimImage, setDimImage] = useState('')
  const [dimWidth, setDimWidth] = useState('')
  const [dimHeight, setDimHeight] = useState('')
  const [dimOutput, setDimOutput] = useState('')

  const [tsValue, setTsValue] = useState('')
  const [tsType, setTsType] = useState('auto')
  const [tsTimezone, setTsTimezone] = useState('UTC+08:00')

  const [ocrImage, setOcrImage, ocrImageUrl] = useImageInput()
  const [ocrRecognizeCodes, setOcrRecognizeCodes] = useState(true)
  const [ocrRecognizeText, setOcrRecognizeText] = useState(true)
  const [exifFile, setExifFile] = useState('')

  const [combineImageA, setCombineImageA, combineImageAUrl] = useImageInput()
  const [combineImageB, setCombineImageB, combineImageBUrl] = useImageInput()
  const [combineMode, setCombineMode] = useState('horizontal')
  const [combineAlign, setCombineAlign] = useState('center')
  const [combineBackground, setCombineBackground] = useState('#000000')
  const [combineAlpha, setCombineAlpha] = useState('0.5')
  const [combineSeed, setCombineSeed] = useState('20160930')
  const [combineOldSeed, setCombineOldSeed] = useState(false)
  const [combineWatermarkWidth, setCombineWatermarkWidth] = useState('')
  const [combineWatermarkHeight, setCombineWatermarkHeight] = useState('')
  const [combineInterleaveSize, setCombineInterleaveSize] = useState('1')
  const [combineOutput, setCombineOutput] = useState('')

  const [gifPath, setGifPath, gifPathUrl] = useImageInput()
  const [gifOutputDir, setGifOutputDir] = useState('')
  const [gifPrefix, setGifPrefix] = useState('frame')
  const [gifFormat, setGifFormat] = useState('png')
  const [gifEveryN, setGifEveryN] = useState('1')
  const [gifMaxFrames, setGifMaxFrames] = useState('0')

  const [mnemonicInput, setMnemonicInput] = useState('dept\naci\nclus\nreco\njou\nhors\nrooki\nsign\nsan\ncanc\nwill\nbag')
  const [mnemonicLimit, setMnemonicLimit] = useState('24')
  const [mnemonicSelectedWords, setMnemonicSelectedWords] = useState<Record<string, string>>({})

  const mnemonicInputs = useMemo(() => mode === 'mnemonic-autocomplete' ? splitMnemonicInput(mnemonicInput) : [], [mode, mnemonicInput])

  const mnemonicLimitNumber = useMemo(() => {
    const value = Number(mnemonicLimit)
    return Number.isFinite(value) ? Math.max(1, Math.min(120, Math.round(value))) : 24
  }, [mnemonicLimit])

  const mnemonicLineResults = useMemo(
    () => buildMnemonicLineResults(mnemonicInputs, mnemonicSelectedWords, mnemonicLimitNumber),
    [mnemonicInputs, mnemonicLimitNumber, mnemonicSelectedWords],
  )

  const mnemonicCompletionCount = useMemo(
    () => mnemonicLineResults.reduce((total, item) => total + item.completions.length, 0),
    [mnemonicLineResults],
  )

  const mnemonicResultText = useMemo(
    () => mnemonicLineResults.map(item => item.output).join('\n'),
    [mnemonicLineResults],
  )

  const exifCommand = useMemo(() => {
    const exe = toolStatus?.exe || 'toolbox\\exiftool\\exiftool.exe'
    return `${exe} -json -G1 -a -s ${exifFile || '<file>'}`
  }, [exifFile, toolStatus?.exe])

  useEffect(() => {
    setResult(null)
    setResultPopupMode('')
    setLogText('')
    setCommandText('')
    setToolStatus(null)
    setStatusText('待操作')
    if (mode === 'mnemonic-autocomplete') {
      setStatusText('BIP39 English 2048 词表已加载，本地离线匹配')
      setLogText(`BIP39 English 2048 词表已加载。\n词表规模：${BIP39_ENGLISH_WORDS.length} 个\n匹配方式：完整词、前缀补全、* / ? 通配符、包含匹配\n安全边界：仅本地补全词表，不保存、不联网、不派生钱包地址。`)
      return
    }
    const loadStatus = async () => {
      if (mode !== 'ocr-barcode' && mode !== 'exif') return
      try {
        const endpoint = mode
        const res = await fetch(`${API_BASE}/api/toolbox/${endpoint}/status`)
        const data = await res.json()
        if (!res.ok) throw new Error(parseJsonError(data))
        setToolStatus(data)
        setStatusText(current => current === '待操作' ? data.message : current)
        setLogText(`${data.message}\n工具目录：${data.root}${data.exe ? `\n程序：${data.exe}` : ''}${data.version ? `\n版本：${data.version}` : ''}`)
      } catch (e: any) {
        setStatusText(current => current === '待操作' ? '检测失败' : current)
        setLogText(e.message || '工具检测失败')
      }
    }
    loadStatus()
  }, [mode])

  useEffect(() => {
    if (mode === 'exif') setCommandText(exifCommand)
  }, [exifCommand, mode])

  const runLsb = async (outputDir = '') => {
    if (!lsbImage) { setStatusText('请先选择图片'); return null }
    setRunning(true)
    const revision = lsbSourceRevision.current
    lsbRequest.current = null
    setStatusText('正在提取 LSB...')
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/lsb/extract`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: lsbImage,
          channels: lsbChannels,
          bit: parseInt(lsbBit, 10) || 0,
          order: lsbOrder,
          reverse: lsbReverse,
          max_bytes: parseInt(lsbMaxBytes, 10) || 4096,
          output_name: lsbOutput,
          output_dir: outputDir,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      if (revision !== lsbSourceRevision.current) return null
      setResult(data)
      setStatusText(`提取完成：${data.bytes} 字节`)
      setLogText(`输出文件：${data.output}\n\n文本预览：\n${data.text_preview || '(无可读文本)'}\n\nHEX 预览：\n${data.hex_preview}`)
      return data
    } catch (e: any) {
      if (revision !== lsbSourceRevision.current) return null
      setStatusText('提取失败')
      setLogText(e.message || 'LSB 提取失败')
      return null
    } finally {
      setRunning(false)
    }
  }

  const inspectDimensions = async () => {
    if (!dimImage) { setStatusText('请先选择图片'); return }
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/image-dimensions/inspect`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_path: dimImage }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      const suggested = data.recommended || null
      setDimWidth(String(suggested?.width || data.width || ''))
      setDimHeight(String(suggested?.height || data.height || ''))
      setStatusText(
        data.issue && suggested
          ? `检测到可能异常：推荐 ${suggested.width}x${suggested.height}`
          : `检测完成：${data.format} ${data.width}x${data.height}`,
      )
      setLogText(JSON.stringify(data, null, 2))
    } catch (e: any) {
      setStatusText('读取失败')
      setLogText(e.message || '读取图片尺寸失败')
    }
  }

  const repairDimensions = async () => {
    if (!dimImage) { setStatusText('请先选择图片'); return }
    const width = parseInt(dimWidth, 10)
    const height = parseInt(dimHeight, 10)
    if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
      setStatusText('请输入有效宽高')
      return
    }
    setRunning(true)
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/image-dimensions/repair`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: dimImage,
          width,
          height,
          output_path: dimOutput,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      setStatusText(`修复完成：${data.after?.width}x${data.after?.height}`)
      setLogText(JSON.stringify(data, null, 2))
    } catch (e: any) {
      setStatusText('修复失败')
      setLogText(e.message || '图片长宽修复失败')
    } finally {
      setRunning(false)
    }
  }

  const convertTimestamp = async () => {
    if (!tsValue.trim()) { setStatusText('请输入时间戳'); return }
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/timestamp/convert`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ value: tsValue, input_type: tsType, timezone_name: tsTimezone }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      setResultPopupMode('timestamp')
      setStatusText(`转换完成：${TIMESTAMP_INPUT_TYPE_LABELS[data.input_type] || data.input_type}`)
      setLogText('')
    } catch (e: any) {
      const message = e.message || '时间戳转换失败'
      setResult(null)
      setResultPopupMode('')
      setStatusText(`转换失败：${message}`)
      setLogText(message)
    }
  }

  const recognizeOcrBarcode = async () => {
    if (!ocrImage) { setStatusText('请先选择图片'); return }
    if (!ocrRecognizeCodes && !ocrRecognizeText) { setStatusText('请至少选择一种识别内容'); return }
    setRunning(true)
    setStatusText('正在识别二维码/条码和 OCR 文字...')
    setCommandText(`内部识别：${ocrImage}`)
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/ocr-barcode/recognize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: ocrImage,
          recognize_codes: ocrRecognizeCodes,
          recognize_text: ocrRecognizeText,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      if (!embedded) setResultPopupMode('ocr-barcode')
      const codeCount = Array.isArray(data.codes) ? data.codes.length : 0
      const ocrCount = Array.isArray(data.ocr?.lines) ? data.ocr.lines.length : 0
      setStatusText(`识别完成：条码 ${codeCount} 个，文本 ${ocrCount} 行`)
      if (!embedded) setLogText(JSON.stringify(data, null, 2))
    } catch (e: any) {
      setStatusText('识别失败')
      setLogText(e.message || '二维码/OCR 识别失败')
    } finally {
      setRunning(false)
    }
  }

  const inspectExif = async () => {
    if (!exifFile) { setStatusText('请先选择文件'); return }
    setRunning(true)
    setStatusText('正在读取 EXIF...')
    setCommandText(exifCommand)
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/exif/inspect`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_path: exifFile }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      if (!embedded) setResultPopupMode('exif')
      setCommandText(data.command || exifCommand)
      setStatusText(`读取完成：${Object.keys(data.metadata || {}).length} 个字段`)
      setLogText(data.stderr || '')
    } catch (e: any) {
      setStatusText('EXIF 读取失败')
      setLogText(e.message || 'EXIF 读取失败')
    } finally {
      setRunning(false)
    }
  }

  const buildOcrDialogPayload = (): ResultDialogPayload => {
    const codes = Array.isArray(result?.codes) ? result.codes : []
    const ocrLines = Array.isArray(result?.ocr?.lines) ? result.ocr.lines : []
    const protocols = Array.isArray(result?.supported_protocols)
      ? result.supported_protocols
      : (toolStatus?.supported_protocols || [])
    const formats = Array.isArray(result?.supported_ocr_formats)
      ? result.supported_ocr_formats
      : (toolStatus?.supported_ocr_formats || [])
    return {
      title: '二维码与 OCR 识别结果',
      subtitle: '按码制、OCR 行和识别能力分组展示。',
      summaryCards: buildSimpleSummaryCards([
        { label: '二维码 / 条码', value: codes.length ? `${codes.length} 项` : '未识别到' },
        { label: 'OCR 行数', value: ocrLines.length ? `${ocrLines.length} 行` : '暂无文本' },
        { label: '支持图片格式', value: formats.length || 0, meta: formats.slice(0, 6).join(' / ') },
        { label: '支持协议', value: protocols.length || 0, meta: protocols.slice(0, 4).join(' / ') },
      ]),
      sections: [
        {
          id: 'codes',
          title: '二维码 / 条码识别',
          badge: codes.length ? '已命中' : '空结果',
          count: codes.length,
          rows: codes.map((item: any, index: number) => ({
            label: item.format || `结果 ${index + 1}`,
            value: item.text || '(空内容)',
            meta: item.type || 'Code',
          })),
        },
        {
          id: 'ocr',
          title: 'OCR 文本',
          badge: ocrLines.length ? '已识别' : '空结果',
          count: ocrLines.length,
          rows: ocrLines.map((item: any, index: number) => ({
            label: `第 ${index + 1} 行`,
            value: item.text || '',
            meta: item.confidence ? `置信度 ${item.confidence}` : undefined,
          })),
        },
      ].filter(section => section.rows.length > 0),
      emptyText: '没有识别到二维码、条码或 OCR 文本。',
    }
  }

  const getResultDialogPayload = (target = resultPopupMode): ResultDialogPayload | null => {
    if (!target || !result) return null
    if (target === 'timestamp') {
      return {
        title: '时间戳转换结果',
        subtitle: 'UTC、目标时区和常见取证时间格式。',
        summaryCards: buildTimestampSummaryCards(result),
        sections: buildTimestampSections(result),
        emptyText: '转换后会显示时间结果。',
      }
    }
    if (target === 'ocr-barcode') return buildOcrDialogPayload()
    const summary = Array.isArray(result?.summary) ? result.summary : []
    return {
      title: 'EXIF 信息',
      subtitle: '按文件、图像、拍摄参数、GPS 和元数据分组展示。',
      summaryCards: summary.map((item: any) => ({
        label: item.label || item.key,
        value: formatExifValue(String(item.key), item.value),
        meta: exifMetaLabel({
          key: item.key,
          label: item.label,
          group: String(item.key || '').split(':')[0],
        }),
      })),
      sections: buildExifPreviewSections(result),
      emptyText: '没有可展示的 EXIF 字段。',
    }
  }

  const inlineResult = useMemo(() => {
    if (!embedded || (mode !== 'exif' && mode !== 'ocr-barcode')) return null
    const payload = getResultDialogPayload(mode)
    if (!payload) return null
    return <section className="jcard desk-processing-output" aria-label={payload.title}>
      <h3>{payload.title}</h3>
      {renderPreviewSummaryCards(payload.summaryCards)}
      {renderPreviewSections(payload.sections, payload.emptyText)}
    </section>
  }, [embedded, mode, result, toolStatus])

  const renderResultPopoutCard = (target: ResultPopupMode, title: string, description: string, readyText?: string) => (
    <section className="jcard result-popout-card">
      <div>
        <span className="result-popout-kicker">独立结果窗口</span>
        <h3>{title}</h3>
        <p>{description}</p>
      </div>
      <button
        className={result ? 'jbtn jbtn-run' : 'jbtn'}
        onClick={() => setResultPopupMode(target)}
        disabled={!result}
      >
        {result ? '打开结果小窗口' : '等待结果'}
      </button>
      <p className="result-popout-hint">
        {readyText || (result ? '结果已准备好，可以打开独立窗口查看。' : '运行后会在独立窗口显示结构化信息。')}
      </p>
    </section>
  )

  const renderFloatingResultDialog = () => {
    const payload = getResultDialogPayload()
    if (!payload) return null
    return (
      <div
        className="dialog-overlay result-dialog-overlay"
        onMouseDown={event => {
          if (event.target === event.currentTarget) setResultPopupMode('')
        }}
      >
        <div className="result-dialog-content" onMouseDown={event => event.stopPropagation()}>
          <div className="result-dialog-head">
            <div>
              <span className="result-dialog-kicker">结构化结果</span>
              <h2>{payload.title}</h2>
              <p>{payload.subtitle}</p>
            </div>
            <button className="dialog-close" onClick={() => setResultPopupMode('')}>关闭</button>
          </div>
          <div className="result-dialog-body">
            {renderPreviewSummaryCards(payload.summaryCards)}
            {renderPreviewSections(payload.sections, payload.emptyText)}
          </div>
        </div>
      </div>
    )
  }

  const runImageCombine = async () => {
    if (!combineImageA || !combineImageB) { setStatusText('请先选择两张图片'); return }
    setRunning(true)
    const blindMode = combineMode === 'blind-encode' || combineMode === 'blind-decode'
    setStatusText(blindMode ? '正在处理盲水印...' : '正在生成双图组合...')
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/image-combine/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_a: combineImageA,
          image_b: combineImageB,
          mode: combineMode,
          align: combineAlign,
          background: combineBackground,
          alpha: Number(combineAlpha) || 0.5,
          seed: parseInt(combineSeed, 10) || 20160930,
          old_seed: combineOldSeed,
          watermark_width: parseInt(combineWatermarkWidth, 10) || 0,
          watermark_height: parseInt(combineWatermarkHeight, 10) || 0,
          interleave_size: parseInt(combineInterleaveSize, 10) || 1,
          output_path: combineOutput,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      setCommandText(data.command || '')
      setStatusText(`${blindMode ? '盲水印处理完成' : '组合完成'}：${data.width}x${data.height}`)
      setLogText(JSON.stringify(data, null, 2))
    } catch (e: any) {
      setStatusText('双图组合失败')
      setLogText(e.message || '双图组合失败')
    } finally {
      setRunning(false)
    }
  }

  const extractGifFrames = async () => {
    if (!gifPath) { setStatusText('请先选择 GIF 文件'); return }
    setRunning(true)
    setStatusText('正在分解 GIF...')
    try {
      const res = await fetch(`${API_BASE}/api/toolbox/gif/extract`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          gif_path: gifPath,
          output_dir: gifOutputDir,
          prefix: gifPrefix,
          format: gifFormat,
          every_n: parseInt(gifEveryN, 10) || 1,
          max_frames: parseInt(gifMaxFrames, 10) || 0,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setResult(data)
      setCommandText(`内部 GIF 分解：${gifPath} -> ${data.output_dir}`)
      setStatusText(`分解完成：${data.frame_count} 帧`)
      setLogText(JSON.stringify(data, null, 2))
    } catch (e: any) {
      setStatusText('GIF 分解失败')
      setLogText(e.message || 'GIF 分解失败')
    } finally {
      setRunning(false)
    }
  }

  const lsbBitList = ['0', '1', '2', '3', '4', '5', '6', '7']
  const lsbVisualModes = [
    { id: 'original', label: '原图' },
    { id: 'r', label: 'R' },
    { id: 'g', label: 'G' },
    { id: 'b', label: 'B' },
    { id: 'a', label: 'A' },
  ]
  const lsbChannelGroups = [
    { id: 'r', label: '红色通道 (R)' },
    { id: 'g', label: '绿色通道 (G)' },
    { id: 'b', label: '蓝色通道 (B)' },
    { id: 'a', label: 'Alpha 通道 (A)' },
  ]
  const lsbLoadedName = lsbImage.split(/[\\/]/).pop() || ''
  const lsbResultText = result?.text_preview || ''
  const lsbResultHex = result?.hex_preview || ''
  const lsbOutputPreview = logText || '提取的数据将显示在这里...'
  const showPlane = lsbViewMode !== 'original'
  const lsbDisplayUrl = showPlane && lsbPlanePreview ? lsbPlanePreview : lsbImageUrl
  const lsbDisplayName = showPlane && lsbPlanePreview ? lsbPreviewLabel : (lsbLoadedName || '原图')

  useEffect(() => {
    if (!lsbPlanePreview) return
    return () => URL.revokeObjectURL(lsbPlanePreview)
  }, [lsbPlanePreview])

  useEffect(() => {
    if (!showPlane) {
      setLsbPlanePreview('')
      return
    }
    if (!lsbImage) {
      setStatusText('请先选择图片')
      return
    }
    const request = new AbortController()
    lsbRequest.current = request
    const label = `${lsbChannels.toUpperCase()} 通道 bit ${lsbBit}`
    setStatusText(`正在生成 ${label} 预览...`)
    const timer = window.setTimeout(async () => {
      try {
        const res = await fetch(`${API_BASE}/api/toolbox/lsb/plane`, {
          method: 'POST',
          signal: request.signal,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ image_path: lsbImage, channels: lsbChannels, bit: Number(lsbBit), order: lsbOrder }),
        })
        if (!res.ok) throw new Error(parseJsonError(await res.json()))
        const blob = await res.blob()
        if (request.signal.aborted) return
        setLsbPlanePreview(URL.createObjectURL(blob))
        setLsbPreviewLabel(`${label} 位平面预览`)
        if (lsbRequest.current === request) setStatusText(`已生成 ${label} 预览`)
      } catch (error) {
        if (request.signal.aborted) return
        setLsbPlanePreview('')
        if (lsbRequest.current === request) {
          setStatusText('位平面预览失败')
          setLogText(error instanceof Error ? error.message : '位平面预览失败')
        }
      }
    }, 20)
    return () => {
      window.clearTimeout(timer)
      request.abort()
    }
  }, [lsbImage, showPlane, lsbChannels, lsbBit, lsbOrder])

  const selectLsbPlane = (channel: string, bit: string) => {
    setLsbChannels(channel)
    setLsbBit(bit)
    setLsbViewMode(channel)
  }

  const loadLsbImage = (path: string) => {
    lsbSourceRevision.current++
    setResult(null)
    setLogText('')
    setLsbImage(path)
    setLsbPlanePreview('')
    setLsbPreviewLabel('原图')
    setLsbViewMode('original')
    setStatusText(path ? `已加载图像：${path}` : '已重置 LSB 工作区')
  }

  const pickLsbImage = async () => {
    const selected = await pickFile('image')
    if (selected) loadLsbImage(selected)
  }

  const onLsbDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    const textPath = event.dataTransfer.getData('text/plain')?.trim()
    const firstFile = event.dataTransfer.files?.[0] as (File & { path?: string }) | undefined
    const droppedPath = firstFile?.path || textPath
    if (droppedPath) return loadLsbImage(droppedPath)
    setStatusText('当前窗口无法读取拖拽文件路径，请点击“加载图像”选择文件')
  }

  const copyLsbData = async () => {
    const text = lsbTextDetect && lsbResultText ? lsbResultText : (lsbResultHex || logText)
    if (!text) {
      setStatusText('暂无可复制数据')
      return
    }
    await navigator.clipboard?.writeText(text)
    setStatusText('已复制提取结果')
  }

  const exportLsbData = async () => {
    const folder = String(await pickFolder() || '')
    if (!folder) {
      setStatusText('已取消导出')
      return
    }
    const data = await runLsb(folder)
    if (data?.output) setStatusText(`已导出到：${data.output}`)
  }

  const renderLsb = () => (
    <div className="lsb-workbench">
      <div className="lsb-toolbar">
        <button className="lsb-toolbar-btn" onClick={pickLsbImage}>加载图像</button>
        <button className="lsb-toolbar-btn" onClick={exportLsbData} disabled={running}>导出数据</button>
        <span className="lsb-toolbar-spacer" />
        <button className="lsb-toolbar-btn" onClick={() => loadLsbImage('')}>重置</button>
      </div>

      <aside className="lsb-side lsb-left-panel">
        <h3>分析模式</h3>
        <div className="lsb-tabs">
          {lsbVisualModes.map(item => (
            <button
              key={item.id}
              className={lsbViewMode === item.id ? 'active' : ''}
              onClick={() => {
                setLsbViewMode(item.id)
                if (item.id === 'original') {
                  setStatusText('正在查看原图')
                  return
                }
                if (['r', 'g', 'b', 'a'].includes(item.id)) {
                  setLsbChannels(item.id)
                  return
                }
              }}
            >
              {item.label}
            </button>
          ))}
        </div>

        <h3>位平面分析</h3>
        {lsbChannelGroups.map(group => (
          <div className="lsb-plane-card" key={group.id}>
            <strong>{group.label}</strong>
            <div className="lsb-bit-grid">
              {lsbBitList.map(bit => (
                <label className="lsb-bit-choice" key={`${group.id}-${bit}`}>
                  <input
                    type="checkbox"
                    checked={lsbChannels === group.id && lsbBit === bit}
                    onChange={() => selectLsbPlane(group.id, bit)}
                  />
                  <span>{bit}</span>
                </label>
              ))}
            </div>
          </div>
        ))}

        <div className="lsb-switch-card">
          <button className={lsbViewMode !== 'extract' ? 'active' : ''} onClick={() => setLsbViewMode('original')}>查看</button>
          <button className={lsbViewMode === 'extract' ? 'active' : ''} onClick={() => setLsbViewMode('extract')}>提取</button>
        </div>
        <div className="lsb-action-grid">
          <button onClick={() => { setLsbChannels('rgb'); setLsbBit('0'); setLsbViewMode('r') }}>全选</button>
          <button onClick={() => { setLsbChannels('rgb'); setLsbBit('0'); setLsbPlanePreview(''); setLsbPreviewLabel('原图'); setLsbViewMode('original'); setLogText(''); setResult(null); setStatusText('已清除提取结果') }}>清除选择</button>
        </div>

      </aside>

      <main
        className={`lsb-stage ${lsbImage ? 'has-image' : ''}`}
        onDragOver={event => event.preventDefault()}
        onDrop={onLsbDrop}
        onClick={() => { if (!lsbImage) pickLsbImage() }}
      >
        {lsbImage ? (
          <div className="lsb-image-wrap">
            <img src={lsbDisplayUrl} alt={lsbDisplayName || 'LSB 图像预览'} />
            <p>{lsbDisplayName}</p>
          </div>
        ) : (
          <div className="lsb-drop-zone">
            <div className="lsb-drop-icon">🖼</div>
            <strong>拖拽图像文件到此处</strong>
            <span>或点击“加载图像”按钮选择文件</span>
            <small>支持格式：PNG、JPG、BMP、GIF、TIFF、WebP</small>
          </div>
        )}
      </main>

      <aside className="lsb-side lsb-right-panel">
        <h3>位平面预览</h3>
        <div className="lsb-mini-preview">
          {lsbImage ? <img src={lsbDisplayUrl} alt={lsbDisplayName || '隐写分析预览'} /> : <span>加载图像后显示分析预览</span>}
        </div>

        <h3>数据提取</h3>
        <div className="lsb-toggle-grid">
          <button className={lsbOrder === 'lsb' ? 'active' : ''} onClick={() => setLsbOrder('lsb')}>LSB（低位优先）</button>
          <button className={lsbOrder === 'msb' ? 'active' : ''} onClick={() => setLsbOrder('msb')}>MSB（高位优先）</button>
          <button className={!lsbReverse ? 'active' : ''} onClick={() => setLsbReverse(false)}>顺序提取</button>
          <button className={lsbReverse ? 'active' : ''} onClick={() => setLsbReverse(true)}>逆序提取</button>
        </div>
        <div className="lsb-check-row">
          <label><input type="checkbox" checked readOnly /> 从选中位平面提取</label>
          <label><input type="checkbox" checked={lsbTextDetect} onChange={e => setLsbTextDetect(e.target.checked)} /> 文本检测</label>
          <label><input type="checkbox" checked={lsbHexVisible} onChange={e => setLsbHexVisible(e.target.checked)} /> Hex显示</label>
        </div>
        <div className="lsb-param-line">
          <input className="jinp" value={lsbMaxBytes} onChange={e => setLsbMaxBytes(e.target.value)} placeholder="最大字节" />
          <input className="jinp" value={lsbOutput} onChange={e => setLsbOutput(e.target.value)} placeholder="输出文件名" />
        </div>
        <button className="lsb-primary" onClick={() => runLsb()} disabled={running}>开始提取</button>
        <div className="lsb-result-tabs">
          <span className={lsbTextDetect ? 'active' : ''}>文本</span>
          <span className={lsbHexVisible ? 'active' : ''}>Hex</span>
          <span>二进制</span>
        </div>
        <div className="toolbox-console-shell lsb-output-shell">
          <div className="toolbox-console-head">
            <div>
              <h4>提取结果</h4>
              <p>按当前文本检测、Hex 显示和位平面设置展示预览内容。</p>
            </div>
          </div>
          <div className="toolbox-console-body">
            <pre className="lsb-output-pre">
              {lsbTextDetect && lsbResultText ? lsbResultText : (lsbHexVisible && lsbResultHex ? lsbResultHex : lsbOutputPreview || '提取完成后会在这里显示文本、Hex 或二进制预览。')}
            </pre>
          </div>
        </div>
        <div className="lsb-action-grid">
          <button onClick={copyLsbData}>复制数据</button>
          <button onClick={exportLsbData} disabled={running}>导出</button>
          <button onClick={() => { setLogText(''); setResult(null); setStatusText('已清除数据') }}>清除数据</button>
        </div>
      </aside>
    </div>
  )

  const renderDimensions = () => {
    const dimCheck = result?.path === dimImage ? result : null
    const recommended = dimCheck?.recommended
    const summaryCards = buildSimpleSummaryCards([
      { label: '格式', value: dimCheck?.format || result?.format },
      { label: '头部尺寸', value: dimCheck?.header ? `${dimCheck.header.width} x ${dimCheck.header.height}` : undefined },
      { label: '解码结果', value: dimCheck?.decoded?.ok ? `${dimCheck.decoded.width} x ${dimCheck.decoded.height}` : dimCheck?.decoded?.error },
      { label: '推荐修复', value: recommended ? `${recommended.width} x ${recommended.height}` : dimCheck?.issue ? '请手动确认尺寸' : '无需修复' },
    ])
    const sections: PreviewSection[] = dimCheck ? [
      {
        id: 'dimension-check',
        title: dimCheck.issue ? '异常诊断' : '检测结论',
        badge: dimCheck.issue ? '建议修复' : '状态正常',
        count: 4,
        rows: [
          { label: '诊断说明', value: dimCheck.diagnosis || '已完成尺寸检测。' },
          { label: 'PNG / 数据校验', value: dimCheck.png ? (dimCheck.png.matches_header_data ? '头部尺寸与图像数据匹配' : '头部尺寸与图像数据不匹配') : '不适用' },
          { label: '当前输出路径', value: result?.output || dimOutput || '尚未写出文件' },
          { label: '日志摘要', value: logText || '读取或修复后会显示结果。' },
        ],
      },
    ] : []
    return (
      <div className="jigsaw-grid-2col">
        <section className="jcard">
          <h3>参数区</h3>
          <div className="jform">
            <label>图片路径</label>
            <div className="jrow">
              <input className="jinp flex-1" value={dimImage} onChange={e => setDimImage(e.target.value)} placeholder="PNG 可直接修 IHDR；JPG 可改 SOF 宽高" />
              <button className="jbtn" onClick={async () => setDimImage(String(await pickFile('image') || dimImage))}>选择图片</button>
            </div>
            <div className="jrow">
              <button className="jbtn" onClick={inspectDimensions}>读取尺寸</button>
              <button className="jbtn" onClick={async () => setDimOutput(String(await pickSave('fixed.png') || dimOutput))}>选择输出</button>
            </div>
            {dimCheck ? (
              <div className={`dimension-diagnosis ${dimCheck.issue ? 'warning' : 'ok'}`}>
                <div className="dimension-diagnosis-head">
                  <strong>{dimCheck.issue ? '可能存在长宽异常' : '未发现长宽异常'}</strong>
                  <span>{dimCheck.format}</span>
                </div>
                <p>{dimCheck.diagnosis || '已完成尺寸检测。'}</p>
                <div className="dimension-metrics">
                  <span><b>头部尺寸</b>{dimCheck.header ? `${dimCheck.header.width}x${dimCheck.header.height}` : `${dimCheck.width}x${dimCheck.height}`}</span>
                  <span><b>解码状态</b>{dimCheck.decoded?.ok ? `${dimCheck.decoded.width}x${dimCheck.decoded.height}` : '解码失败'}</span>
                  {dimCheck.png ? <span><b>IDAT校验</b>{dimCheck.png.matches_header_data ? '匹配' : '不匹配'}</span> : null}
                </div>
                {recommended ? (
                  <button
                    className="dimension-recommend-btn"
                    type="button"
                    onClick={() => {
                      setDimWidth(String(recommended.width))
                      setDimHeight(String(recommended.height))
                    }}
                  >
                    使用推荐尺寸 {recommended.width}x{recommended.height}
                  </button>
                ) : (
                  <div className="dimension-recommend-text">推荐：暂不需要自动修复。</div>
                )}
              </div>
            ) : null}
            <div className="param-row">
              <div className="param-item"><label>宽度</label><input className="jinp" value={dimWidth} onChange={e => setDimWidth(e.target.value)} /></div>
              <div className="param-item"><label>高度</label><input className="jinp" value={dimHeight} onChange={e => setDimHeight(e.target.value)} /></div>
              <div className="param-item"><label>输出</label><input className="jinp" value={dimOutput} onChange={e => setDimOutput(e.target.value)} placeholder="留空输出到 outputs/toolbox" /></div>
            </div>
            <button className="jbtn jbtn-run" onClick={repairDimensions} disabled={running}>修复/改写尺寸</button>
          </div>
        </section>
        <section className="jcard">
          {renderPreviewResultShell('结果预览', summaryCards, sections, '读取或修复后会按检测结论、推荐尺寸和输出信息展示结果。')}
          {result?.output ? <img className="jpreview-img" src={previewUrl(result.output, resultVersion)} alt="修复预览" /> : null}
        </section>
      </div>
    )
  }

  const renderTimestamp = () => {
    return (
      <div className="jigsaw-grid-2col">
        <section className="jcard">
          <h3>参数区</h3>
          <div className="jform">
            <label>时间戳 / 时间字符串</label>
            <input className="jinp" value={tsValue} onChange={e => setTsValue(e.target.value)} placeholder="例如 1715750400、133601184000000000、2026-05-29T12:00:00+08:00" />
            <div className="param-row">
              <div className="param-item">
                <label>输入类型</label>
                <select className="jselect" value={tsType} onChange={e => setTsType(e.target.value)}>
                  {Object.entries(TIMESTAMP_INPUT_TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </div>
              <div className="param-item">
                <label>目标时区</label>
                <select className="jselect" value={tsTimezone} onChange={e => setTsTimezone(e.target.value)}>
                  {UTC_TIMEZONE_OPTIONS.map(zone => <option key={zone} value={zone}>{zone}</option>)}
                </select>
              </div>
              <div className="param-item"><label>说明</label><input className="jinp" readOnly value={tsTimezone === 'UTC+08:00' ? 'UTC+08:00 / 中国标准时间' : tsTimezone === 'UTC+00:00' ? 'UTC+00:00 / 零时区' : '固定 UTC 偏移'} /></div>
            </div>
            <p className="jmeta">Apple/Cocoa 时间从 2001 年起算，请选择 iOS / Apple 类型。自动识别依据位数推测单位，结果需结合来源核对。</p>
            <button className="jbtn jbtn-run" onClick={convertTimestamp}>转换</button>
          </div>
        </section>
        {renderResultPopoutCard(
          'timestamp',
          '时间戳结果窗口',
          '转换完成后会弹出独立小窗口，按 UTC、目标时区和标准时间格式展示。',
          result ? '最近一次转换结果已保存，可再次打开。' : undefined,
        )}
      </div>
    )
  }

  const renderOcrBarcode = () => {
    const codes = Array.isArray(result?.codes) ? result.codes : []
    const ocrLines = Array.isArray(result?.ocr?.lines) ? result.ocr.lines : []
    const protocols = Array.isArray(result?.supported_protocols) ? result.supported_protocols : (toolStatus?.supported_protocols || [])
    const formats = Array.isArray(result?.supported_ocr_formats) ? result.supported_ocr_formats : (toolStatus?.supported_ocr_formats || [])
    return (
    <div className={embedded ? 'desk-processing-layout' : 'jigsaw-grid-2col'}>
      <section className="jcard">
        <h3>识别设置</h3>
        <div className="jform">
          {!embedded && <p className="jmeta">{toolStatus?.message || '正在检测二维码/OCR 依赖...'}</p>}
          <label>图片路径</label>
          <div className="jrow">
            <input className="jinp flex-1" value={ocrImage} onChange={e => setOcrImage(e.target.value)} placeholder="选择 jpg、png、webp、bmp、tif 等图片" />
            <button className="jbtn" onClick={async () => setOcrImage(String(await pickFile('image') || ocrImage))}>选择图片</button>
          </div>
          <div className="ocr-option-row">
            <label><input type="checkbox" checked={ocrRecognizeCodes} onChange={e => setOcrRecognizeCodes(e.target.checked)} /> 二维码/条码识别</label>
            <label><input type="checkbox" checked={ocrRecognizeText} onChange={e => setOcrRecognizeText(e.target.checked)} /> OCR 文字识别</label>
          </div>
          {ocrImage ? <img className="ocr-image-preview" src={ocrImageUrl} alt="待识别图片" /> : null}
          <button className="jbtn jbtn-run" onClick={recognizeOcrBarcode} disabled={running || toolStatus?.available === false}>开始识别</button>
          {(formats.length > 0 || protocols.length > 0) && <details className="desk-processing-details">
            <summary>支持的文件格式与识别协议</summary>
            {formats.length > 0 && <p>{formats.join('、')}</p>}
            {protocols.length > 0 && <p>{protocols.join('、')}</p>}
          </details>}
        </div>
      </section>
      {embedded ? inlineResult : renderResultPopoutCard(
        'ocr-barcode',
        '识别结果窗口',
        '识别完成后会弹出独立小窗口，按二维码、条码和 OCR 文本分组展示。',
        result ? `当前结果：条码 ${codes.length} 个，文本 ${ocrLines.length} 行。` : undefined,
      )}
    </div>
    )
  }

  const renderExif = () => {
    const summary = Array.isArray(result?.summary) ? result.summary : []
    return (
      <div className={embedded ? 'desk-processing-layout' : 'jigsaw-grid-2col'}>
        <section className="jcard">
          <h3>选择文件</h3>
          <div className="jform">
            {!embedded && <p className="jmeta">{toolStatus?.message || '正在检测 ExifTool...'}</p>}
            <label>文件路径</label>
            <div className="jrow">
              <input className="jinp flex-1" value={exifFile} onChange={e => setExifFile(e.target.value)} placeholder="选择图片、PDF、Office 文档、视频等文件" />
              <button className="jbtn" onClick={async () => setExifFile(String(await pickFile('any') || exifFile))}>选择文件</button>
            </div>
            <button className="jbtn jbtn-run" onClick={inspectExif} disabled={running || toolStatus?.available === false}>读取 EXIF / 元数据</button>
            <details className="desk-processing-details"><summary>查看 ExifTool 命令</summary>
              {renderToolboxConsole('命令投影', commandText || exifCommand, '选择文件后显示命令。')}
            </details>
          </div>
        </section>
        {embedded ? inlineResult : renderResultPopoutCard(
          'exif',
          'EXIF 信息窗口',
          '读取完成后会弹出独立小窗口，按文件、图像、拍摄参数、GPS 和元数据分组展示。',
          result ? `当前结果：${summary.length || Object.keys(result?.metadata || {}).length} 个字段。` : undefined,
        )}
      </div>
    )
  }

  const renderImageCombine = () => {
    const blindMode = combineMode === 'blind-encode' || combineMode === 'blind-decode'
    const interleaveMode = combineMode === 'interleave-row' || combineMode === 'interleave-column' || combineMode === 'interleave-checker'
    const summaryCards = buildSimpleSummaryCards([
      { label: '组合模式', value: combineMode },
      { label: blindMode ? '盲水印强度' : '透明度', value: combineAlpha },
      { label: '输出文件', value: result?.output || combineOutput || '待生成' },
      { label: '交错粒度', value: interleaveMode ? combineInterleaveSize || '1' : '不适用' },
    ])
    const sections: PreviewSection[] = result ? [
      {
        id: 'combine-output',
        title: '生成结果',
        badge: blindMode ? '盲水印' : '组合图',
        count: 3,
        rows: [
          { label: '输出路径', value: result.output || combineOutput || '未输出' },
          { label: '处理说明', value: result.note || result.message || logText || '运行结束后显示' },
          { label: '模式参数', value: blindMode ? `seed=${combineSeed || '默认'} / oldseed=${combineOldSeed ? '是' : '否'}` : `align=${combineAlign} / bg=${combineBackground}` },
        ],
      },
    ] : []
    return (
    <div className="jigsaw-grid-2col">
      <section className="jcard">
        <h3>参数区</h3>
        <div className="jform">
          <label>{combineMode === 'blind-decode' ? '图片 A：原图' : combineMode === 'blind-encode' ? '图片 A：原图' : '图片 A'}</label>
          <div className="jrow">
            <input className="jinp flex-1" value={combineImageA} onChange={e => setCombineImageA(e.target.value)} placeholder="选择第一张图片" />
            <button className="jbtn" onClick={async () => setCombineImageA(String(await pickFile('image') || combineImageA))}>选择</button>
          </div>
          {combineImageA ? <img className="ocr-image-preview" src={combineImageAUrl} alt="图片 A 预览" /> : null}
          <label>{combineMode === 'blind-decode' ? '图片 B：带水印图' : combineMode === 'blind-encode' ? '图片 B：水印图' : '图片 B'}</label>
          <div className="jrow">
            <input className="jinp flex-1" value={combineImageB} onChange={e => setCombineImageB(e.target.value)} placeholder="选择第二张图片" />
            <button className="jbtn" onClick={async () => setCombineImageB(String(await pickFile('image') || combineImageB))}>选择</button>
          </div>
          {combineImageB ? <img className="ocr-image-preview" src={combineImageBUrl} alt="图片 B 预览" /> : null}
          <div className="param-row">
            <div className="param-item">
              <label>组合模式</label>
              <select className="jselect" value={combineMode} onChange={e => {
                const next = e.target.value
                setCombineMode(next)
                if ((next === 'blind-encode' || next === 'blind-decode') && combineAlpha === '0.5') setCombineAlpha('3.0')
                if (!(next === 'blind-encode' || next === 'blind-decode') && combineAlpha === '3.0') setCombineAlpha('0.5')
              }}>
                <option value="horizontal">左右拼接</option>
                <option value="vertical">上下拼接</option>
                <option value="overlay">透明叠加</option>
                <option value="difference">差异对比</option>
                <option value="bit-xor">按位 XOR</option>
                <option value="bit-and">按位 AND</option>
                <option value="bit-or">按位 OR</option>
                <option value="bit-add">饱和相加</option>
                <option value="bit-subtract">绝对相减</option>
                <option value="interleave-row">行交错</option>
                <option value="interleave-column">列交错</option>
                <option value="interleave-checker">棋盘交错</option>
                <option value="channel-mix">通道混合</option>
                <option value="blind-encode">盲水印嵌入</option>
                <option value="blind-decode">盲水印提取</option>
              </select>
            </div>
            <div className="param-item">
              <label>对齐</label>
              <select className="jselect" value={combineAlign} onChange={e => setCombineAlign(e.target.value)} disabled={blindMode}>
                <option value="center">居中</option>
                <option value="top">顶部/左侧</option>
                <option value="bottom">底部/右侧</option>
              </select>
            </div>
            <div className="param-item"><label>{blindMode ? '盲水印强度 alpha' : '叠加透明度'}</label><input className="jinp" value={combineAlpha} onChange={e => setCombineAlpha(e.target.value)} placeholder={blindMode ? '默认 3.0' : '0.0 - 1.0'} /></div>
          </div>
          {interleaveMode ? (
            <div className="param-row">
              <div className="param-item"><label>交错粒度</label><input className="jinp" value={combineInterleaveSize} onChange={e => setCombineInterleaveSize(e.target.value)} placeholder="每几行/列/像素块交替" /></div>
            </div>
          ) : null}
          {blindMode ? (
            <div className="param-row">
              <div className="param-item"><label>随机 seed</label><input className="jinp" value={combineSeed} onChange={e => setCombineSeed(e.target.value)} placeholder="20160930" /></div>
              <label className="jcheck"><input type="checkbox" checked={combineOldSeed} onChange={e => setCombineOldSeed(e.target.checked)} /> 兼容 Python2 oldseed</label>
            </div>
          ) : null}
          {combineMode === 'blind-decode' ? (
            <div className="param-row">
              <div className="param-item"><label>水印宽度（可选）</label><input className="jinp" value={combineWatermarkWidth} onChange={e => setCombineWatermarkWidth(e.target.value)} placeholder="不填输出完整恢复图" /></div>
              <div className="param-item"><label>水印高度（可选）</label><input className="jinp" value={combineWatermarkHeight} onChange={e => setCombineWatermarkHeight(e.target.value)} placeholder="不填输出完整恢复图" /></div>
            </div>
          ) : null}
          <div className="param-row">
            <div className="param-item"><label>背景色</label><input className="jinp" value={combineBackground} onChange={e => setCombineBackground(e.target.value)} placeholder="#000000" disabled={blindMode} /></div>
            <div className="param-item"><label>输出路径</label><input className="jinp" value={combineOutput} onChange={e => setCombineOutput(e.target.value)} placeholder="留空输出到 outputs/toolbox/image_combine" /></div>
          </div>
          <div className="jrow">
            <button className="jbtn" onClick={async () => setCombineOutput(String(await pickSave(blindMode ? 'blind_watermark.png' : 'combined.png') || combineOutput))}>选择输出</button>
            <button className="jbtn jbtn-run" onClick={runImageCombine} disabled={running}>{blindMode ? '处理盲水印' : '生成组合图'}</button>
          </div>
        </div>
      </section>
      <section className="jcard">
        {renderPreviewResultShell('结果预览', summaryCards, sections, '生成后会显示输出路径、尺寸和处理说明。', logText)}
        {result?.output ? <img className="jpreview-img" src={previewUrl(result.output, resultVersion)} alt="双图组合结果" /> : null}
      </section>
    </div>
    )
  }

  const renderGifExtract = () => {
    const frames = Array.isArray(result?.frames) ? result.frames.slice(0, 12) : []
    const summaryCards = buildSimpleSummaryCards([
      { label: '输出目录', value: result?.output_dir || gifOutputDir || '待生成' },
      { label: '抽取帧数', value: Array.isArray(result?.frames) ? result.frames.length : 0 },
      { label: '抽帧间隔', value: gifEveryN || '1' },
      { label: '输出格式', value: gifFormat.toUpperCase() },
    ])
    const sections: PreviewSection[] = frames.length ? [
      {
        id: 'gif-frames',
        title: '帧清单',
        badge: '预览前 12 帧',
        count: frames.length,
        rows: frames.map((frame: any) => ({
          label: `Frame ${frame.index}`,
          value: `${frame.duration_ms} ms`,
          meta: frame.path,
        })),
      },
    ] : []
    return (
      <div className="jigsaw-grid-2col">
        <section className="jcard">
          <h3>参数区</h3>
          <div className="jform">
            <label>GIF 文件</label>
            <div className="jrow">
              <input className="jinp flex-1" value={gifPath} onChange={e => setGifPath(e.target.value)} placeholder="选择 .gif 动图" />
              <button className="jbtn" onClick={async () => setGifPath(String(await pickFile('image') || gifPath))}>选择 GIF</button>
            </div>
            {gifPath ? <img className="ocr-image-preview" src={gifPathUrl} alt="GIF 预览" /> : null}
            <div className="param-row">
              <div className="param-item"><label>输出目录</label><input className="jinp" value={gifOutputDir} onChange={e => setGifOutputDir(e.target.value)} placeholder="留空自动输出" /></div>
              <div className="param-item"><label>帧名前缀</label><input className="jinp" value={gifPrefix} onChange={e => setGifPrefix(e.target.value)} /></div>
              <div className="param-item">
                <label>输出格式</label>
                <select className="jselect" value={gifFormat} onChange={e => setGifFormat(e.target.value)}>
                  <option value="png">PNG</option>
                  <option value="webp">WebP</option>
                  <option value="jpg">JPG</option>
                  <option value="bmp">BMP</option>
                </select>
              </div>
            </div>
            <div className="param-row">
              <div className="param-item"><label>抽帧间隔</label><input className="jinp" value={gifEveryN} onChange={e => setGifEveryN(e.target.value)} placeholder="1=每帧" /></div>
              <div className="param-item"><label>最大帧数</label><input className="jinp" value={gifMaxFrames} onChange={e => setGifMaxFrames(e.target.value)} placeholder="0=不限" /></div>
            </div>
            <div className="jrow">
              <button className="jbtn" onClick={async () => setGifOutputDir(String(await pickFolder() || gifOutputDir))}>选择输出目录</button>
              <button className="jbtn jbtn-run" onClick={extractGifFrames} disabled={running}>分解 GIF</button>
            </div>
          </div>
        </section>
        <section className="jcard">
          {renderPreviewResultShell('结果预览', summaryCards, sections, '分解后会显示帧清单、duration 和 manifest 路径。', logText)}
          {frames.length ? (
            <div className="ocr-result-grid">
              {frames.map((frame: any) => (
                <div className="ocr-code-card" key={frame.path}>
                  <span>Frame {frame.index} / {frame.duration_ms}ms</span>
                  <img loading="lazy" decoding="async" className="ocr-image-preview" src={previewUrl(frame.path, resultVersion)} alt={`Frame ${frame.index}`} />
                </div>
              ))}
            </div>
          ) : null}
        </section>
      </div>
    )
  }

  const selectMnemonicCompletion = (input: string, word: string) => {
    const key = normalizeMnemonicFragment(input)
    if (!key) return
    setMnemonicSelectedWords(prev => ({ ...prev, [key]: word }))
    setStatusText(`已选择：${key}->${word}`)
  }

  const clearMnemonicSelection = (input?: string) => {
    if (!input) {
      setMnemonicSelectedWords({})
      return
    }
    const key = normalizeMnemonicFragment(input)
    setMnemonicSelectedWords(prev => {
      const next = { ...prev }
      delete next[key]
      return next
    })
  }

  const copyMnemonicResult = async () => {
    if (!mnemonicResultText.trim()) {
      setStatusText('暂无可复制助记词补全结果')
      return
    }
    await navigator.clipboard?.writeText(mnemonicResultText)
    setStatusText(`已复制 ${mnemonicResultText.split('\n').filter(Boolean).length} 行助记词补全结果`)
  }

  const renderMnemonicAutocomplete = () => {
    const resolvedCount = mnemonicLineResults.filter(item => item.status === 'unique' || item.status === 'exact').length
    const ambiguousCount = mnemonicLineResults.filter(item => item.status === 'multiple').length
    const missingCount = mnemonicLineResults.filter(item => item.status === 'none').length

    return (
      <div className="prompt-tool-layout">
        <section className="jcard prompt-tool-panel">
          <h3>残缺助记词单词</h3>
          <div className="jform">
            <div className="param-item">
              <label>输入内容</label>
              <textarea
                className="vol-command-input prompt-term-input"
                value={mnemonicInput}
                onChange={event => {
                  setMnemonicInput(event.target.value)
                  setMnemonicSelectedWords({})
                }}
                spellCheck={false}
                placeholder="一行一个：dept、aci、clus、reco、jou、hors、rooki"
              />
            </div>
            <div className="param-row">
              <div className="param-item">
                <label>每个输入候选数</label>
                <IntegerInput className="jinp" max={120} value={mnemonicLimit} onValue={setMnemonicLimit} />
              </div>
              <div className="param-item">
                <label>本地词表</label>
                <input className="jinp" value={`BIP39 English / ${BIP39_ENGLISH_WORDS.length} words`} readOnly />
              </div>
            </div>
            <div className="jrow">
              <button
                className="jbtn"
                onClick={() => {
                  setMnemonicInput('dept\naci\nclus\nreco\njou\nhors\nrooki\nsign\nsan\ncanc\nwill\nbag')
                  setMnemonicSelectedWords({})
                }}
              >
                填入示例
              </button>
              <button className="jbtn jbtn-primary" onClick={copyMnemonicResult}>复制结果</button>
              <button className="jbtn" onClick={() => clearMnemonicSelection()}>清空手选</button>
            </div>
          </div>
          <div className="wordlist-capability-strip prompt-tool-stats">
            <span className="wordlist-chip">词表：{BIP39_ENGLISH_WORDS.length}</span>
            <span className="wordlist-chip">输入：{mnemonicInputs.length}</span>
            <span className="wordlist-chip">已确定：{resolvedCount}</span>
            <span className="wordlist-chip">需选择：{ambiguousCount}</span>
            <span className="wordlist-chip">无匹配：{missingCount}</span>
          </div>
          <p className="jmeta">仅本地补全词表，不保存、不联网、不派生钱包地址。</p>
        </section>

        <section className="jcard prompt-tool-panel">
          <h3>BIP39 匹配结果</h3>
          {mnemonicLineResults.length ? (
            <div className="prompt-completion-groups">
              {mnemonicLineResults.map(line => (
                <article className="prompt-completion-group" key={line.input}>
                  <div className="prompt-completion-head">
                    <strong>{line.output}</strong>
                    <span>
                      {line.status === 'exact' ? '已是完整词' : line.status === 'unique' ? '已补全' : line.status === 'multiple' ? `${line.completions.length} 个候选` : '无匹配'}
                    </span>
                  </div>
                  {line.completions.length ? (
                    <div className="prompt-completion-list">
                      {line.completions.map(item => (
                        <button
                          type="button"
                          className={`prompt-completion-card ${line.selected?.word === item.word ? 'active' : ''}`}
                          key={`${line.input}-${item.word}-${item.index}`}
                          onClick={() => selectMnemonicCompletion(line.input, item.word)}
                          title="点击选择这个完整助记词"
                        >
                          <strong>{item.word}</strong>
                          <span>#{item.index.toString().padStart(4, '0')}</span>
                          <small>{`${line.input}->${item.word}`} / {mnemonicKindLabel(item.kind)}</small>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <div className="toolbox-empty-result">这个片段没有匹配到 BIP39 English 单词。</div>
                  )}
                  {line.selected ? (
                    <button type="button" className="prompt-selected-chip" onClick={() => clearMnemonicSelection(line.input)}>取消手选：{line.selected.word}</button>
                  ) : null}
                </article>
              ))}
            </div>
          ) : (
            <div className="toolbox-empty-result">输入残缺助记词后会在这里显示候选。</div>
          )}
        </section>

        <section className="jcard prompt-tool-output">
          <h3>可复制助记词候选</h3>
          <p className="jmeta">唯一匹配自动显示为“片段-&gt;完整词”；多个候选或无匹配保持原样，避免误替换。</p>
          <textarea className="vol-command-input prompt-output-textarea" readOnly value={mnemonicResultText} spellCheck={false} />
        </section>

        <section className="jcard prompt-tool-panel">
          {renderToolboxConsole('词表状态', logText, 'BIP39 English 2048 词表加载后会显示匹配规则。', 'violet')}
        </section>
      </div>
    )
  }

  const renderGuide = () => (
    <div className="toolbox-guide">
      <div className="toolbox-guide-grid">
        {GUIDES[mode].map(card => (
          <div className="toolbox-guide-card" key={card.title}>
            <h4>{card.title}</h4>
            <ol>
              {card.items.map(item => <li key={item}>{item}</li>)}
            </ol>
          </div>
        ))}
      </div>
    </div>
  )

  return (
    <div className="vol-page">
      <WorkspaceHeader
        actions={<button className="jbtn vol-help-btn" onClick={() => setShowGuide(true)}>使用教程</button>}
        legacy={actions => <>
          <button className="back-btn" onClick={onBack}>返回</button>
          <div className="jigsaw-header vol-title-row"><div><h2>{meta.title}</h2><p>{meta.desc}</p></div>{actions}</div>
        </>}
      />
      {embedded ? <div className="desk-processing-status" role="status"><span aria-hidden="true" />{statusText}</div> : <section className="jcard toolbox-source-card">
        <div className="toolbox-source-main">
          <strong>实现来源：</strong>
          <span>{meta.source}</span>
        </div>
        <div className="toolbox-status-text">
          <strong>当前状态：</strong>
          <span>{statusText}</span>
        </div>
      </section>}
      {mode === 'lsb' ? renderLsb() : null}
      {mode === 'image-dimensions' ? renderDimensions() : null}
      {mode === 'timestamp' ? renderTimestamp() : null}
      {mode === 'ocr-barcode' ? renderOcrBarcode() : null}
      {mode === 'exif' ? renderExif() : null}
      {mode === 'image-combine' ? renderImageCombine() : null}
      {mode === 'gif-extract' ? renderGifExtract() : null}
      {mode === 'mnemonic-autocomplete' ? renderMnemonicAutocomplete() : null}
      {!embedded && renderFloatingResultDialog()}
      {showGuide ? (
        <div className="dialog-overlay" onClick={() => setShowGuide(false)}>
          <div className="dialog-content toolbox-guide-dialog" onClick={event => event.stopPropagation()}>
            <div className="vol-help-header">
              <h2>使用教程</h2>
              <button className="dialog-close" onClick={() => setShowGuide(false)}>关闭</button>
            </div>
            {renderGuide()}
          </div>
        </div>
      ) : null}
    </div>
  )
}

