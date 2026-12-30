import { API_BASE, waitForNativeApi } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'

let lastEverythingAutoStartAt = 0

interface RootItem {
  label: string
  path: string
}

interface SearchItem {
  name: string
  path: string
  parent: string
  extension: string
  kind: string
  is_dir: boolean
  size: number
  size_label: string
  modified: string
}

interface SearchIndexStatus {
  running: boolean
  root_path: string
  scanned: number
  indexed: number
  total: number
  engine?: string
  fts?: string
  available?: boolean
  ready?: boolean
  everything_running?: boolean
  version?: string
  message?: string
  admin?: boolean
  needs_admin?: boolean
  config_needs_refresh?: boolean
  started_at: string
  finished_at: string
  error: string
}

interface SearchResponse {
  status: string
  mode?: string
  root: string
  query: string
  count: number
  scanned: number
  elapsed_ms: number
  truncated: boolean
  results: SearchItem[]
  index?: SearchIndexStatus
}

interface ContextMenuState {
  x: number
  y: number
  item: SearchItem
}


interface Props {
  onBack: () => void
  active?: boolean
}


function IconSvg({ kind }: { kind: string }) {
  const common = {
    xmlns: 'http://www.w3.org/2000/svg',
    width: '18',
    height: '18',
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: '2',
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
  }
  if (kind === 'folder') return <svg {...common}><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" /></svg>
  if (kind === 'image') return <svg {...common}><rect x="3" y="5" width="18" height="14" rx="2" /><circle cx="8" cy="10" r="1.5" /><path d="m21 15-5-5L5 19" /></svg>
  if (kind === 'video') return <svg {...common}><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m10 9 5 3-5 3Z" /></svg>
  if (kind === 'audio') return <svg {...common}><path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" /></svg>
  if (kind === 'archive') return <svg {...common}><path d="M21 8v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8" /><path d="M10 3h4v18" /><path d="M3 8h18" /><path d="M8 3h8" /></svg>
  if (kind === 'document') return <svg {...common}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6" /><path d="M8 13h8" /><path d="M8 17h6" /></svg>
  if (kind === 'code') return <svg {...common}><path d="m16 18 6-6-6-6" /><path d="m8 6-6 6 6 6" /><path d="m14.5 4-5 16" /></svg>
  if (kind === 'exe') return <svg {...common}><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M8 9h8" /><path d="M8 15h8" /><path d="M9 4v16" /><path d="M15 4v16" /></svg>
  if (kind === 'disk') return <svg {...common}><ellipse cx="12" cy="5" rx="8" ry="3" /><path d="M4 5v10c0 1.7 3.6 3 8 3s8-1.3 8-3V5" /><path d="M4 10c0 1.7 3.6 3 8 3s8-1.3 8-3" /></svg>
  return <svg {...common}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6" /></svg>
}

function FileKindIcon({ kind }: { kind: string }) {
  return <span className={`file-kind-icon file-kind-${kind || 'file'}`} aria-hidden="true"><IconSvg kind={kind || 'file'} /></span>
}

function modifiedLabel(value: string) {
  return value ? value.replace('T', ' ') : ''
}

function numberLabel(value: number) {
  return Number(value || 0).toLocaleString()
}

