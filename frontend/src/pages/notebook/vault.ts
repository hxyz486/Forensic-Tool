import { API_BASE } from '../../localApi'
import type { EditorState } from '@codemirror/state'

export interface NodeInfo {
  name: string
  path: string
  type: 'folder' | 'file'
  children?: NodeInfo[]
}
export interface Metadata { links: string[]; tags: string[] }
export type Index = Record<string, Metadata>
export type Mode = 'edit' | 'split' | 'read'
export interface Note {
  path: string
  content: string
  revision: string
  saved: string
  mode: Mode
  editor?: EditorState
  scroll?: number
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
    ...(data === undefined ? {} : data instanceof Blob ? { method: 'POST', body: data } :
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  })
  const result = await response.json()
  if (!response.ok) throw Object.assign(new Error(result.detail || '笔记操作失败'), { status: response.status })
  return result
}

export async function readNote(path: string): Promise<Note> {
  const data = await api<Pick<Note, 'path' | 'content' | 'revision'>>('read?path=' + encodeURIComponent(path))
  const content = data.content.replace(/\r\n?/g, '\n')
  return { ...data, content, saved: content, mode: 'edit' }
}

// Each tab owns a save queue. A slow response only acknowledges the snapshot it wrote.
export async function flush(note: Note, notify: (note: Note, meta?: Metadata) => void, force = false): Promise<boolean> {
  clearTimeout(note.timer)
  if (note.saving) {
    if (!await note.saving) return false
    return flush(note, notify)
  }
  if (!dirty(note)) return true
  if (note.conflict && !force) return false
  const { path, content, revision } = note
  note.saving = api<{ revision: string; metadata: Metadata }>('save', {
    path, content, expected_modified_ns: revision, force,
  }).then(result => {
    note.saved = content
    note.revision = result.revision
    note.error = undefined
    note.conflict = false
    notify(note, result.metadata)
    return true
  }).catch(error => {
    note.error = error.message
    note.conflict = error.status === 409
    return false
  }).finally(() => {
    note.saving = undefined
    notify(note)
  })
  notify(note)
  return note.saving
}

export function buildIndex(entries: NodeInfo[], metadata: Index) {
  const paths = new Map<string, string>()
  const names = new Map<string, string>()
  const incoming = new Map<string, string[]>()
  const outgoing = new Map<string, string[]>()
  const tags = new Map<string, string[]>()
  for (const { path, name } of entries) {
    for (const key of [path, stem(path)]) paths.set(key.toLowerCase(), path)
    for (const key of [name, stem(name)]) {
      const lower = key.toLowerCase()
      names.set(lower, names.has(lower) ? '' : path)
    }
  }
  function resolve(source: string, target: string) {
    const key = target.split('#')[0].trim().replace(/\\/g, '/').toLowerCase()
    if (!key) return source
    const local = parent(source).toLowerCase().split('/').filter(Boolean)
    for (const part of key.split('/')) {
      if (part === '..') local.pop()
      else if (part && part !== '.') local.push(part)
    }
    return paths.get(local.join('/')) || paths.get(key.replace(/^\//, '')) || names.get(key)
  }
  function add(map: Map<string, string[]>, key: string, value: string) {
    const array = map.get(key)
    if (array) array.push(value)
    else map.set(key, [value])
  }
  for (const [path, info] of Object.entries(metadata)) {
    for (const tag of info.tags) add(tags, tag, path)
    const linked = new Set<string>()
    for (const target of info.links) {
      const other = resolve(path, target)
      if (other && other !== path) linked.add(other)
    }
    for (const other of linked) add(incoming, other, path)
    outgoing.set(path, [...linked])
  }
  const linkName = (path: string) => {
    const name = title(path)
    if (names.get(name.toLowerCase()) === path) return name
    return paths.get(stem(path).toLowerCase()) === path ? stem(path) : path
  }
  return { resolve, incoming, outgoing, tags, linkName }
}

export function outline(content: string) {
  const headings: { text: string; level: number; offset: number }[] = []
  let fence = ''
  for (const match of content.matchAll(/^ {0,3}(`{3,}|~{3,}|#{1,6}[ \t]+)(.*)$/gm)) {
    if (!match[1].startsWith('#')) {
      if (!fence) fence = match[1]
      else if (match[1].startsWith(fence)) fence = ''
    } else if (!fence) headings.push({ text: match[2].trim(), level: match[1].trim().length, offset: match.index! })
  }
  return headings
}
