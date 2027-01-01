import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { BookOpen, CalendarDays, FilePlus2, FolderOpen, FolderPlus, PanelLeft, RefreshCw,
  Save, Search, X, type LucideIcon } from 'lucide-react'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { isTauri } from '@tauri-apps/api/core'
import { waitForNativeApi } from '../localApi'
import { registerNotebookGuard } from './notebook/closeGuard'
import { api, dirty, files, flush, parent, readNote, title, type NodeInfo, type Note } from './notebook/vault'
import { Picker, SearchPanel, Tree } from './notebook/Explorer'
import './notebook/notebook.css'

type Dialog =
  | { kind: 'create'; itemType: 'file' | 'folder'; parent: string; value: string }
  | { kind: 'rename'; node: NodeInfo; value: string }
  | { kind: 'delete'; node: NodeInfo }
type Vault = { name: string; vault: string; tree: NodeInfo }
const belongs = (path: string, folder: string) => path === folder || path.startsWith(folder + '/')

function Icon({ icon: Symbol, label, selected, run }: {
  icon: LucideIcon; label: string; selected?: boolean; run: () => void
}) {
  return <button className="nb-icon" aria-label={label} title={label} aria-pressed={selected} onClick={run}><Symbol size={17} /></button>
}

export default function NotebookWorkbench({ active }: { active: boolean; onBack: () => void }) {
  const [vault, setVault] = useState<Vault>()
  const [expanded, setExpanded] = useState(new Set<string>())
  const [folder, setFolder] = useState('')
  const [side, setSide] = useState<'files' | 'search' | ''>('files')
  const [width, setWidth] = useState(222)
  const [picker, setPicker] = useState(false)
  const [menu, setMenu] = useState<{ x: number; y: number; node: NodeInfo }>()
  const [dialog, setDialog] = useState<Dialog>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const tabs = useRef<Note[]>([])
  const [note, setNote] = useState<Note>()
  const [, render] = useState(0)
  const editor = useRef<HTMLTextAreaElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const navigation = useRef(0)
  const doc = note?.path || ''
  const entries = useMemo(() => vault ? files(vault.tree) : [], [vault])
  useLayoutEffect(() => {
    if (body.current) body.current.inert = busy
  }, [busy])

  const notify = useCallback(() => render(v => v + 1), [])

  const focus = useCallback((tab?: Note) => {
    setNote(tab)
    setMessage('')
    const directory = parent(tab?.path || '')
    setFolder(directory)
    setExpanded(old => {
      const next = new Set(old)
      for (let path = directory; path; path = parent(path)) next.add(path)
      return next
    })
    render(v => v + 1)
  }, [])

  const open = useCallback(async (path: string, reload = false) => {
    const id = ++navigation.current
    try {
      let item = tabs.current.find(t => t.path === path)
      if (!item || reload) {
        const next = await readNote(path)
        if (id !== navigation.current) return
        if (item) {
          tabs.current[tabs.current.indexOf(item)] = next
        } else tabs.current.push(next)
        item = next
      }
      focus(item)
    } catch (err: any) { if (id === navigation.current) setMessage(err.message) }
  }, [focus])

  const saveAll = useCallback(async () => {
    for (const tab of tabs.current) {
      if (!await flush(tab, notify)) { focus(tab); return false }
    }
    const pending = tabs.current.find(dirty)
    if (pending) { focus(pending); return false }
    return true
  }, [notify, focus])

  useEffect(() => {
    let alive = true
    void Promise.all([api<Vault>('status'), api<NodeInfo>('tree')]).then(([info, tree]) => {
      if (!alive) return
      setVault({ ...info, tree })
      const first = files(tree)[0]
      if (first) void open(first.path)
    }).catch(error => { if (alive) setMessage(error.message) })
    return () => { alive = false; navigation.current++ }
  }, [open])

  useEffect(() => {
    const guard = async () => {
      if (lock.current) return false
      const ok = await saveAll()
      if (!ok) {
        setDialog(undefined)
        setPicker(false)
        setMenu(undefined)
      }
      return ok
    }
    const unregister = registerNotebookGuard(guard)
    function beforeUnload(e: BeforeUnloadEvent) {
      if (tabs.current.some(dirty)) { e.preventDefault(); e.returnValue = '' }
    }
    window.addEventListener('beforeunload', beforeUnload)
    const listener = isTauri() ? getCurrentWindow().onCloseRequested(async e => {
      if (!await guard()) e.preventDefault()
    }).catch(() => undefined) : undefined
    return () => {
      unregister()
      window.removeEventListener('beforeunload', beforeUnload)
      void listener?.then(stop => stop?.())
    }
  }, [saveAll])

  useEffect(() => {
    if (!active) return
    body.current?.querySelector('.nb-tabs [aria-current=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    if (note && !lock.current && !dialog && !picker) editor.current?.focus()
  }, [active, note])

  function change(tab: Note, value: string, composing: boolean) {
    const wasDirty = dirty(tab)
    tab.content = value
    clearTimeout(tab.timer)
    if (!dirty(tab)) {
      tab.conflict = false
      tab.error = undefined
    } else if (!composing && !tab.conflict) {
      tab.timer = window.setTimeout(() => void flush(tab, notify), 700)
    }
    if (wasDirty !== dirty(tab)) notify()
  }

  const create = useCallback((itemType: 'file' | 'folder' = 'file', directory = folder, value = '') => {
    setDialog({ kind: 'create', itemType, parent: directory, value })
  }, [folder])

  const run = useCallback(async (action: () => Promise<void>, save = true) => {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setMessage('')
    navigation.current++
    try {
      if (save && !await saveAll()) { setDialog(undefined); return }
      await action()
    } catch (error: any) { setMessage(error.message) }
    finally {
      lock.current = false
      setBusy(false)
      requestAnimationFrame(() => { if (!document.querySelector('[role=dialog]')) editor.current?.focus() })
    }
  }, [saveAll])

  const refresh = useCallback(async () => {
    if (vault) setVault({ ...vault, tree: await api<NodeInfo>('tree') })
  }, [vault])

  function reload() {
    void run(async () => {
      await refresh()
      if (doc) await open(doc, true)
    })
  }

  function chooseVault() {
    void run(async () => {
      const native = await waitForNativeApi()
      const path = await native?.choose_folder?.()
      if (!path) return
      const data = await api<Vault>('open-folder', { path })
      tabs.current = []
      setExpanded(new Set())
      setSide('files')
      focus()
      setVault(data)
      const first = files(data.tree)[0]
      if (first) await open(first.path)
    })
  }

  function close(tab: Note) {
    if (tab.error && !tab.saving && dirty(tab)) {
      if (!confirm('此笔记未能保存。确定放弃本地修改并关闭此标签？')) return
      tab.content = tab.saved
    }
    void run(async () => {
      if (!await flush(tab, notify)) { focus(tab); return }
      const i = tabs.current.indexOf(tab)
      tabs.current.splice(i, 1)
      if (tab === note) focus(tabs.current[i] || tabs.current[i - 1])
      else notify()
    }, false)
  }

  const remap = useCallback((source: string, target: string) => {
    const moved = (path: string) => belongs(path, source) ? (target ? target + path.slice(source.length) : '') : path
    tabs.current = tabs.current.filter(t => {
      t.path = moved(t.path)
      return Boolean(t.path)
    })
    if (note && !note.path) focus(tabs.current[0])
    setExpanded(old => new Set([...old].map(moved).filter(Boolean).concat(parent(target))))
    setFolder(old => moved(old))
  }, [note, focus])

  const move = useCallback((source: string, dest: string) => {
    if (!source || source === dest || parent(source) === dest) return
    void run(async () => {
      const data = await api<{ path: string }>('move', { source, target_folder: dest })
      remap(source, data.path)
      await refresh()
    })
  }, [run, remap, refresh])

  function submit() {
    if (!dialog) return
    void run(async () => {
      if (dialog.kind === 'create') {
        const data = await api<{ path: string }>('create', { type: dialog.itemType, name: dialog.value, parent: dialog.parent })
        setDialog(undefined)
        if (dialog.itemType === 'file') { setSide('files'); await open(data.path) }
        else { setFolder(data.path); setExpanded(old => new Set(old).add(dialog.parent).add(data.path)) }
      } else {
        const path = dialog.node.path
        const data = await api<{ path?: string }>(dialog.kind, { path, ...(dialog.kind === 'rename' ? { name: dialog.value } : {}) })
        remap(path, data.path || '')
        setDialog(undefined)
      }
      await refresh()
    })
  }

  const toggle = useCallback((path: string) => {
    setFolder(path)
    setExpanded(old => {
      const next = new Set(old)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  }, [])

  const context = useCallback((e: React.MouseEvent, node: NodeInfo) => {
    e.preventDefault()
    e.stopPropagation()
    setMenu({ x: Math.min(window.innerWidth - 210, e.clientX), y: Math.min(window.innerHeight - 200, e.clientY), node })
  }, [])

  function daily() {
    const now = new Date()
    const name = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-')
    const today = ['.txt', '.md', '.markdown'].map(ext => entries.find(n => n.path.toLowerCase() === name + ext)).find(Boolean)
    if (today?.path === doc) { editor.current?.focus(); return }
    if (today) { void open(today.path); return }
    if (!vault) return
    void run(async () => {
      const data = await api<{ path: string }>('create', { type: 'file', name, parent: '' })
      await open(data.path)
      await refresh()
    })
  }

  useEffect(() => {
    if (!active) return
    function keys(e: KeyboardEvent) {
      if (e.isComposing || busy) return
      if (e.key === 'Escape') {
        if (dialog || menu || picker) { setDialog(undefined); setMenu(undefined); setPicker(false); setMessage('') }
        return
      }
      if (!(e.ctrlKey || e.metaKey) || dialog || picker || document.querySelector('.desk-search-dialog[open]')) return
      const shortcuts: Record<string, () => void> = {
        s: () => { if (note) void flush(note, notify) },
        o: () => setPicker(true), n: () => create(),
        w: () => { if (note) close(note) },
        'shift+f': () => setSide('search'),
      }
      const action = shortcuts[(e.shiftKey ? 'shift+' : '') + e.key.toLowerCase()]
      if (action) { e.preventDefault(); e.stopPropagation(); action() }
    }
    window.addEventListener('keydown', keys, true)
    return () => window.removeEventListener('keydown', keys, true)
  })

  return (<div className="nb" ref={body} aria-busy={busy}>
    {side && <aside className="nb-side" style={{ width }}>
      <div className="nb-row">
        <strong>{side === 'files' ? '笔记' : '搜索'}</strong>
        <div className="nb-grow" />
        <Icon icon={Search} label="全文搜索 Ctrl+Shift+F" selected={side === 'search'} run={() => setSide(side === 'search' ? 'files' : 'search')} />
        <Icon icon={FilePlus2} label="新建笔记 Ctrl+N" run={() => create()} />
        <Icon icon={FolderPlus} label="新建文件夹" run={() => create('folder')} />
        <Icon icon={RefreshCw} label="刷新文件树" run={reload} />
      </div>
      {side === 'files' && vault && <Tree tree={vault.tree} expanded={expanded} folder={folder} path={doc}
        menu={context} open={open} move={move} toggle={toggle} />}
      {side === 'search' && <SearchPanel key={vault?.vault} open={open} />}
      <button className="nb-vault" title={vault?.vault} onClick={chooseVault}>
        <FolderOpen size={15} /><span>{vault?.name || '打开笔记库'}</span><small>{entries.length}</small>
      </button>
      <div className="nb-resize" onPointerDown={e => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={e => {
          if (e.currentTarget.hasPointerCapture(e.pointerId))
            setWidth(Math.max(165, Math.min(430, e.clientX - e.currentTarget.parentElement!.getBoundingClientRect().left)))
        }} />
    </aside>}
    <section className="nb-center">
      <div className="nb-bar">
        <Icon icon={PanelLeft} label="切换文件列表" run={() => setSide(side ? '' : 'files')} />
        <div className="nb-tabs">
          {tabs.current.map(tab => <div key={tab.path} className="nb-tab" aria-current={tab === note}>
            <button title={tab.path} onClick={() => void open(tab.path)}>{dirty(tab) ? '● ' : ''}{title(tab.path)}</button>
            <button aria-label={'关闭 ' + tab.path} onClick={() => close(tab)}><X size={13} /></button>
          </div>)}
        </div>
        <div className="nb-grow" />
        <button className="nb-today" onClick={daily} disabled={!vault}><CalendarDays size={16} />今天的日记</button>
        <Icon icon={Save} label="保存 Ctrl+S" run={() => { if (note) void flush(note, notify) }} />
      </div>
      {note?.error && <div className="nb-warning" role="alert">{note.error}
        {note.conflict ? <>
          <button onClick={() => { if (confirm('放弃此标签的修改并读取磁盘版本？')) void run(() => open(doc, true), false) }}>重新加载</button>
          <button onClick={() => { if (confirm('确定覆盖磁盘上的外部修改？')) void flush(note, notify, true) }}>覆盖保存</button>
        </> : <button onClick={() => void flush(note, notify)}>重试</button>}
      </div>}
      {tabs.current.map(tab => <textarea key={tab.id} ref={tab === note ? editor : null}
        hidden={tab !== note} className="nb-text" aria-label={tab.path} spellCheck={false}
        defaultValue={tab.saved} placeholder="开始记录…"
        onCompositionStart={() => clearTimeout(tab.timer)}
        onCompositionEnd={e => change(tab, e.currentTarget.value, false)}
        onChange={e => change(tab, e.target.value, (e.nativeEvent as InputEvent).isComposing)}
      />)}
      {!note && <div className="nb-empty">
        <BookOpen size={34} /><h2>{vault?.name || '做题笔记'}</h2>
        <button onClick={daily}>今天的日记</button>
        <button onClick={() => create()}>新建笔记 <kbd>Ctrl N</kbd></button>
        <button onClick={() => setPicker(true)}>打开笔记 <kbd>Ctrl O</kbd></button>
        <button onClick={chooseVault}>打开笔记文件夹</button>
      </div>}
      <footer><span role="status" title={message}>{message || (busy ? '处理中…' : note ?
        note.error ? '保存失败' : note.saving ? '保存中…' : dirty(note) ? '未保存' : '已保存' : '')}</span>
        {note && <><span title={doc}>{doc}</span><span>纯文本</span></>}
      </footer>
    </section>
    {picker && <Picker label="快速切换笔记" items={entries.map(n => n.path)}
      close={() => setPicker(false)} choose={value => { setPicker(false); void open(value) }} />}
    {menu && <div className="nb-overlay nb-clickaway" onClick={() => setMenu(undefined)} onContextMenu={e => { e.preventDefault(); setMenu(undefined) }}>
      <div className="note-context-menu" style={{ left: menu.x, top: menu.y }}>
        {menu.node.type === 'file' ? <button onClick={() => void open(menu.node.path)}>打开</button> : <>
          <button onClick={() => create('file', menu.node.path)}>新建笔记</button>
          <button onClick={() => create('folder', menu.node.path)}>新建文件夹</button>
        </>}
        {menu.node.path && <>
          <button onClick={() => setDialog({ kind: 'rename', node: menu.node, value: menu.node.name })}>重命名</button>
          <button className="danger" onClick={() => setDialog({ kind: 'delete', node: menu.node })}>删除</button>
        </>}
      </div>
    </div>}
      {dialog ? (
        <div className="note-dialog-overlay" role="presentation" onMouseDown={() => { if (!busy) setDialog(undefined) }}>
          <div className={`note-dialog ${dialog.kind === 'delete' ? 'is-danger' : ''}`} role="dialog" aria-modal="true" onMouseDown={event => event.stopPropagation()}>
            <div className="note-dialog-head">
              <div>
                <span>{dialog.kind === 'delete' ? '危险操作' : dialog.kind === 'rename' ? '整理笔记' : '创建内容'}</span>
                <h3>
                  {dialog.kind === 'delete'
                    ? `删除${dialog.node.type === 'folder' ? '文件夹' : '笔记'}`
                    : dialog.kind === 'rename'
                      ? '重命名'
                      : dialog.itemType === 'folder' ? '新建文件夹' : '新建笔记'}
                </h3>
              </div>
              <button className="note-dialog-close" title="关闭" disabled={busy} onClick={() => setDialog(undefined)}>×</button>
            </div>

            {dialog.kind === 'delete' ? (
              <div className="note-delete-confirm">
                <p>确定删除 <strong>{dialog.node.name}</strong>？</p>
                <code>{dialog.node.path}</code>
                {dialog.node.type === 'folder' ? <div className="note-dialog-warning">文件夹中的所有文件和子文件夹都会一起删除，此操作无法撤销。</div> : null}

              </div>
            ) : (
              <div className="note-dialog-field">
              <label htmlFor="notebook-item-name">{dialog.kind === 'rename' ? '新名称' : dialog.itemType === 'folder' ? '文件夹名称' : '笔记名称'}</label>
                <input
                id="notebook-item-name"
                  autoFocus
                  value={dialog.value}
                  placeholder={dialog.kind === 'create' && dialog.itemType === 'file' ? '例如：调查记录.v1' : '输入名称'}
                  onChange={event => setDialog({ ...dialog, value: event.target.value })}
                  onKeyDown={event => { if (!event.nativeEvent.isComposing && event.key === 'Enter') void submit() }}
                />
                {dialog.kind === 'create' && dialog.itemType === 'file' ? <p>保存为 UTF-8 纯文本文件（.txt）。</p> : null}
              </div>
            )}

            {message && <p role="alert">{message}</p>}
            <div className="note-dialog-actions">
              <button disabled={busy} onClick={() => setDialog(undefined)}>取消</button>
              <button
                className={dialog.kind === 'delete' ? 'danger' : 'primary'}
                disabled={busy || (dialog.kind !== 'delete' && !dialog.value.trim())}
                onClick={() => void submit()}
              >{busy ? '处理中...' : dialog.kind === 'delete' ? '确认删除' : dialog.kind === 'rename' ? '保存名称' : '创建'}</button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
