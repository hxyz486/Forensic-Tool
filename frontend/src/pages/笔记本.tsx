import { API_BASE, waitForNativeApi } from '../localApi'
import { ChevronDown, ChevronRight, FileText, Pencil, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type MouseEvent as ReactMouseEvent } from 'react'


interface Props { active: boolean; onBack: () => void }
interface NotebookNode {
  name: string
  path: string
  type: 'folder' | 'file'
  children?: NotebookNode[]
  modified_ns?: number
  size?: number
}
interface SearchResult { path: string; name: string; preview: string }
interface NotebookDocument {
  path: string
  content: string
  savedContent: string
  revision: string
  encoding: string
}
interface NotebookContextMenu { x: number; y: number; node: NotebookNode | null }
type NotebookDialog =
  | { kind: 'create'; itemType: 'file' | 'folder'; parent: string; value: string }
  | { kind: 'rename'; node: NotebookNode; value: string }
  | { kind: 'delete'; node: NotebookNode }

const EMPTY_DOCUMENT: NotebookDocument = { path: '', content: '', savedContent: '', revision: '', encoding: '' }
const ICON_BACK = '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>'
const ICON_NEW_NOTE = '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M12 18v-6"/><path d="M9 15h6"/></svg>'
const ICON_NEW_FOLDER = '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 10v6"/><path d="M9 13h6"/><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>'
const ICON_SEARCH = '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>'
const ICON_REFRESH = '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8.1 8.1 0 1 0 .5 4"/><path d="M20 4v7h-7"/></svg>'


function parseJsonError(data: unknown) {
  if (data && typeof data === 'object' && 'detail' in data) return String((data as any).detail)
  if (data && typeof data === 'object' && 'message' in data) return String((data as any).message)
  return typeof data === 'string' ? data : JSON.stringify(data)
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(parseJsonError(data)) as Error & { status?: number }
    error.status = response.status
    throw error
  }
  return data as T
}

function flattenFiles(node: NotebookNode): NotebookNode[] {
  if (node.type === 'file') return [node]
  return (node.children || []).flatMap(flattenFiles)
}

function parentPath(path: string) {
  const index = path.lastIndexOf('/')
  return index < 0 ? '' : path.slice(0, index)
}

function expandParents(path: string, previous: Set<string>) {
  const next = new Set(previous)
  let current = parentPath(path)
  while (current) {
    next.add(current)
    current = parentPath(current)
  }
  return next
}