const SearchRows = memo(function SearchRows({ items, openPath, showContextMenu }: {
  items: SearchItem[]
  openPath: (path: string, mode: 'open' | 'reveal') => void
  showContextMenu: (event: MouseEvent<HTMLDivElement>, item: SearchItem) => void
}) {
  const body = useRef<HTMLDivElement>(null)
  const [range, setRange] = useState({ start: 0, end: 40, height: 52 })
  const update = useCallback(() => {
    const el = body.current
    const row = el?.querySelector('.global-search-row')
    if (!el || !row || !el.clientHeight) return
    const height = row.getBoundingClientRect().height
    if (!height) return
    const start = Math.max(0, Math.floor(el.scrollTop / height) - 8)
    const end = Math.ceil((el.scrollTop + el.clientHeight) / height) + 8
    setRange(prev => prev.start === start && prev.end === end && prev.height === height ? prev : { start, end, height })
  }, [])

  const start = Math.min(range.start, Math.max(0, items.length - 1))
  const end = Math.min(range.end, items.length)
  useLayoutEffect(() => {
    const el = body.current!
    el.scrollTop = 0
    update()
    const observer = new ResizeObserver(update)
    observer.observe(el)
    return () => observer.disconnect()
  }, [items, update])
  useLayoutEffect(() => {
    const row = body.current?.querySelector('.global-search-row')
    if (!row) return
    const observer = new ResizeObserver(update)
    observer.observe(row)
    return () => observer.disconnect()
  }, [items, start, update])

  return <div className="global-search-body" ref={body} onScroll={update}>
    <div style={{ height: start * range.height }} />
    {items.slice(start, end).map(item => (
      <div
        className="global-search-row"
        key={item.path}
        onDoubleClick={() => openPath(item.path, 'open')}
        onContextMenu={event => showContextMenu(event, item)}
      >
        <div className="global-search-name" title={item.path}>
          <FileKindIcon kind={item.kind} />
          <span>{item.name}</span>
        </div>
        <div className="global-search-path" title={item.parent}>{item.parent}</div>
        <div>{item.size_label || '文件夹'}</div>
        <div>{modifiedLabel(item.modified)}</div>
        <div className="global-search-actions">
          <button className="jbtn" onClick={() => openPath(item.path, 'open')}>打开</button>
          <button className="jbtn" onClick={() => openPath(item.path, 'reveal')}>定位</button>
        </div>
      </div>
    ))}
    <div style={{ height: (items.length - end) * range.height }} />
  </div>
})

