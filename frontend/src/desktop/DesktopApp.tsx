import { canCloseNotebook } from '../pages/notebook/closeGuard'
import { ArrowRight, ChevronRight, LayoutGrid, Moon, Search, Sun, Wrench, X } from 'lucide-react'
import { Suspense, lazy, useCallback, useEffect, useRef, useState, type CSSProperties } from 'react'
import { WorkspaceFrame } from '../WorkspaceHeader'
import { API_BASE } from '../localApi'
import { applyWindowTheme, connectLocalBackend } from './bridge'
import { catalog, groups, pages, utilityPages, type ToolId } from './catalog'
import ExistingTool from './ExistingTool'
import { SqlTool, TimestampTool, type SqlStatus, type TimestampResult } from './tools'
import type { WorkspaceAppearance } from './SettingsAndAbout'

const SettingsAndAbout = lazy(() => import('./SettingsAndAbout'))

type Page = 'home' | ToolId
type Theme = 'light' | 'dark'
type BackendStatus = { state: 'starting' } | { state: 'ready'; address: string } | { state: 'failed'; message: string }

function initialTheme(): Theme {
  try { return localStorage.getItem('hxy-desktop-theme') === 'dark' ? 'dark' : 'light' }
  catch { return 'light' }
}

function SearchDialog({ onClose, onOpen }: { onClose: () => void; onOpen: (id: ToolId) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const results = pages.filter(tool => {
    const searchable = `${tool.id} ${tool.name} ${tool.description}`.toLowerCase().replace(/\s/g, '')
    return terms.every(term => searchable.includes(term))
  })

  useEffect(() => { dialog.current?.showModal(); input.current?.focus() }, [])

  return <dialog ref={dialog} className="desk-search-dialog" aria-label="查找工具" onClose={onClose} onClick={event => { if (event.target === event.currentTarget) dialog.current?.close() }}>
    <section>
      <form className="desk-search-entry" onSubmit={event => { event.preventDefault(); if (results[0]) onOpen(results[0].id) }}>
        <Search size={20} />
        <input ref={input} value={query} placeholder="输入工具名，例如 SQL 或时间戳" aria-label="工具名称" onChange={event => setQuery(event.target.value)} />
        <button className="desk-icon-button" aria-label="关闭搜索" type="button" onClick={() => dialog.current?.close()}><X size={18} /></button>
      </form>
      <div className="desk-search-results">
        {results.map(tool => <button key={tool.id} type="button" onClick={() => onOpen(tool.id)}><tool.icon size={19} /><span><strong>{tool.name}</strong><small>{tool.description}</small></span><ArrowRight size={16} /></button>)}
        {!results.length && <p>没有找到匹配的工具。</p>}
      </div>
    </section>
  </dialog>
}

function Overview({ onOpen }: { onOpen: (id: ToolId) => void }) {
  return <div className="desk-overview">
    <header><h1>工具箱</h1></header>
    {groups.map(group => <section aria-labelledby={`desk-group-${group.id}`} className="desk-tool-group" key={group.id}>
      <h2 id={`desk-group-${group.id}`}>{group.name}</h2>
      <div className="desk-tool-list">
        {catalog.filter(tool => tool.group === group.id).map(tool => <button className="desk-tool-entry" type="button" key={tool.id} onClick={() => onOpen(tool.id)}>
          <span className={`desk-tool-symbol ${group.color}`} aria-hidden="true"><tool.icon size={20} /></span>
          <span className="desk-entry-name">{tool.name}</span>
          <span className="desk-entry-description">{tool.description}</span>
          <ChevronRight size={17} aria-hidden="true" />
        </button>)}
      </div>
    </section>)}
  </div>
}

function BackendMessage({ status, onRetry }: { status: Exclude<BackendStatus, { state: 'ready' }>; onRetry: () => void }) {
  if (status.state === 'starting') return <div className="desk-page"><p role="status">正在启动本地工具服务…</p></div>
  return <div className="desk-page"><p className="desk-error" role="alert">{status.message}</p>
    <button className="desk-secondary desk-backend-retry" type="button" onClick={onRetry}>重新连接</button>
  </div>
}

export default function DesktopApp() {
  const [page, setPage] = useState<Page>('home')
  const [tabs, setTabs] = useState<ToolId[]>([])
  const [search, setSearch] = useState(false)
  const [theme, setTheme] = useState(initialTheme)
  const [appearance, setAppearance] = useState<WorkspaceAppearance>({ fontSize: 14, background: '', opacity: 0.5 })
  const [timestamp, setTimestamp] = useState<TimestampResult | null>(null)
  const [sql, setSql] = useState<SqlStatus | null>(null)
  const [backend, setBackend] = useState<BackendStatus>({ state: 'starting' })
  const main = useRef<HTMLElement>(null)
  const activeTool = pages.find(tool => tool.id === page)
  const utility = utilityPages.find(tool => tool.id === page)
  const visitedUtility = utilityPages.some(tool => tabs.includes(tool.id))
  const sqlRunning = sql?.state === 'running'

  const startBackend = useCallback(async () => {
    setBackend({ state: 'starting' })
    try {
      const address = await connectLocalBackend()
      setBackend({ state: 'ready', address })
      const response = await fetch(`${address}/api/config`)
      if (response.ok) {
        const config = await response.json()
        if (config.theme === 'dark' || config.theme === 'light') setTheme(config.theme)
        setAppearance({
          fontSize: config.font_size || 14,
          background: config.home_background_image ? `${address}/api/images/preview?path=${encodeURIComponent(config.home_background_image)}` : '',
          opacity: (config.home_background_opacity ?? 50) / 100,
        })
      }
    } catch (error) {
      setBackend({ state: 'failed', message: error instanceof Error ? error.message : String(error) })
    }
  }, [])

  useEffect(() => { void startBackend() }, [startBackend])
  useEffect(() => { main.current?.scrollTo(0, 0) }, [page])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    applyWindowTheme(theme)
    try { localStorage.setItem('hxy-desktop-theme', theme) } catch { /* The window still uses the selected theme. */ }
  }, [theme])

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setSearch(true)
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])

  function changeTheme() {
    const next = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    if (backend.state === 'ready') void fetch(`${API_BASE}/api/config`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ theme: next }),
    }).catch(() => {})
  }

  function openTool(id: ToolId) {
    setTabs(current => current.includes(id) ? current : [...current, id])
    setPage(id)
    setSearch(false)
  }

  async function closeTool(id: ToolId) {
    if (id === 'notebook' && !await canCloseNotebook()) {
      setPage('notebook')
      return
    }
    const index = tabs.indexOf(id)
    const rest = tabs.filter(tab => tab !== id)
    setTabs(current => current.filter(tab => tab !== id))
    setPage(current => current === id ? (rest[index] ?? rest[index - 1] ?? 'home') : current)
  }

  const goHome = useCallback(() => setPage('home'), [])
  const style = {
    '--font-size-base': `${appearance.fontSize}px`,
    '--desk-background': appearance.background ? `url("${appearance.background}")` : 'none',
    '--desk-background-opacity': appearance.opacity,
  } as CSSProperties

  return <div className={`desk-shell${appearance.background ? ' desk-with-wallpaper' : ''}`} style={style}>
    <header className="desk-topbar">
      <button type="button" className="desk-brand" onClick={goHome}><span className="desk-mark"><Wrench size={17} /></span>HXY 工具箱</button>
      <div className="desk-breadcrumb"><button type="button" onClick={goHome}>工作区</button><ChevronRight size={15} /><span>{activeTool?.name ?? '总览'}</span></div>
      <div className="desk-toolbar">
        <button type="button" className="desk-search-trigger" onClick={() => setSearch(true)}><Search size={16} /><span>查找工具</span><kbd>Ctrl K</kbd></button>
        <div className="desk-toolbar-divider" />
        <button type="button" className="desk-icon-button" aria-label={theme === 'dark' ? '切换浅色主题' : '切换深色主题'} title={theme === 'dark' ? '切换浅色主题' : '切换深色主题'} onClick={changeTheme}>
          {theme === 'dark' ? <Sun size={18} /> : <Moon size={17} />}
        </button>
      </div>
    </header>

    <div className="desk-workspace">
      <aside className="desk-sidebar">
        <nav aria-label="工具导航">
          <button type="button" className="desk-nav-item" aria-current={page === 'home' ? 'page' : undefined} onClick={goHome}><LayoutGrid size={17} /><span>总览</span></button>
          {groups.map(group => <details className="desk-nav-section" key={group.id} open={group.id === 'data'}>
            <summary>{group.name}<ChevronRight size={13} /></summary>
            {catalog.filter(tool => tool.group === group.id).map(tool => <button key={tool.id} type="button" className="desk-nav-item" aria-current={tool.id === page ? 'page' : undefined} onClick={() => openTool(tool.id)}><tool.icon size={17} /><span>{tool.name}</span>{tool.id === 'sql' && sqlRunning && <span className="desk-running-dot" aria-label="正在运行" />}</button>)}
          </details>)}
          {tabs.length > 0 && <div className="desk-nav-section desk-history">
            <h2>已打开</h2>
            {tabs.map(id => {
              const tool = pages.find(tool => tool.id === id)!
              return <div className={`desk-tab-row${id === page ? ' desk-tab-active' : ''}`} key={id}>
                <button className="desk-nav-item" type="button" onClick={() => setPage(id)} aria-current={id === page ? 'page' : undefined}><tool.icon size={16} /><span>{tool.name}</span></button>
                <button className="desk-icon-button desk-close-tab" type="button" aria-label={`关闭${tool.name}标签`} onClick={() => closeTool(id)}><X size={14} /></button>
              </div>
            })}
          </div>}
        </nav>
        <div className="desk-sidebar-utility" aria-label="设置与关于">
          {utilityPages.map(tool => <button key={tool.id} className="desk-icon-button" type="button" title={tool.name} aria-label={tool.name} aria-current={tool.id === page ? 'page' : undefined} onClick={() => openTool(tool.id)}><tool.icon size={17} /></button>)}
          <span className="desk-local-state" title={backend.state === 'failed' ? backend.message : undefined}><span className={`desk-local-dot ${backend.state}`}/>{backend.state === 'ready' ? '本地运行' : backend.state === 'starting' ? '启动中' : '服务未连接'}</span>
        </div>
      </aside>

      <main className="desk-main" id="desk-main" tabIndex={-1} ref={main}>
        {page === 'home' && <Overview onOpen={openTool} />}
        <div className="desk-page" hidden={page !== 'timestamp'}><TimestampTool result={timestamp} onResult={setTimestamp} /></div>
        <div className="desk-page" hidden={page !== 'sql'}><SqlTool status={sql} onStatus={setSql} /></div>
        {activeTool && !activeTool.local && backend.state !== 'ready' && <BackendMessage status={backend} onRetry={() => void startBackend()} />}
        {tabs.map(id => {
          const tool = catalog.find(tool => tool.id === id)
          if (!tool || id === 'timestamp' || id === 'sql' || (!tool.local && backend.state !== 'ready')) return null
          return <div className={`desk-page desk-existing-tool desk-tool-${id}`} key={`${id}:${!tool.local && backend.state === 'ready' ? backend.address : ''}`} hidden={page !== id}>
            <WorkspaceFrame title={tool.name} description={tool.description} icon={<tool.icon size={21} />}>
              <Suspense fallback={<p role="status">正在加载工具…</p>}><ExistingTool id={id} active={page === id} onBack={goHome} theme={theme} /></Suspense>
            </WorkspaceFrame>
          </div>
        })}
        {visitedUtility && backend.state === 'ready' && <div className="desk-page desk-existing-tool desk-utility-page" hidden={!utility}>
          <Suspense fallback={<p role="status">正在加载…</p>}>
            <SettingsAndAbout section={utility?.id ?? 'settings'} theme={theme} onTheme={setTheme} onAppearance={setAppearance} />
          </Suspense>
        </div>}
      </main>
    </div>

    {search && <SearchDialog onClose={() => setSearch(false)} onOpen={openTool} />}
  </div>
}
