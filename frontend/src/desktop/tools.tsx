import { invoke, isTauri } from '@tauri-apps/api/core'
import { open } from '@tauri-apps/plugin-dialog'
import { ArrowRight, Check, Clock3, Copy, Database, FileCode2, FolderOpen, Square } from 'lucide-react'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'

const units = [
  ['auto', '自动识别'], ['iso', 'ISO / 日期字符串'], ['unix', 'Unix · 秒'], ['unix_ms', 'Unix · 毫秒'],
  ['unix_us', 'Unix · 微秒'], ['unix_ns', 'Unix · 纳秒'], ['apple_auto', 'Apple / Cocoa · 自动识别'],
  ['apple', 'Apple / Cocoa · 秒'], ['apple_ms', 'Apple · 毫秒'], ['apple_us', 'Apple · 微秒'],
  ['apple_ns', 'Apple · 纳秒'], ['windows_filetime', 'Windows FILETIME'], ['webkit', 'Chrome / WebKit'],
] as const

const timestampFields = [
  ['utc', 'UTC'], ['local', '目标时区'], ['unix_seconds', 'Unix 秒'], ['unix_milliseconds', 'Unix 毫秒'],
  ['unix_microseconds', 'Unix 微秒'], ['unix_nanoseconds', 'Unix 纳秒'], ['windows_filetime', 'Windows FILETIME'],
  ['chrome_webkit', 'Chrome / WebKit'], ['apple_seconds', 'Apple 秒'], ['apple_milliseconds', 'Apple 毫秒'],
  ['apple_microseconds', 'Apple 微秒'], ['apple_nanoseconds', 'Apple 纳秒'],
] as const

export type TimestampResult = Record<(typeof timestampFields)[number][0], string | number> & {
  input_type: string
  timezone: string
  detection_note?: string
  precision_note: string
}

type SqlResult = { output_dir: string; schema: { name: string; rows: number }[]; rows: number; files: string[]; warnings: string[] }
export type SqlStatus = { state: 'running' | 'completed' | 'failed' | 'cancelled'; progress: number; message: string; result: SqlResult | null }

const exportFormats = [
  { id: 'csv', label: 'CSV', detail: '每表一个文件' },
  { id: 'excel', label: 'Excel', detail: '每表一个工作表' },
  { id: 'markdown', label: 'Markdown', detail: '每表预览前 200 行' },
  { id: 'html', label: 'HTML', detail: '包含完整数据' },
] as const

async function desktopCommand<T>(command: string, args?: Record<string, unknown>) {
  if (!isTauri()) throw new Error('请在 HXY Rust 桌面窗口中运行该工具')
  return invoke<T>(command, args)
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : String(error)
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<'ready' | 'copied' | 'failed'>('ready')
  useEffect(() => {
    if (state === 'ready') return
    const timeout = window.setTimeout(() => setState('ready'), 1600)
    return () => window.clearTimeout(timeout)
  }, [state])
  return <button type="button" className="desk-icon-button" title={label} aria-label={label} onClick={async () => {
    try { await navigator.clipboard.writeText(text); setState('copied') }
    catch { setState('failed') }
  }}>
    {state === 'copied' ? <Check size={15} /> : <Copy size={15} />}
    <span className="desk-sr" role="status">{state === 'copied' ? '已复制' : state === 'failed' ? '复制失败，请手动选中内容复制' : ''}</span>
  </button>
}

export function ToolHeading({ title, description, icon }: { title: string; description: string; icon: ReactNode }) {
  return <header className="desk-tool-heading">
    <span className="desk-tool-symbol" aria-hidden="true">{icon}</span>
    <div><h1>{title}</h1><p>{description}</p></div>
  </header>
}