export default function GlobalSearch({ onBack, active = true }: Props) {
  const [roots, setRoots] = useState<RootItem[]>([])
  const [rootPath, setRootPath] = useState('__ALL_DRIVES__')
  const [query, setQuery] = useState('')
  const [extensions, setExtensions] = useState('')
  const [includeFiles, setIncludeFiles] = useState(true)
  const [includeDirs, setIncludeDirs] = useState(true)
  const [caseSensitive, setCaseSensitive] = useState(false)
  const [maxResults, setMaxResults] = useState('1000')
  const [maxDepth, setMaxDepth] = useState('0')
  const [minSize, setMinSize] = useState('')
  const [maxSize, setMaxSize] = useState('')
  const [loading, setLoading] = useState(false)
  const [startingEverything, setStartingEverything] = useState(false)
  const [indexStatus, setIndexStatus] = useState<SearchIndexStatus | null>(null)
  const [status, setStatus] = useState('打开全局搜索会自动启动内置 Everything 搜索服务。')
  const [response, setResponse] = useState<SearchResponse | null>(null)
  const [contextMenu, setContextMenu] = useState<ContextMenuState | null>(null)
  const activeSeenRef = useRef(false)

  const refreshIndexStatus = async () => {
    try {
      const payload = await fetch(`${API_BASE}/api/files/search/index/status`).then(res => res.json())
      setIndexStatus(payload)
    } catch {
      setStatus('读取 Everything 状态失败。')
    }
  }

  useEffect(() => {
    fetch(`${API_BASE}/api/files/search/roots`)
      .then(res => res.json())
      .then(payload => {
        const items = Array.isArray(payload.roots) ? payload.roots : []
        setRoots(items)
        setRootPath(items.find((item: RootItem) => item.path === '__ALL_DRIVES__')?.path || items[0]?.path || '')
      })
      .catch(() => setStatus('读取搜索范围失败。'))
  }, [])

  useEffect(() => {
    if (!active) {
      activeSeenRef.current = false
      return
    }
    if (activeSeenRef.current) return
    activeSeenRef.current = true
    const now = Date.now()
    if (now - lastEverythingAutoStartAt < 2500) {
      if (!indexStatus) void refreshIndexStatus()
      return
    }
    lastEverythingAutoStartAt = now
    void rebuildIndex(true)
  }, [active])

  useEffect(() => {
    if (!active || !indexStatus?.running) return
    const timer = window.setInterval(() => void refreshIndexStatus(), 1200)
    return () => window.clearInterval(timer)
  }, [active, indexStatus?.running])

  useEffect(() => {
    const closeMenu = () => setContextMenu(null)
    const closeOnEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') setContextMenu(null)
    }
    window.addEventListener('click', closeMenu)
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      window.removeEventListener('click', closeMenu)
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [])

  const summaryText = useMemo(() => {
    if (!response) return status
    if (response.status === 'empty-index' || response.status === 'everything-error') {
      return response.index?.message || status
    }
    const tail = response.truncated ? '，结果较多，已按最大结果数显示' : ''
    return `Everything 查询命中 ${numberLabel(response.count)} 项，数据库返回 ${numberLabel(response.scanned)} 项，用时 ${response.elapsed_ms} ms${tail}`
  }, [response, status])

  const indexText = useMemo(() => {
    if (!indexStatus) return 'Everything 状态未知'
    if (indexStatus.ready) {
      if (indexStatus.total <= 0 && indexStatus.message) {
        const version = indexStatus.version ? `，v${indexStatus.version}` : ''
        return `${indexStatus.message}${version}`
      }
      const total = indexStatus.total > 0 ? `，数据库 ${numberLabel(indexStatus.total)} 项` : ''
      const version = indexStatus.version ? `，v${indexStatus.version}` : ''
      return `Everything 已就绪${version}${total}`
    }
    if (indexStatus.running) return 'Everything 启动中'
    return indexStatus.message || indexStatus.error || 'Everything 已内置，等待启动'
  }, [indexStatus])

  async function chooseFolder() {
    const api = await waitForNativeApi()
    const selected = await api?.choose_folder?.()
    if (selected) setRootPath(String(selected))
  }

  async function rebuildIndex(automatic = false) {
    if (startingEverything) return
    setStartingEverything(true)
    setStatus(automatic
      ? '正在自动启动 Everything 搜索服务。首次运行可能需要等待它完成本机索引。'
      : '正在启动 Everything 搜索服务。首次运行可能需要等待它完成本机索引。')
    try {
      const payload = await fetch(`${API_BASE}/api/files/search/index/rebuild`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ root_path: rootPath || '__ALL_DRIVES__' }),
      }).then(res => res.json())
      setIndexStatus(payload)
      setStatus(payload?.message || (payload?.ready ? 'Everything 已就绪。' : 'Everything 启动请求已发送。'))
    } catch {
      setStatus(automatic ? '自动启动 Everything 失败，请点击启动/刷新 Everything 重试。' : '启动 Everything 失败。')
    } finally {
      setStartingEverything(false)
    }
  }

  async function runSearch() {
    if (loading) return
    const root = rootPath.trim()
    if (!root) {
      setStatus('请先选择搜索范围。')
      return
    }
    setLoading(true)
    setStatus('正在调用 Everything 查询...')
    try {
      const res = await fetch(`${API_BASE}/api/files/search`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          root_path: root,
          query,
          extensions,
          include_files: includeFiles,
          include_dirs: includeDirs,
          case_sensitive: caseSensitive,
          max_results: Number(maxResults) || 1000,
          max_depth: Number(maxDepth) || 0,
          min_size: Number(minSize) || 0,
          max_size: Number(maxSize) || 0,
        }),
      })
      const payload = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(payload.detail || '搜索失败')
      setResponse(payload)
      if (payload.index) setIndexStatus(payload.index)
      if (payload.status === 'empty-index') {
        setStatus(payload.index?.message || 'Everything 数据库暂为空，请等待索引完成后再搜索。')
      } else if (payload.status === 'everything-error') {
        setStatus(payload.index?.message || 'Everything 查询失败。')
      } else {
        setStatus('搜索完成。')
      }
    } catch (error: any) {
      setResponse(null)
      setStatus(error?.message || '搜索失败。')
    } finally {
      setLoading(false)
    }
  }

  const openPath = useCallback(async (path: string, mode: 'open' | 'reveal') => {
    try {
      await fetch(`${API_BASE}/api/files/open`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path, mode }),
      })
    } catch {
      setStatus('打开路径失败。')
    }
  }, [])

  const showContextMenu = useCallback((event: MouseEvent<HTMLDivElement>, item: SearchItem) => {
    event.preventDefault()
    setContextMenu({
      x: Math.min(event.clientX, window.innerWidth - 210),
      y: Math.min(event.clientY, window.innerHeight - 132),
      item,
    })
  }, [])

  async function runContextAction(mode: 'open' | 'reveal') {
    if (!contextMenu) return
    const target = contextMenu.item.path
    setContextMenu(null)
    await openPath(target, mode)
  }

  function handleSearchKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault()
      void runSearch()
    }
  }

  return (
    <div className="global-search-page">
      <WorkspaceHeader legacy={() => <div className="jigsaw-header compact">
        <button className="jbtn" onClick={onBack}>返回</button>
        <h2>全局搜索</h2>
        <p>内置 Everything 搜索本地文件名，支持整台电脑、通配符、过滤、打开和定位。</p>
      </div>} />

      <section className="global-search-panel">
        <div className="global-search-indexbar">
          <strong>{indexText}</strong>
          <button className="jbtn" onClick={() => rebuildIndex(false)} disabled={startingEverything || Boolean(indexStatus?.running)}>
            {startingEverything || indexStatus?.running ? '启动中' : '启动/刷新 Everything'}
          </button>
        </div>
        <div className="global-search-mainbar">
          <div className="global-search-root">
            <label>搜索范围</label>
            <div className="global-search-root-row">
              <select className="jinp" value={rootPath} onChange={event => setRootPath(event.target.value)}>
                {roots.map(item => (
                  <option key={item.path} value={item.path}>{item.label} - {item.path === '__ALL_DRIVES__' ? '全部磁盘' : item.path}</option>
                ))}
              </select>
              <button className="jbtn" onClick={chooseFolder}>选择目录</button>
            </div>
            <input className="jinp" value={rootPath} onChange={event => setRootPath(event.target.value)} placeholder="也可以直接粘贴路径" />
          </div>
          <div className="global-search-query">
            <label>关键词</label>
            <div className="global-search-query-row">
              <input
                className="jinp global-search-input"
                value={query}
                onChange={event => setQuery(event.target.value)}
                onKeyDown={handleSearchKey}
                placeholder="输入 apk、*.jpg、report 这类文件名或路径片段"
                autoFocus
              />
              <button className="jbtn jbtn-run" onClick={runSearch} disabled={loading}>
                {loading ? '搜索中' : '开始搜索'}
              </button>
            </div>
          </div>
        </div>

        <div className="global-search-filters">
          <label className="jfield">
            <span>扩展名</span>
            <input className="jinp" value={extensions} onChange={event => setExtensions(event.target.value)} placeholder="jpg,png,pdf" />
          </label>
          <label className="jfield">
            <span>最大结果</span>
            <input className="jinp" value={maxResults} onChange={event => setMaxResults(event.target.value)} />
          </label>
          <label className="jfield">
            <span>深度</span>
            <input className="jinp" value={maxDepth} onChange={event => setMaxDepth(event.target.value)} placeholder="0 不限制" />
          </label>
          <label className="jfield">
            <span>最小大小(B)</span>
            <input className="jinp" value={minSize} onChange={event => setMinSize(event.target.value)} />
          </label>
          <label className="jfield">
            <span>最大大小(B)</span>
            <input className="jinp" value={maxSize} onChange={event => setMaxSize(event.target.value)} />
          </label>
          <label className="jcheck">
            <input type="checkbox" checked={includeFiles} onChange={event => setIncludeFiles(event.target.checked)} />
            文件
          </label>
          <label className="jcheck">
            <input type="checkbox" checked={includeDirs} onChange={event => setIncludeDirs(event.target.checked)} />
            文件夹
          </label>
          <label className="jcheck">
            <input type="checkbox" checked={caseSensitive} onChange={event => setCaseSensitive(event.target.checked)} />
            区分大小写
          </label>
        </div>
      </section>

      <section className="global-search-results">
        <div className="global-search-status">
          <strong>{summaryText}</strong>
          <span>{response?.root || (rootPath === '__ALL_DRIVES__' ? '整个电脑' : rootPath)}</span>
        </div>
        <div className="global-search-table">
          <div className="global-search-head">
            <span>名称</span>
            <span>路径</span>
            <span>大小</span>
            <span>修改时间</span>
            <span>操作</span>
          </div>
          {response?.results?.length ? (
            <SearchRows items={response.results} openPath={openPath} showContextMenu={showContextMenu} />
          ) : (
            <div className="global-search-body">
              <div className="global-search-empty">
                {loading ? '正在搜索，请稍候。' : '暂无结果。打开本页会自动启动 Everything，就绪后输入关键词搜索。'}
              </div>
            </div>
          )}
        </div>
      </section>
      {contextMenu ? (
        <div
          className="global-search-context-menu"
          style={{ left: contextMenu.x, top: contextMenu.y }}
          onClick={event => event.stopPropagation()}
          onContextMenu={event => event.preventDefault()}
        >
          <button onClick={() => runContextAction('open')}>打开文件</button>
          <button onClick={() => runContextAction('reveal')}>打开文件路径</button>
          <div className="global-search-context-path" title={contextMenu.item.path}>{contextMenu.item.name}</div>
        </div>
      ) : null}
    </div>
  )
}
