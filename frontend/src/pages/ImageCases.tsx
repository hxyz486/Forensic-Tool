import { useState } from 'react'
import type { Session } from './imageDisk'

export type Mark = { image: string; path: string; note: string }
type Evidence = { image: string; folder: string }
type SavedCase = { name: string; images: Evidence[]; marks: Mark[] }
type Props = {
  mounted: Session[]; selected: string; folder: string
  marks: Mark[]; change: (marks: Mark[]) => void
  open: (image: string, folder: string) => void
}

const storageKey = 'hxy.image.cases.v1'
function loadCases(): SavedCase[] {
  try {
    const cases = JSON.parse(localStorage.getItem(storageKey) || '[]')
    return Array.isArray(cases) ? cases : []
  } catch { return [] }
}

export default function ImageCases({ mounted, selected, folder, marks, change, open }: Props) {
  const [cases, setCases] = useState(loadCases)
  const [name, setName] = useState('')
  const [selectedName, setSelectedName] = useState('')
  const [pending, setPending] = useState('')
  const [feedback, setFeedback] = useState('')
  const current = cases.find(c => c.name === selectedName)
  function persist(next: SavedCase[]) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(next))
      setCases(next)
      return true
    } catch {
      setFeedback('本地存储不可用或空间不足，未保存更改')
      return false
    }
  }

  function save() {
    const title = name.trim()
    if (!title) return
    const previous = cases.find(c => c.name === title)
    if (previous && pending !== 'save') {
      setPending('save')
      setFeedback(`再次点击“确认更新”以替换案件“${title}”的镜像清单和标记。`)
      return
    }
    setPending('')
    const images = mounted.map(s => ({ image: s.image_path, folder: s.session_id === selected ? folder : '' }))
    for (const mark of marks) {
      if (!images.some(s => s.image === mark.image)) images.push({ image: mark.image, folder: '' })
    }
    const next = [{ name: title, images, marks }, ...cases.filter(item => item.name !== title)]
    if (persist(next)) {
      setSelectedName(title)
      setFeedback(`已保存 ${images.length} 个镜像路径和 ${marks.length} 个标记`)
    }
  }

  function remove() {
    if (!current) return
    if (pending !== 'remove') {
      setPending('remove')
      setFeedback('再次点击“确认移除”将移除本地记录，保留原镜像与导出文件。')
      return
    }
    setPending('')
    if (persist(cases.filter(c => c !== current))) {
      setSelectedName('')
      setName('')
      setFeedback('已移除本地记录')
    }
  }

  return <div className="im-cases">
    <p className="im-hint">保存当前打开的镜像路径和文件标记到本机，不复制镜像。切换案件前请先保存标记，关闭不相关的镜像。</p>
    <div className="im-line">
      <select aria-label="本地案件" value={selectedName} onChange={e => {
        const item = cases.find(c => c.name === e.target.value)
        setPending('')
        setSelectedName(e.target.value)
        setName(e.target.value)
        change(item?.marks || [])
        setFeedback('')
      }}>
        <option value="">新建案件</option>
        {cases.map(c => <option key={c.name}>{c.name}</option>)}
      </select>
      <input placeholder="案件名称" maxLength={100} value={name} onChange={e => { setName(e.target.value); setFeedback(''); setPending('') }} />
      <button className="jbtn" disabled={!name.trim() || (!mounted.length && !marks.length)} onClick={save}>{pending === 'save' ? '确认更新' : '保存案件'}</button>
      {current && <button onClick={remove}>{pending === 'remove' ? '确认移除' : '移除记录'}</button>}
    </div>
    {feedback && <p role="status">{feedback}</p>}
    {current?.images.map(s => <div className="im-line" key={s.image}>
      <span className="im-hint">{s.image}</span><button onClick={() => open(s.image, s.folder)}>打开证据</button>
    </div>)}
    {marks.map((mark, i) => <div className="im-line" key={i}>
      <button className="im-mark" title={mark.image} onClick={() => open(mark.image, mark.path.split('/').slice(0, -1).join('/'))}>
        {mark.image.split(/[\\/]/).pop()} / {mark.path}
      </button>
      <input placeholder="标记备注" value={mark.note} maxLength={1000} onChange={e => {
        change(marks.map((item, n) => n === i ? { ...item, note: e.target.value } : item))
        setFeedback('标记已修改，请保存案件')
      }} />
      <button onClick={() => change(marks.filter((_, n) => n !== i))}>移除标记</button>
    </div>)}
  </div>
}
