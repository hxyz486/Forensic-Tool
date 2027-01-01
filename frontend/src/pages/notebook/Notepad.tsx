import { useEffect, useRef, useState, type RefObject } from 'react'
import { ArrowDown, ArrowUp, Check, Search, X, type LucideIcon } from 'lucide-react'
import type { Note } from './vault'

type Command = {
  label: string
  run: () => void
  icon?: LucideIcon
  shortcut?: string
  checked?: boolean
  disabled?: boolean
}

export function Menus({ items }: { items: Record<string, (Command | null)[]> }) {
  const [open, setOpen] = useState('')
  const bar = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: Event) => { if (!bar.current?.contains(e.target as Node)) setOpen('') }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { bar.current?.querySelector<HTMLButtonElement>('[aria-expanded=true]')?.focus(); setOpen('') }
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('focusin', close)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('focusin', close)
      document.removeEventListener('keydown', escape)
    }
  }, [open])
  return <div className="nb-menus" ref={bar}>
    {Object.entries(items).map(([name, commands]) => <div key={name}>
      <button aria-expanded={open === name} onClick={() => setOpen(name === open ? '' : name)}
        onPointerEnter={() => { if (open) setOpen(name) }}>{name}</button>
      {open === name && <div className="nb-popup" aria-label={name}>
        {commands.map((command, i) => {
          if (!command) return <hr key={i} />
          const Symbol = command.checked ? Check : command.icon
          return <button key={command.label} disabled={command.disabled} aria-pressed={command.checked}
            onClick={() => { setOpen(''); command.run() }}>
            {Symbol ? <Symbol size={16} /> : <span />}
            {command.label}<small>{command.shortcut}</small>
          </button>
        })}
      </div>}
    </div>)}
  </div>
}

type Editor = RefObject<HTMLTextAreaElement>

export function FindBar({ editor, close }: { editor: Editor; close: () => void }) {
  const [missing, setMissing] = useState(false)
  const query = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const el = editor.current
    if (el && query.current) {
      query.current.value = el.value.slice(el.selectionStart, el.selectionEnd).split('\n')[0]
      query.current.select()
    }
  }, [editor])
  function find(reverse = false) {
    const el = editor.current
    const term = query.current?.value
    if (!el || !term) { query.current?.focus(); return }
    const text = el.value.toLowerCase()
    const target = term.toLowerCase()
    let index = reverse ? (el.selectionStart ? text.lastIndexOf(target, el.selectionStart - 1) : -1)
      : text.indexOf(target, el.selectionEnd)
    if (index < 0) index = reverse ? text.lastIndexOf(target) : text.indexOf(target)
    setMissing(index < 0)
    if (index >= 0) {
      el.setSelectionRange(index, index + term.length)
      el.focus()
    }
  }
  return <div className="nb-find">
    <Search size={15} />
    <input autoFocus ref={query} placeholder="在当前笔记中查找" aria-label="在当前笔记中查找"
      onChange={() => setMissing(false)}
      onKeyDown={e => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); find(e.shiftKey) } }} />
    {missing && <small role="status">未找到</small>}
    <button aria-label="上一个" onClick={() => find(true)}><ArrowUp size={16} /></button>
    <button aria-label="下一个" onClick={() => find()}><ArrowDown size={16} /></button>
    <button aria-label="关闭查找" onClick={close}><X size={16} /></button>
  </div>
}

// Update the status bar without rendering every tab on each keystroke.
export function Position({ editor, note }: { editor: Editor; note: Note }) {
  const [summary, setSummary] = useState('')
  const [count, setCount] = useState('')
  useEffect(() => {
    const el = editor.current
    if (!el) return
    let frame = 0
    function measure() {
      if (!el) return
      frame = 0
      const { selectionStart: start, selectionEnd: end, value } = el
      const pos = el.selectionDirection === 'backward' ? start : end
      const before = value.slice(0, pos)
      let line = 1
      for (let i = before.indexOf('\n'); i !== -1; i = before.indexOf('\n', i + 1)) line++
      const chars = (text: string) => text.length - (text.match(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g)?.length ?? 0)
      const column = chars(before.slice(before.lastIndexOf('\n') + 1)) + 1
      setSummary(`第 ${line} 行，第 ${column} 列`)
      setCount((start === end ? '' : '已选择 ' + chars(value.slice(start, end)) + ' / ') + chars(value) + ' 个字符')
    }
    function update() {
      if (!frame) frame = requestAnimationFrame(measure)
    }
    measure()
    const events = ['input', 'select', 'selectionchange', 'keyup', 'pointerup']
    events.forEach(name => el.addEventListener(name, update))
    return () => {
      cancelAnimationFrame(frame)
      events.forEach(name => el.removeEventListener(name, update))
    }
  }, [editor, note])
  return <><span>{summary}</span><span>{count}</span></>
}