export function TimestampTool({ result, onResult }: { result: TimestampResult | null; onResult: (result: TimestampResult | null) => void }) {
  const [value, setValue] = useState('')
  const [inputType, setInputType] = useState('auto')
  const [timezoneName, setTimezoneName] = useState('UTC+08:00')
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)

  async function convert(event: FormEvent) {
    event.preventDefault()
    setError('')
    setRunning(true)
    try { onResult(await desktopCommand<TimestampResult>('convert_timestamp', { value, inputType, timezoneName })) }
    catch (error) { onResult(null); setError(errorMessage(error)) }
    finally { setRunning(false) }
  }

  return <div className="desk-tool">
    <ToolHeading title="时间戳转换" description="在 Unix、Apple、Windows 和标准日期格式之间转换。" icon={<Clock3 size={25} />} />
    <form className="desk-form-card" onSubmit={convert}>
      <label className="desk-field">时间戳或日期
        <input className="desk-mono" value={value} onChange={event => setValue(event.target.value)} placeholder="例如 1730000000 或 2026-12-10T12:00:00+08:00" required maxLength={256} />
      </label>
      <div className="desk-form-row">
        <label className="desk-field">输入格式
          <select value={inputType} onChange={event => setInputType(event.target.value)}>
            {units.map(([id, label]) => <option value={id} key={id}>{label}</option>)}
          </select>
        </label>
        <label className="desk-field">目标时区
          <input className="desk-mono" value={timezoneName} onChange={event => setTimezoneName(event.target.value)} placeholder="UTC+08:00" list="desktop-zones" />
          <datalist id="desktop-zones"><option value="UTC+08:00" /><option value="UTC" /><option value="Asia/Shanghai" /><option value="America/New_York" /><option value="Europe/London" /></datalist>
        </label>
      </div>
      {error && <div className="desk-error" role="alert">{error}</div>}
      <div className="desk-actions">
        <button className="desk-primary" type="submit" disabled={running || !value.trim()}>{running ? '转换中' : '转换时间'}<ArrowRight size={16} /></button>
        <button className="desk-secondary" type="button" disabled={running} onClick={() => { setValue(''); setError(''); onResult(null) }}>清空</button>
      </div>
    </form>
    {result && <section className="desk-output" aria-label="时间转换结果">
      <div className="desk-output-title"><h2>转换结果</h2><span>识别为 {units.find(([id]) => id === result.input_type)?.[1] ?? result.input_type}</span></div>
      <dl className="desk-timestamp-results">{timestampFields.map(([key, label]) => <div className="desk-output-row" key={key}>
        <dt>{key === 'local' ? result.timezone : label}</dt><dd><code>{result[key]}</code></dd>
        <CopyButton text={String(result[key])} label={`复制 ${label}`} />
      </div>)}</dl>
      <p className="desk-output-note">{result.detection_note ? `${result.detection_note} ${result.precision_note}` : result.precision_note}</p>
    </section>}
  </div>
}