export default function NotebookWorkbench({ active, onBack }: Props) {
  const [tree, setTree] = useState<NotebookNode | null>(null)
  const [document, setDocument] = useState<NotebookDocument>(EMPTY_DOCUMENT)
  const [vaultName, setVaultName] = useState('your_notebook')
  const [vaultPath, setVaultPath] = useState('')
  const [selectedFolder, setSelectedFolder] = useState('')
  const [openFolders, setOpenFolders] = useState<Set<string>>(new Set())
  const [newName, setNewName] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchText, setSearchText] = useState('')
  const [searchResults, setSearchResults] = useState<SearchResult[]>([])
  const [status, setStatus] = useState('正在加载做题笔记…')
  const [busy, setBusy] = useState(true)
  const [leftWidth, setLeftWidth] = useState(300)
  const [contextMenu, setContextMenu] = useState<NotebookContextMenu | null>(null)
  const [dialog, setDialog] = useState<NotebookDialog | null>(null)

  const dirty = document.path !== '' && document.content !== document.savedContent

  const refreshTree = useCallback(async () => {
    const data = await requestJson<NotebookNode>('/api/notebook/tree')
    setTree(data)
    return data
  }, [])

  const canLeaveCurrent = useCallback(() => {
    return !dirty || window.confirm(`“${document.path}”有未保存修改，确定放弃并继续吗？`)
  }, [dirty, document.path])

  const loadNote = useCallback(async (path: string, skipGuard = false) => {
    if (!path || (path === document.path && !skipGuard)) return true
    if (!skipGuard && (busy || !canLeaveCurrent())) return false
    setBusy(true)
    try {
      const data = await requestJson<any>(`/api/notebook/read?path=${encodeURIComponent(path)}`)
      const content = String(data.content ?? '').replace(/\r\n?/g, '\n')
      setDocument({
        path: data.path,
        content,
        savedContent: content,
        revision: data.revision,
        encoding: data.encoding || 'utf-8',
      })
      setOpenFolders(previous => expandParents(data.path, previous))
      setStatus(`已打开：${data.path}`)
      return true
    } catch (error: any) {
      setStatus(`打开失败：${error.message}`)
      return false
    } finally {
      setBusy(false)
    }
  }, [busy, canLeaveCurrent, document.path])

  const saveCurrent = useCallback(async (force = false) => {
    if (busy || !dirty) return false
    const { path, content, revision } = document
    setBusy(true)
    try {
      const data = await requestJson<any>('/api/notebook/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          path,
          content,
          expected_modified_ns: revision,
          force,
        }),
      })
      setDocument(previous => ({ ...previous, savedContent: content, revision: data.revision, encoding: 'utf-8' }))
      setStatus(`已保存：${data.path}`)
      return true
    } catch (error: any) {
      if (error.status === 409 && !force && window.confirm(`${error.message}\n\n确定用当前内容覆盖磁盘文件吗？`)) {
        return await saveCurrent(true)
      }
      setStatus(`保存失败：${error.message}`)
      return false
    } finally {
      setBusy(false)
    }
  }, [busy, dirty, document])

  useEffect(() => {
    const boot = async () => {
      try {
        const info = await requestJson<any>('/api/notebook/status')
        setVaultName(info.name || 'your_notebook')
        setVaultPath(info.vault || '')
        const root = await refreshTree()
        const first = flattenFiles(root)[0]
        if (first) await loadNote(first.path, true)
        else setStatus('当前文件夹暂无笔记')
      } catch (error: any) {
        setStatus(`做题笔记加载失败：${error.message}`)
      } finally {
        setBusy(false)
      }
    }
    void boot()
  }, [])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (active && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        void saveCurrent()
      }
    }
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirty) return
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('beforeunload', onBeforeUnload)
    }
  }, [active, dirty, saveCurrent])

  useEffect(() => {
    if (!contextMenu) return
    const close = () => setContextMenu(null)
    window.addEventListener('click', close)
    window.addEventListener('resize', close)
    window.addEventListener('scroll', close, true)
    return () => {
      window.removeEventListener('click', close)
      window.removeEventListener('resize', close)
      window.removeEventListener('scroll', close, true)
    }
  }, [contextMenu])

  useEffect(() => {
    if (!dialog) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) setDialog(null)
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [busy, dialog])

  const openNotebookFolder = async () => {
    if (busy || !canLeaveCurrent()) return
    const api = await waitForNativeApi()
    const nativePath = api?.choose_folder ? await api.choose_folder() : ''
    const picked = nativePath || (!api?.choose_folder ? window.prompt('请输入笔记文件夹完整路径', vaultPath) : '')
    if (!picked) { setStatus('已取消打开文件夹'); return }
    setBusy(true)
    try {
      const data = await requestJson<any>('/api/notebook/open-folder', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: String(picked) }),
      })
      setVaultName(data.name || '笔记文件夹')
      setVaultPath(data.vault || String(picked))
      setTree(data.tree)
      setDocument(EMPTY_DOCUMENT)
      setSelectedFolder('')
      setOpenFolders(new Set())
      const first = flattenFiles(data.tree)[0]
      if (first) await loadNote(first.path, true)
      else setStatus(`已打开：${data.vault}，暂无笔记`)
    } catch (error: any) {
      setStatus(`打开文件夹失败：${error.message}`)
    } finally {
      setBusy(false)
    }
  }

  const refreshNotebook = async () => {
    if (busy || !canLeaveCurrent()) return
    setBusy(true)
    try {
      const root = await refreshTree()
      if (document.path) {
        const exists = flattenFiles(root).some(item => item.path === document.path)
        if (exists) await loadNote(document.path, true)
        else {
          setDocument(EMPTY_DOCUMENT)
          setStatus('当前笔记已被移动或删除')
        }
      } else {
        setStatus('文件树已刷新')
      }
    } catch (error: any) {
      setStatus(`刷新失败：${error.message}`)
    } finally {
      setBusy(false)
    }
  }

  const createAt = async (type: 'file' | 'folder', parent: string, requestedName: string) => {
    if (busy || (type === 'file' && !canLeaveCurrent())) return
    const name = requestedName.trim() || (type === 'folder' ? '新文件夹' : '新笔记')
    setBusy(true)
    try {
      const data = await requestJson<any>('/api/notebook/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parent, name, type }),
      })
      setNewName('')
      await refreshTree()
      setOpenFolders(previous => new Set(previous).add(parent))
      if (type === 'folder') {
        setSelectedFolder(data.path)
        setStatus(`已创建文件夹：${data.path}`)
      } else {
        await loadNote(data.path, true)
        setStatus(`已创建笔记：${data.path}`)
      }
      return true
    } catch (error: any) {
      setStatus(`创建失败：${error.message}`)
      return false
    } finally {
      setBusy(false)
    }
  }

  const createItem = async (type: 'file' | 'folder') => {
    return await createAt(type, selectedFolder, newName)
  }

  const renamePath = async (node: NotebookNode, name: string) => {
    if (!name.trim() || name.trim() === node.name) return true
    setBusy(true)
    try {
      const data = await requestJson<any>('/api/notebook/rename', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: node.path, name }),
      })
      if (document.path === node.path || document.path.startsWith(`${node.path}/`)) {
        const suffix = document.path.slice(node.path.length)
        setDocument(previous => ({ ...previous, path: `${data.path}${suffix}` }))
      }
      if (selectedFolder === node.path || selectedFolder.startsWith(`${node.path}/`)) {
        setSelectedFolder(`${data.path}${selectedFolder.slice(node.path.length)}`)
      }
      await refreshTree()
      setStatus(`已重命名：${data.path}`)
      return true
    } catch (error: any) {
      setStatus(`重命名失败：${error.message}`)
      return false
    } finally {
      setBusy(false)
    }
  }

  const deletePath = async (node: NotebookNode) => {
    const containsCurrent = document.path === node.path || document.path.startsWith(`${node.path}/`)
    setBusy(true)
    try {
      await requestJson('/api/notebook/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: node.path }),
      })
      const root = await refreshTree()
      if (containsCurrent) {
        setDocument(EMPTY_DOCUMENT)
        const first = flattenFiles(root)[0]
        if (first) await loadNote(first.path, true)
      }
      if (selectedFolder === node.path || selectedFolder.startsWith(`${node.path}/`)) setSelectedFolder('')
      setStatus(`已删除：${node.name}`)
      return true
    } catch (error: any) {
      setStatus(`删除失败：${error.message}`)
      return false
    } finally {
      setBusy(false)
    }
  }

  const openContextMenu = (event: ReactMouseEvent, node: NotebookNode | null) => {
    event.preventDefault()
    event.stopPropagation()
    if (node?.type === 'folder') setSelectedFolder(node.path)
    setContextMenu({
      x: Math.max(8, Math.min(event.clientX, window.innerWidth - 220)),
      y: Math.max(8, Math.min(event.clientY, window.innerHeight - 260)),
      node,
    })
  }

  const submitDialog = async () => {
    if (!dialog || busy) return
    let completed = false
    if (dialog.kind === 'create') completed = Boolean(await createAt(dialog.itemType, dialog.parent, dialog.value))
    if (dialog.kind === 'rename') completed = Boolean(await renamePath(dialog.node, dialog.value))
    if (dialog.kind === 'delete') completed = Boolean(await deletePath(dialog.node))
    if (completed) setDialog(null)
  }

  const moveToFolder = async (source: string, targetFolder: string) => {
    if (busy || !source || source === targetFolder || parentPath(source) === targetFolder) return
    setBusy(true)
    try {
      const data = await requestJson<any>('/api/notebook/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source, target_folder: targetFolder }),
      })
      if (document.path === source) setDocument(previous => ({ ...previous, path: data.path }))
      setOpenFolders(previous => new Set(previous).add(targetFolder))
      await refreshTree()
      setStatus(`已移动：${data.path}`)
    } catch (error: any) {
      setStatus(`移动失败：${error.message}`)
    } finally {
      setBusy(false)
    }
  }

  const searchNotes = async () => {
    if (!searchText.trim()) { setSearchResults([]); return }
    try {
      const data = await requestJson<any>(`/api/notebook/search?q=${encodeURIComponent(searchText.trim())}`)
      setSearchResults(data.results || [])
      setStatus(`找到 ${(data.results || []).length} 条结果`)
    } catch (error: any) {
      setStatus(`搜索失败：${error.message}`)
    }
  }

  const toggleFolder = (path: string) => {
    setSelectedFolder(path)
    setOpenFolders(previous => {
      const next = new Set(previous)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  }

  const startResize = (event: ReactMouseEvent<HTMLDivElement>) => {
    event.preventDefault()
    const startX = event.clientX
    const startLeft = leftWidth
    const onMove = (moveEvent: MouseEvent) => {
      const delta = moveEvent.clientX - startX
      setLeftWidth(Math.max(220, Math.min(480, startLeft + delta)))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const renderNode = (node: NotebookNode, level = 0): React.ReactNode => {
    if (!node.path) return <div key="root">{(node.children || []).map(child => renderNode(child, 0))}</div>
    const expanded = openFolders.has(node.path)
    const active = document.path === node.path
    const folder = node.type === 'folder'
    const selected = folder && selectedFolder === node.path
    const NodeIcon = folder ? (expanded ? ChevronDown : ChevronRight) : FileText
    return (
      <div key={node.path}>
        <div
          className={`note-tree-item ${active ? 'active' : ''} ${folder ? 'folder' : ''} ${selected ? 'selected' : ''}`}
          draggable
          onContextMenu={event => openContextMenu(event, node)}
          onDragStart={event => {
            event.dataTransfer.setData('text/plain', node.path)
            event.dataTransfer.effectAllowed = 'move'
          }}
          onDragOver={event => {
            if (node.type === 'folder') { event.preventDefault(); event.dataTransfer.dropEffect = 'move' }
          }}
          onDrop={event => {
            if (node.type !== 'folder') return
            event.preventDefault()
            event.stopPropagation()
            void moveToFolder(event.dataTransfer.getData('text/plain'), node.path)
          }}
        >
          <button
            className="note-tree-main"
            style={{ paddingLeft: `${12 + level * 16}px` }}
            title={node.path}
            aria-current={active ? 'true' : undefined}
            aria-expanded={folder ? expanded : undefined}
            onClick={() => node.type === 'file' ? void loadNote(node.path) : toggleFolder(node.path)}
          >
            <NodeIcon size={15} aria-hidden="true" />
            <span>{node.name}</span>
          </button>
          <button className="note-tree-rename" aria-label={`重命名 ${node.name}`} title="重命名" onClick={event => { event.stopPropagation(); setDialog({ kind: 'rename', node, value: node.name }) }}><Pencil size={14} /></button>
          <button className="note-tree-delete" aria-label={`删除 ${node.name}`} title="删除" onClick={event => { event.stopPropagation(); setDialog({ kind: 'delete', node }) }}><Trash2 size={14} /></button>
        </div>
        {node.type === 'folder' && expanded ? (node.children || []).map(child => renderNode(child, level + 1)) : null}
      </div>
    )
  }

  const leaveNotebook = () => {
    if (canLeaveCurrent()) onBack()
  }

  return (
    <div className="notebook-page" style={{ gridTemplateColumns: `${leftWidth}px 6px minmax(0, 1fr)` }}>
      <aside className="note-sidebar">
        <div className="note-sidebar-head">
          <button className="note-icon-btn" title="返回" onClick={leaveNotebook} dangerouslySetInnerHTML={{ __html: ICON_BACK }} />
          <strong title={vaultPath}>{vaultName}</strong>
          <button className="note-icon-btn" title="打开笔记文件夹" onClick={() => void openNotebookFolder()} dangerouslySetInnerHTML={{ __html: ICON_NEW_FOLDER }} />
          <button className="note-icon-btn" title="刷新文件树" onClick={() => void refreshNotebook()} dangerouslySetInnerHTML={{ __html: ICON_REFRESH }} />
          <button className="note-icon-btn" title="内容搜索" onClick={() => setSearchOpen(value => !value)} dangerouslySetInnerHTML={{ __html: ICON_SEARCH }} />
        </div>
        <div className="note-create-row">
          <input
            value={newName}
            onChange={event => setNewName(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter') void createItem('file') }}
            placeholder={selectedFolder ? `在 ${selectedFolder} 新建` : '新笔记名称'}
          />
          <button className="note-icon-btn" title="新建笔记" disabled={busy} onClick={() => void createItem('file')} dangerouslySetInnerHTML={{ __html: ICON_NEW_NOTE }} />
          <button className="note-icon-btn" title="新建文件夹" disabled={busy} onClick={() => void createItem('folder')} dangerouslySetInnerHTML={{ __html: ICON_NEW_FOLDER }} />
        </div>
        {searchOpen ? (
          <div className="note-search-panel">
            <div className="note-search-row">
              <input value={searchText} onChange={event => setSearchText(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') void searchNotes() }} placeholder="搜索标题和内容" />
              <button onClick={() => void searchNotes()}>搜索</button>
            </div>
            <div className="note-search-results">
              {searchResults.map(item => (
                <button key={item.path} onClick={() => void loadNote(item.path)}>
                  <strong>{item.name}</strong>
                  <span>{item.preview}</span>
                </button>
              ))}
              {searchText && !searchResults.length ? <span className="note-search-empty">暂无结果</span> : null}
            </div>
          </div>
        ) : null}
        <div
          className={`note-tree ${selectedFolder === '' ? 'root-selected' : ''}`}
          onContextMenu={event => openContextMenu(event, null)}
          onClick={event => { if (event.currentTarget === event.target) setSelectedFolder('') }}
          onDragOver={event => event.preventDefault()}
          onDrop={event => { event.preventDefault(); void moveToFolder(event.dataTransfer.getData('text/plain'), '') }}
        >
          {tree ? renderNode(tree) : <span>加载中...</span>}
        </div>
      </aside>
      <div className="note-resizer" title="调整文件树宽度" onMouseDown={startResize} />

      <section className="note-main">
        <div className="note-tabbar">
          <div className={`note-tab ${dirty ? 'is-dirty' : ''}`} title={document.path}>{document.path || '未选择笔记'}{dirty ? ' *' : ''}</div>
          <div className="note-actions">
            <button disabled={!document.path || busy || !dirty} onClick={() => void saveCurrent()}>{busy ? '处理中' : '保存'}</button>
            <button disabled={!document.path || busy} onClick={() => void refreshNotebook()}>重新加载</button>
          </div>
        </div>
        <div className="note-editor-shell">
          {document.path ? (
            <textarea
              className="note-editor"
              aria-label="笔记内容"
              placeholder="输入笔记内容…"
              spellCheck={false}
              readOnly={busy}
              value={document.content}
              onChange={event => {
                const content = event.currentTarget.value
                setDocument(previous => ({ ...previous, content }))
              }}
            />
          ) : (
            <div className="note-empty-editor">选择左侧笔记，或新建一条笔记</div>
          )}
        </div>
        <div className={`note-status ${dirty ? 'is-dirty' : ''}`}>
          <span>{status}</span>
          <span>{document.path ? `${dirty ? '未保存' : '已保存'} · ${document.encoding || 'UTF-8'}` : vaultPath}</span>
        </div>
      </section>
      {contextMenu ? (
        <div
          className="note-context-menu"
          style={{ left: contextMenu.x, top: contextMenu.y }}
          onClick={event => event.stopPropagation()}
        >
          {contextMenu.node?.type === 'file' ? (
            <button onClick={() => { void loadNote(contextMenu.node!.path); setContextMenu(null) }}>打开</button>
          ) : null}
          {!contextMenu.node || contextMenu.node.type === 'folder' ? (
            <>
              <button onClick={() => { setDialog({ kind: 'create', itemType: 'file', parent: contextMenu.node?.path || '', value: '' }); setContextMenu(null) }}>新建笔记</button>
              <button onClick={() => { setDialog({ kind: 'create', itemType: 'folder', parent: contextMenu.node?.path || '', value: '' }); setContextMenu(null) }}>新建文件夹</button>
            </>
          ) : null}
          {contextMenu.node ? (
            <>
              <div className="note-context-divider" />
              <button onClick={() => { setDialog({ kind: 'rename', node: contextMenu.node!, value: contextMenu.node!.name }); setContextMenu(null) }}>重命名</button>
              <button className="danger" onClick={() => { setDialog({ kind: 'delete', node: contextMenu.node! }); setContextMenu(null) }}>删除</button>
            </>
          ) : (
            <>
              <div className="note-context-divider" />
              <button onClick={() => { void refreshNotebook(); setContextMenu(null) }}>刷新文件树</button>
            </>
          )}
        </div>
      ) : null}

      {dialog ? (
        <div className="note-dialog-overlay" role="presentation" onMouseDown={() => { if (!busy) setDialog(null) }}>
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
              <button className="note-dialog-close" title="关闭" disabled={busy} onClick={() => setDialog(null)}>×</button>
            </div>

            {dialog.kind === 'delete' ? (
              <div className="note-delete-confirm">
                <p>确定删除 <strong>{dialog.node.name}</strong>？</p>
                <code>{dialog.node.path}</code>
                {dialog.node.type === 'folder' ? <div className="note-dialog-warning">文件夹中的所有笔记和子文件夹都会一起删除，此操作无法撤销。</div> : null}
                {(document.path === dialog.node.path || document.path.startsWith(`${dialog.node.path}/`)) && dirty
                  ? <div className="note-dialog-warning">当前打开的笔记还有未保存修改，删除后这些修改会丢失。</div>
                  : null}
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
                  onKeyDown={event => { if (event.key === 'Enter') void submitDialog() }}
                />
                {dialog.kind === 'create' && dialog.itemType === 'file' ? <p>默认扩展名为 .txt。</p> : null}
              </div>
            )}

            <div className="note-dialog-actions">
              <button disabled={busy} onClick={() => setDialog(null)}>取消</button>
              <button
                className={dialog.kind === 'delete' ? 'danger' : 'primary'}
                disabled={busy || (dialog.kind !== 'delete' && !dialog.value.trim())}
                onClick={() => void submitDialog()}
              >{busy ? '处理中...' : dialog.kind === 'delete' ? '确认删除' : dialog.kind === 'rename' ? '保存名称' : '创建'}</button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
