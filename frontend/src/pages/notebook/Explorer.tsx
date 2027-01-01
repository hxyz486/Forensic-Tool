import { memo, useEffect, useState } from 'react'
import { ChevronDown, ChevronRight, FileText, MoreHorizontal } from 'lucide-react'
import { api, type NodeInfo, title } from './vault'

interface Props {
  tree: NodeInfo
  expanded: Set<string>
  path: string
  folder: string
  toggle: (path: string) => void
  open: (path: string) => void
  menu: (event: React.MouseEvent, node: NodeInfo) => void
  move: (path: string, folder: string) => void
}

export const Tree = memo(function Tree({ tree, expanded, path, folder, toggle, open, menu, move }: Props) {
  function render(node: NodeInfo, depth: number): React.ReactNode {
    const dir = node.type === 'folder'
    const show = expanded.has(node.path)
    const Icon = dir ? (show ? ChevronDown : ChevronRight) : FileText
    return <div key={node.path}>
      <div className="nb-item" draggable onDragStart={e => e.dataTransfer.setData('application/x-hxy-note', node.path)}
        onContextMenu={e => menu(e, node)}
        onDragOver={e => { if (dir) e.preventDefault() }}
        onDrop={e => {
          e.stopPropagation()
          e.preventDefault()
          if (dir) move(e.dataTransfer.getData('application/x-hxy-note'), node.path)
        }}>
        <button style={{ paddingLeft: 6 + depth * 13 }} title={node.path}
          aria-current={node.path === path || (dir && node.path === folder)}
          aria-expanded={dir ? show : undefined} onClick={() => dir ? toggle(node.path) : open(node.path)}>
          <Icon size={15} /><span>{dir ? node.name : title(node.name)}</span>
          {!dir && !/\.txt$/i.test(node.name) && <small>.{node.name.split('.').pop()}</small>}
        </button>
        <button aria-label={'更多操作 ' + node.name} onClick={e => menu(e, node)}><MoreHorizontal size={15} /></button>
      </div>
      {dir && show && node.children?.map(child => render(child, depth + 1))}
    </div>
  }
  return <div className="nb-list" onClick={e => { if (e.target === e.currentTarget) toggle('') }}
    onContextMenu={e => menu(e, tree)} onDragOver={e => e.preventDefault()}
    onDrop={e => { e.preventDefault(); move(e.dataTransfer.getData('application/x-hxy-note'), '') }}>
    {tree.children?.map(child => render(child, 0))}
  </div>
})

interface Hit { path: string; preview: string }

export function SearchPanel({ open }: Pick<Props, 'open'>) {
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<Hit[]>([])
  const [message, setMessage] = useState('')
  useEffect(() => {
    setHits([])
    setMessage('')
    if (!query.trim()) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setMessage('正在搜索…')
      api<{ results: Hit[] }>('search?q=' + encodeURIComponent(query.trim()), undefined, controller.signal)
        .then(data => { setHits(data.results); setMessage(data.results.length === 100 ? '显示前 100 条' : data.results.length + ' 条结果') })
        .catch(error => { if (!controller.signal.aborted) setMessage(error.message) })
    }, 300)
    return () => { clearTimeout(timer); controller.abort() }
  }, [query])
  return <>
    <input autoFocus placeholder="搜索标题和内容" value={query} onChange={e => setQuery(e.target.value)} />
    <small>{message}</small>
    <div className="nb-list">{hits.map(hit => <button key={hit.path} className="nb-hit" onClick={() => open(hit.path)}>
      <strong>{hit.path}</strong><small>{hit.preview}</small>
    </button>)}</div>
  </>
}

export function Picker({ label, items, choose, close }: {
  label: string; items: string[]; choose: (item: string) => void; close: () => void
}) {
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const options = items.filter(path => path.toLowerCase().includes(query.toLowerCase())).slice(0, 60)
  useEffect(() => { document.querySelector('.nb-picker [aria-current=true]')?.scrollIntoView({ block: 'nearest' }) }, [index])
  return <div className="nb-overlay" onMouseDown={close}>
    <div role="dialog" aria-label={label} className="nb-picker" onMouseDown={e => e.stopPropagation()}>
      <input autoFocus placeholder={label} value={query} onChange={e => { setQuery(e.target.value); setIndex(0) }}
        onKeyDown={e => {
          if (e.nativeEvent.isComposing) return
          if (e.key === 'Enter' && options[index]) choose(options[index])
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            setIndex((index + (e.key === 'ArrowUp' ? -1 : 1) + options.length) % (options.length || 1))
          }
        }} />
      <div className="nb-list">{options.map((item, i) =>
        <button key={item} aria-current={i === index} onClick={() => choose(item)}>{item}</button>)}
        {!options.length && <small>没有匹配项</small>}
      </div>
    </div>
  </div>
}