export function SqlTool({ status, onStatus }: { status: SqlStatus | null; onStatus: (status: SqlStatus | null) => void }) {
  const [source, setSource] = useState('')
  const [destination, setDestination] = useState('')
  const [formats, setFormats] = useState<string[]>(['csv', 'html'])
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const running = status?.state === 'running'
  const result = status?.result

  useEffect(() => {
    if (!isTauri()) return
    let stopped = false
    let timer: number | undefined
    const refresh = async () => {
      try {
        const next = await invoke<SqlStatus | null>('sql_status')
        if (stopped) return
        onStatus(next)
        if (next?.state === 'running') timer = window.setTimeout(refresh, 400)
      } catch (error) { if (!stopped) setError(errorMessage(error)) }
    }
    void refresh()
    return () => { stopped = true; window.clearTimeout(timer) }
  }, [running, onStatus])

  async function pick(directory: boolean) {
    setError('')
    try {
      if (!isTauri()) throw new Error('请在 HXY Rust 桌面窗口中选择文件')
      const path = await open(directory ? { directory: true } : { filters: [{ name: 'SQL / TXT', extensions: ['sql', 'txt'] }] })
      if (typeof path === 'string') (directory ? setDestination : setSource)(path)
    } catch (error) { setError(errorMessage(error)) }
  }

  async function start(event: FormEvent) {
    event.preventDefault()
    setError('')
    setStarting(true)
    setCancelling(false)
    try { onStatus(await desktopCommand<SqlStatus>('start_sql', { source: source.trim(), destination: destination.trim() || null, formats })) }
    catch (error) { setError(errorMessage(error)) }
    finally { setStarting(false) }
  }

  async function cancel() {
    setCancelling(true)
    try { await desktopCommand('cancel_sql') }
    catch (error) { setError(errorMessage(error)); setCancelling(false) }
  }

  async function openOutput() {
    try { await desktopCommand('open_sql_output') }
    catch (error) { setError(errorMessage(error)) }
  }

  return <div className="desk-tool">
    <ToolHeading title="SQL 文档转换" description="从 SQL 导出文件读取表结构和数据，生成易查阅的文档。" icon={<Database size={25} />} />
    <form className="desk-form-card" onSubmit={start}>
      <div className="desk-field"><label htmlFor="desk-sql-source">源文件</label>
        <div className="desk-path-row"><input id="desk-sql-source" value={source} onChange={event => setSource(event.target.value)} placeholder="选择 SQL / TXT，或粘贴完整路径" disabled={running || starting} required />
          <button type="button" className="desk-secondary" onClick={() => pick(false)} disabled={running || starting}><FileCode2 size={16} />选择文件</button>
        </div>
      </div>
      <div className="desk-field"><label htmlFor="desk-sql-dest">输出位置</label>
        <div className="desk-path-row"><input id="desk-sql-dest" value={destination} onChange={event => setDestination(event.target.value)} placeholder="文档 / HXY 工具箱 / SQL 转换" disabled={running || starting} />
          <button type="button" className="desk-secondary" onClick={() => pick(true)} disabled={running || starting}><FolderOpen size={16} />选择目录</button>
        </div>
      </div>
      <fieldset className="desk-formats" disabled={running || starting}><legend>导出格式</legend>
        <div>{exportFormats.map(({ id, label, detail }) => <label key={id}>
          <input type="checkbox" checked={formats.includes(id)} onChange={event => setFormats(current => event.target.checked ? [...current, id] : current.filter(item => item !== id))} />
          <span><strong>{label}</strong><small>{detail}</small></span>
        </label>)}</div>
        <p>每次转换都会附带 schema.json。</p>
      </fieldset>
      {error && <div className="desk-error" role="alert">{error}</div>}
      <div className="desk-actions">
        <button type="submit" className="desk-primary" disabled={running || starting || !source.trim()}>{running || starting ? '正在转换' : '开始转换'}<ArrowRight size={16} /></button>
        {running && <button className="desk-secondary" type="button" disabled={cancelling} onClick={cancel}><Square size={14} />{cancelling ? '正在停止' : '停止'}</button>}
      </div>
    </form>
    {status && <section className="desk-output" aria-label="SQL 转换状态">
      <div className="desk-output-title"><h2>{status.message}</h2><span>{running ? `${status.progress}%` : result ? `${result.schema.length} 张表 · ${result.rows.toLocaleString()} 行` : ''}</span></div>
      {running && <progress className="desk-progress" max={100} value={status.progress} aria-label="SQL 转换进度" />}
      {result && <><div className="desk-output-row desk-output-path"><code>{result.output_dir}</code><CopyButton text={result.output_dir} label="复制导出目录" /></div>
        <div className="desk-actions desk-output-actions"><button type="button" className="desk-secondary" onClick={openOutput}><FolderOpen size={16} />打开导出目录</button><span>{result.files.length} 个文件</span></div>
        <ul className="desk-export-list" aria-label="导出文件">{result.files.map(file => <li key={file}><FileCode2 size={14} /><span>{file}</span></li>)}</ul>
        {result.warnings.length > 0 && <ul className="desk-warnings">{result.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
      </>}
    </section>}
  </div>
}
