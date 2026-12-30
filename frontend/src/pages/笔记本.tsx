import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, lazy, Suspense } from 'react'
import { BookOpen, CalendarDays, Columns2, FilePlus2, Files, FolderOpen, FolderPlus, Hash,
  List, Network, PanelRight, PenLine, Plus, RefreshCw, Save, Search, SquareTerminal, X, type LucideIcon } from 'lucide-react'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { isTauri } from '@tauri-apps/api/core'
import type { EditorView } from '@codemirror/view'
import { waitForNativeApi } from '../localApi'
import { registerNotebookGuard } from './notebook/closeGuard'
import { api, buildIndex, dirty, files, flush, outline, parent, readNote, title,
  type Index, type Metadata, type Mode, type NodeInfo, type Note } from './notebook/vault'
import { Picker, SearchPanel, Tree } from './notebook/Explorer'
import Editor from './notebook/Editor'
import './notebook/notebook.css'

const Reading = lazy(() => import('./notebook/Reading'))
const Graph = lazy(() => import('./notebook/Graph'))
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
  const [metadata, setMetadata] = useState<Index>({})
  const [expanded, setExpanded] = useState(new Set<string>())
  const [folder, setFolder] = useState('')
  const [side, setSide] = useState<'files' | 'search' | 'tags' | ''>('files')
  const [right, setRight] = useState(window.innerWidth >= 1120)
  const [width, setWidth] = useState(208)
  const [graph, setGraph] = useState(false)
  const [picker, setPicker] = useState<'open' | 'commands'>()
  const [menu, setMenu] = useState<{ x: number; y: number; node: NodeInfo }>()
  const [dialog, setDialog] = useState<Dialog>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const tabs = useRef<Note[]>([])
  const [note, setNote] = useState<Note>()
  const [snapshot, setSnapshot] = useState('')
  const [, render] = useState(0)
  const editor = useRef<EditorView | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const generation = useRef(0)
  const pendingEdits = useRef<Map<string, Metadata>>()
  const navigation = useRef(0)
  const previewTimer = useRef<number>()
  const doc = note?.path || ''
  const mode = note?.mode || 'edit'
  const entries = useMemo(() => vault ? files(vault.tree) : [], [vault])
  const index = useMemo(() => buildIndex(entries, metadata), [entries, metadata])
  const names = useMemo(() => entries.map(n => index.linkName(n.path)), [entries, index])
  const headings = useMemo(() => outline(snapshot), [snapshot])

  useLayoutEffect(() => {
    if (body.current) body.current.inert = busy
  }, [busy])

  const notify = useCallback((tab: Note, meta?: Metadata) => {
    if (meta) {
      pendingEdits.current?.set(tab.path, meta)
      setMetadata(old => ({ ...old, [tab.path]: meta }))
    }
    render(v => v + 1)
  }, [])

  const focus = useCallback((tab?: Note) => {
    clearTimeout(previewTimer.current)
    setNote(tab)
    setSnapshot(tab?.content || '')
    setGraph(false)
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

  const open = useCallback(async (path: string, reload = false, heading = '') => {
    const id = ++navigation.current
    try {
      let item = tabs.current.find(t => t.path === path)
      if (!item || reload) {
        const next = await readNote(path)
        if (id !== navigation.current) return
        if (item) {
          next.mode = item.mode
          tabs.current[tabs.current.indexOf(item)] = next
        } else tabs.current.push(next)
        item = next
      }
      focus(item)
      if (heading) {
        const found = outline(item.content).find(h => h.text === heading)
        if (found) requestAnimationFrame(() => jump(found.offset, heading))
      }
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

  const installTree = useCallback((data: Vault) => {
    setVault(data)
    const id = ++generation.current
    const updates = new Map<string, Metadata>()
    pendingEdits.current = updates
    void api<Index>('index').then(result => {
      if (id !== generation.current) return
      pendingEdits.current = undefined
      setMetadata({ ...result, ...Object.fromEntries(updates) })
    }).catch(error => { if (id === generation.current) setMessage(error.message) })
  }, [])

  useEffect(() => {
    let alive = true
    void Promise.all([api<Vault>('status'), api<NodeInfo>('tree')]).then(([info, tree]) => {
      if (!alive) return
      installTree({ ...info, tree })
      const first = files(tree)[0]
      if (first) void open(first.path)
    }).catch(error => { if (alive) setMessage(error.message) })
    return () => { alive = false; navigation.current++; generation.current++; clearTimeout(previewTimer.current) }
  }, [installTree, open])

  useEffect(() => {
    const guard = async () => {
      if (lock.current) return false
      const ok = await saveAll()
      if (!ok) {
        setDialog(undefined)
        setPicker(undefined)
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
    if (note && !note.content && !graph && !lock.current) editor.current?.focus()
  }, [active, note, graph])

  const change = useCallback((value: string) => {
    if (!note) return
    const wasDirty = dirty(note)
    note.content = value
    if (dirty(note) !== wasDirty) notify(note)
    clearTimeout(previewTimer.current)
    previewTimer.current = window.setTimeout(() => setSnapshot(note.content), 140)
    clearTimeout(note.timer)
    if (!note.conflict) note.timer = window.setTimeout(() => void flush(note, notify), 700)
  }, [note, notify])

  function jump(offset: number, text: string) {
    const view = editor.current
    if (view) {
      view.dispatch({ selection: { anchor: Math.min(offset, view.state.doc.length) }, scrollIntoView: true })
      view.focus()
    }
    const nodes = body.current?.querySelectorAll('.nb-reading :is(h1,h2,h3,h4,h5,h6)')
    Array.from(nodes || []).find(n => n.textContent === text)?.scrollIntoView({ block: 'nearest' })
  }

  function setMode(value: Mode) {
    if (!note) return
    note.mode = value
    setGraph(false)
    setSnapshot(note.content)
    notify(note)
  }

  const create = useCallback((itemType: 'file' | 'folder' = 'file', directory = folder, value = '') => {
    setDialog({ kind: 'create', itemType, parent: directory, value })
  }, [folder])

  const follow = useCallback((target: string) => {
    const path = index.resolve(doc, target)
    const [name, heading] = target.split('#')
    if (path) void open(path, false, heading)
    else if (name) create('file', name.includes('/') ? parent(name) : parent(doc), name.split('/').pop())
  }, [doc, index, open, create])

  const task = useCallback((offset: number) => {
    if (!note || snapshot !== note.content) return
    const insert = snapshot[offset] === ' ' ? 'x' : ' '
    if (editor.current) editor.current.dispatch({ changes: { from: offset, to: offset + 1, insert } })
    else {
      const changes = { from: offset, to: offset + 1, insert }
      if (note.editor) note.editor = note.editor.update({ changes }).state
      change(snapshot.slice(0, offset) + insert + snapshot.slice(offset + 1))
    }
    setSnapshot(note.content)
  }, [note, snapshot, change])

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
      requestAnimationFrame(() => { if (!editor.current?.state.doc.length && !document.querySelector('[role=dialog]')) editor.current?.focus() })
    }
  }, [saveAll])

  const refresh = useCallback(async () => {
    if (vault) installTree({ ...vault, tree: await api<NodeInfo>('tree') })
  }, [vault, installTree])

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
      setMetadata({})
      setSide('files')
      focus()
      installTree(data)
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
      else notify(tab)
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
        if (dialog.itemType === 'file') await open(data.path)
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
    const path = entries.find(n => n.path === name + '.md')
    if (path) void open(path.path)
    else create('file', '', name)
  }

  const commands: Record<string, () => void> = {
    '新建笔记    Ctrl+N': () => create(), '新建文件夹': () => create('folder'),
    '打开笔记    Ctrl+O': () => setPicker('open'), '打开笔记文件夹': chooseVault, '打开今天的日记': daily,
    '全文搜索    Ctrl+Shift+F': () => setSide('search'), '标签浏览': () => setSide('tags'),
    '关系图谱    Ctrl+G': () => setGraph(true), '编辑模式': () => setMode('edit'),
    '分栏预览': () => setMode('split'), '阅读模式': () => setMode('read'),
    '刷新文件树': reload, '切换右侧栏': () => setRight(v => !v),
  }

  useEffect(() => {
    if (!active) return
    function keys(e: KeyboardEvent) {
      if (e.isComposing || busy) return
      if (e.key === 'Escape') {
        if (dialog || menu || picker) { setDialog(undefined); setMenu(undefined); setPicker(undefined); setMessage('') }
        else if (graph) setGraph(false)
        return
      }
      if (!(e.ctrlKey || e.metaKey) || dialog || picker || document.querySelector('.desk-search-dialog[open]')) return
      const shortcuts: Record<string, () => void> = {
        s: () => { if (note) void flush(note, notify) },
        o: () => setPicker('open'), p: () => setPicker('commands'), n: () => create(),
        e: () => setMode(mode === 'read' ? 'edit' : 'read'), g: () => setGraph(v => !v),
        w: () => { if (graph) setGraph(false); else if (note) close(note) },
        'shift+f': () => setSide('search'),
      }
      const action = shortcuts[(e.shiftKey ? 'shift+' : '') + e.key.toLowerCase()]
      if (action) { e.preventDefault(); e.stopPropagation(); action() }
    }
    window.addEventListener('keydown', keys, true)
    return () => window.removeEventListener('keydown', keys, true)
  })

  function links(label: string, paths: string[] = []) {
    return <details open><summary>{label} <small>{paths.length}</small></summary>
      {paths.map(path => <button key={path} title={path} onClick={() => void open(path)}>{index.linkName(path)}</button>)}
      {!paths.length && <small>暂无链接</small>}
    </details>
  }

  return (<div className="nb" ref={body} aria-busy={busy}>
    <div className="nb-rail">
      <Icon icon={Files} label="文件列表" selected={side === 'files'} run={() => setSide(side === 'files' ? '' : 'files')} />
      <Icon icon={Search} label="全文搜索 Ctrl+Shift+F" selected={side === 'search'} run={() => setSide(side === 'search' ? '' : 'search')} />
      <Icon icon={Hash} label="标签浏览" selected={side === 'tags'} run={() => setSide(side === 'tags' ? '' : 'tags')} />
      <Icon icon={Network} label="关系图谱 Ctrl+G" selected={graph} run={() => setGraph(!graph)} />
      <Icon icon={CalendarDays} label="今天的日记" run={daily} />
      <Icon icon={SquareTerminal} label="命令面板 Ctrl+P" run={() => setPicker('commands')} />
      <div className="nb-grow" />
      <Icon icon={FolderOpen} label="打开笔记文件夹" run={chooseVault} />
    </div>
    {side && <aside className="nb-side" style={{ width }}>
      <div className="nb-row">
        <strong>{side === 'files' ? '文件' : side === 'search' ? '搜索' : '标签'}</strong>
        <div className="nb-grow" />
        <Icon icon={FilePlus2} label="新建笔记 Ctrl+N" run={() => create()} />
        <Icon icon={FolderPlus} label="新建文件夹" run={() => create('folder')} />
        <Icon icon={RefreshCw} label="刷新文件树" run={reload} />
      </div>
      {side === 'files' && vault && <Tree tree={vault.tree} expanded={expanded} folder={folder} path={doc}
        menu={context} open={open} move={move} toggle={toggle} />}
      {side === 'search' && <SearchPanel key={vault?.vault} open={open} />}
      {side === 'tags' && <div className="nb-list">
        {[...index.tags].sort((a, b) => b[1].length - a[1].length).map(([tag, paths]) => <details key={tag}>
          <summary>#{tag} <small>{paths.length}</small></summary>
          {paths.map(path => <button key={path} onClick={() => void open(path)}>{index.linkName(path)}</button>)}
        </details>)}
        {!index.tags.size && <small>在笔记中输入 #标签</small>}
      </div>}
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
        <div className="nb-tabs">
          {tabs.current.map(tab => <div key={tab.path} className="nb-tab" aria-current={tab === note && !graph}>
            <button title={tab.path} onClick={() => void open(tab.path)}>{dirty(tab) ? '● ' : ''}{title(tab.path)}</button>
            <button aria-label={'关闭 ' + tab.path} onClick={() => close(tab)}><X size={13} /></button>
          </div>)}
          {graph && <div className="nb-tab" aria-current="true"><button>关系图谱</button>
            <button aria-label="关闭关系图谱" onClick={() => setGraph(false)}><X size={13} /></button></div>}
        </div>
        <Icon icon={Plus} label="快速切换 Ctrl+O" run={() => setPicker('open')} />
        <div className="nb-grow" />
        <Icon icon={PanelRight} label="大纲与链接" selected={right} run={() => setRight(!right)} />
      </div>
      {note?.error && <div className="nb-warning" role="alert">{note.error}
        {note.conflict ? <>
          <button onClick={() => { if (confirm('放弃此标签的修改并读取磁盘版本？')) void run(() => open(doc, true), false) }}>重新加载</button>
          <button onClick={() => { if (confirm('确定覆盖磁盘上的外部修改？')) void flush(note, notify, true) }}>覆盖保存</button>
        </> : <button onClick={() => void flush(note, notify)}>重试</button>}
      </div>}
      <Suspense fallback={<small>正在加载…</small>}>
        {graph ? active && <Graph path={doc} incoming={index.incoming} outgoing={index.outgoing} select={open} /> :
          note ? <>
            <div className="nb-row nb-tools">
              <button className="nb-path" title={doc} onClick={() => setPicker('open')}>{doc}</button>
              <Icon icon={PenLine} label="编辑模式" selected={mode === 'edit'} run={() => setMode('edit')} />
              <Icon icon={Columns2} label="分栏预览" selected={mode === 'split'} run={() => setMode('split')} />
              <Icon icon={BookOpen} label="阅读模式 Ctrl+E" selected={mode === 'read'} run={() => setMode('read')} />
              <Icon icon={Save} label="保存 Ctrl+S" run={() => void flush(note, notify)} />
            </div>
            <div className="nb-panes" data-mode={mode}>
              {mode !== 'read' && <Editor note={note} names={names} onLink={follow} onMessage={setMessage} onChange={change} viewRef={editor} />}
              {mode !== 'edit' && <Reading key={doc} path={doc} text={snapshot} task={task} follow={follow} />}
            </div>
          </> : <div className="nb-empty">
            <BookOpen size={38} /><h2>{vault?.name || '做题笔记'}</h2>
            <button onClick={() => create()}>新建笔记 <kbd>Ctrl N</kbd></button>
            <button onClick={() => setPicker('open')}>打开笔记 <kbd>Ctrl O</kbd></button>
            <button onClick={chooseVault}>打开笔记文件夹</button>
          </div>}
      </Suspense>
      <footer><span role="status" title={message}>{message || (busy ? '处理中…' : note ?
        note.error ? '保存失败' : note.saving ? '保存中…' : dirty(note) ? '未保存' : '已保存' : '')}</span>
        {note && !graph && <><span>{index.incoming.get(doc)?.length || 0} 个反向链接</span><span>{snapshot.length} 字符</span></>}
      </footer>
    </section>
    {right && <aside className="nb-right">
      <div className="nb-row"><List size={16} /><strong>大纲</strong><div className="nb-grow" />
        <Icon icon={X} label="收起右侧栏" run={() => setRight(false)} />
      </div>
      <div className="nb-list">
        {headings.map(h => <button key={h.offset} style={{ paddingLeft: 8 + (h.level - 1) * 11 }}
          onClick={() => { setGraph(false); requestAnimationFrame(() => jump(h.offset, h.text)) }}>{h.text}</button>)}
        {!headings.length && <small>暂无标题</small>}
        {links('反向链接', index.incoming.get(doc))}
        {links('出站链接', index.outgoing.get(doc))}
        {!!metadata[doc]?.tags.length && <details open><summary>标签</summary>
          {metadata[doc].tags.map(tag => <button key={tag} onClick={() => setSide('tags')}>#{tag}</button>)}
        </details>}
      </div>
    </aside>}
    {picker && <Picker label={picker === 'open' ? '快速切换笔记' : '查找命令'}
      items={picker === 'open' ? entries.map(n => n.path) : Object.keys(commands)}
      close={() => setPicker(undefined)} choose={value => {
        setPicker(undefined)
        if (picker === 'open') void open(value)
        else commands[value]()
      }} />}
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
                {dialog.node.type === 'folder' ? <div className="note-dialog-warning">文件夹中的所有笔记和子文件夹都会一起删除，此操作无法撤销。</div> : null}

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
                {dialog.kind === 'create' && dialog.itemType === 'file' ? <p>默认保存为 .md，也可指定 .txt 或 .markdown。</p> : null}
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
