import { API_BASE } from '../../localApi'
export interface NodeInfo {
  name: string
  path: string
  type: 'folder' | 'file'
  children?: NodeInfo[]
}
export interface Note {
  path: string
  content: string
  revision: string
  encoding: string
  eol: string
  saved: string
  id: number
  saving?: Promise<boolean>
  timer?: number
  error?: string
  conflict?: boolean
}

export function files(node: NodeInfo): NodeInfo[] {
  return node.type === 'file' ? [node] : (node.children || []).flatMap(files)
}
export const parent = (path: string) => path.slice(0, Math.max(0, path.lastIndexOf('/')))
export const stem = (path: string) => path.replace(/\.(md|markdown|txt)$/i, '')
export const title = (path: string) => stem(path.slice(path.lastIndexOf('/') + 1))
export const dirty = (note: Note) => note.content !== note.saved || !!note.saving

export async function api<T>(route: string, data?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}/api/notebook/${route}`, {
    signal,
    ...(data === undefined ? {} :
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  })
  const result = await response.json()
  if (!response.ok) throw Object.assign(new Error(result.detail || '笔记操作失败'), { status: response.status })
  return result
}

let nextId = 0
export async function readNote(path: string): Promise<Note> {
  const data = await api<Pick<Note, 'path' | 'content' | 'revision' | 'encoding'>>('read?path=' + encodeURIComponent(path))
  const content = data.content.replace(/\r\n?/g, '\n')
  const eol = !data.content.includes('\n') || data.content.includes('\r\n') ? 'Windows (CRLF)' : 'Unix (LF)'
  return { ...data, encoding: data.encoding.replace('utf-8-sig', 'utf-8').toUpperCase(), eol, content, saved: content, id: ++nextId }
}

// Each tab owns a save queue. A slow response only acknowledges the snapshot it wrote.
export async function flush(note: Note, notify: () => void, force = false): Promise<boolean> {
  clearTimeout(note.timer)
  if (note.saving) {
    if (!await note.saving) return false
    return flush(note, notify)
  }
  if (!dirty(note)) return true
  if (note.conflict && !force) return false
  const { path, content, revision } = note
  note.saving = api<{ revision: string }>('save', {
    path, content, expected_modified_ns: revision, force,
  }).then(result => {
    note.saved = content
    note.encoding = 'UTF-8'
    note.eol = 'Windows (CRLF)'
    note.revision = result.revision
    note.error = undefined
    note.conflict = false
    return true
  }).catch(error => {
    note.error = error.message
    note.conflict = error.status === 409
    return false
  }).finally(() => {
    note.saving = undefined
    notify()
  })
  notify()
  return note.saving
}
