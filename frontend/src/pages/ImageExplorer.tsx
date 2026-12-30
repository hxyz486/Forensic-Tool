import { useEffect, useRef, useState } from 'react'
import type { Mark } from './ImageCases'
import { ArrowUp, Download, File, Folder, Search, X, Image as ImageIcon, Music, Files, FileText, Archive, Database,
  PanelLeft, PanelRight, Copy, Star, House, Bookmark, ScanLine, HardDrive, PlusSquare, ShieldCheck, ChevronRight,
  LayoutGrid, List, ChevronUp, FileImage, ArrowLeft, ArrowRight, RefreshCw, FolderOpen } from 'lucide-react'
import { disk, sizeLabel, type Listing, type Session } from './imageDisk'

type Job = {
  action?: string; state: string; indexed: boolean; count: number; skipped: number
  index_limit: boolean; limited?: boolean; carved: boolean; found?: number; path: string; sha256?: string; error?: string; total?: number
}
type Preview = {
  archive?: { name: string; size: number }[]; entries?: number
  bytes: string; thumbnail?: string; size: number; modified: number; offset: number; more: boolean
}
type Results = Listing & { total: number }
type Props = {
  current: Session; listing?: Listing; offset: number; folder: string; active: boolean
  mounted: Session[]; marks: Mark[]; close: (id: string) => void; back: () => void
  select: (id: string, path: string) => void; refresh: () => void; add: (cases: boolean) => void
  bookmark: (path: string) => void
  go: (path: string, start?: number) => void
  save: (path: string) => void
  run: (label: string, fn: () => Promise<void>) => Promise<void>
}
const categories = ['图片', '文档', '影音', '压缩包', '数据库', '其他']
const time = (n: number) => n ? new Date(n * 1000).toLocaleString('zh-CN') : '—'
const join = (path: string, name: string) => path ? `${path}/${name}` : name
const hex = (value: number, width = 2) => value.toString(16).padStart(width, '0')


const colors = ['#b971cb', '#4386ed', '#0bb39e', '#c18b24', '#826ccc', '#dd656a']
function typeName(path: string) {
  const name = path.split('/').pop() || ''
  return name.includes('.') ? name.split('.').pop()!.toUpperCase() + ' 文件' : '文件'
}
function ItemIcon({ path, dir, size = 16 }: { path: string; dir: boolean; size?: number }) {
  if (dir) return <Folder size={size} fill="#ffcc55" color="#ebb542" strokeWidth={1} />
  const i = [/\.(png|jpe?g|gif|bmp|webp)$/i, /\.(docx?|txt|md|log)$/i, /\.(mp3|wav|mp4|mov)$/i,
    /\.(zip|7z|rar)$/i, /\.(sqlite|db)$/i, /\.pdf$/i].findIndex(re => re.test(path))
  const Icon = [FileImage, FileText, Music, Archive, Database, FileText][i] || File
  return <Icon size={size} color={colors[i] || '#8a9096'} />
}

function Thumbnail({ id, path, dir }: { id: string; path: string; dir: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  const [image, setImage] = useState('')
  useEffect(() => {
    if (dir || !ref.current || !/\.(png|jpe?g|gif|bmp|webp)$/i.test(path)) return
    let ignore = false
    const observer = new IntersectionObserver(records => {
      if (!records.some(item => item.isIntersecting)) return
      observer.disconnect()
      void disk<Preview>('analysis', { session_id: id, action: 'thumbnail', path })
        .then(result => { if (result.thumbnail && !ignore) setImage(result.thumbnail) }).catch(() => {})
    })
    observer.observe(ref.current)
    return () => { ignore = true; observer.disconnect() }
  }, [id, path, dir])
  return <div ref={ref}>{image ? <img alt="" src={`data:image/png;base64,${image}`} /> : <ItemIcon path={path} dir={dir} size={44} />}</div>
}

function ViewData({ data }: { data: Preview }) {
  const [mode, setMode] = useState(data.thumbnail ? '图片' : data.archive ? '压缩包' : '文本')
  const [encoding, setEncoding] = useState('utf-8')
  const bytes = Uint8Array.from(atob(data.bytes), c => c.charCodeAt(0))
  const rows: string[] = []
  if (mode === 'Hex') {
    for (let i = 0; i < bytes.length; i += 16) {
      const row = bytes.slice(i, i + 16)
      const values = Array.from(row, b => hex(b)).join(' ').padEnd(47)
      const ascii = Array.from(row, b => b >= 32 && b < 127 ? String.fromCharCode(b) : '.').join('')
      rows.push(`${hex(data.offset + i, 8)}  ${values}  ${ascii}`)
    }
  }
  return <>
    <div className="im-line im-modes">
      {['文本', 'Hex', ...(data.thumbnail ? ['图片'] : []), ...(data.archive ? ['压缩包'] : [])].map(name =>
        <button key={name} aria-pressed={mode === name} onClick={() => setMode(name)}>{name}</button>)}
      {mode === '文本' && <select aria-label="文本编码" value={encoding} onChange={e => setEncoding(e.target.value)}>
        {['utf-8', 'gb18030', 'utf-16le', 'utf-16be', 'big5'].map(name => <option key={name}>{name}</option>)}
      </select>}
    </div>
    {mode === '压缩包' && data.archive ? <pre>{`共 ${data.entries} 项，最多显示 500 项\n` +
      data.archive.map(item => `${sizeLabel(item.size)}  ${item.name}`).join('\n')}</pre> :
      mode === '图片' && data.thumbnail ? <img alt="镜像文件预览" src={`data:image/png;base64,${data.thumbnail}`} /> :
      <pre className={mode === 'Hex' ? 'im-hex' : ''}>{mode === 'Hex' ? rows.join('\n') : new TextDecoder(encoding).decode(bytes)}</pre>}
  </>
}

export default function ImageExplorer({ current, listing, folder, offset, active, go, save, run, bookmark,
  mounted, marks, close, back, select, refresh, add }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [rail, setRail] = useState(true)
  const [filter, setFilter] = useState('')
  const [grid, setGrid] = useState(false)
  const [pane, setPane] = useState(true)
  const [past, setPast] = useState<string[]>([])
  const [future, setFuture] = useState<string[]>([])
  const [sort, setSort] = useState('name')
  const [direction, setDirection] = useState(1)
  const [job, setJob] = useState<Job>()
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [order, setOrder] = useState('')
  const [searching, setSearching] = useState(false)
  const [carving, setCarving] = useState(false)
  const [candidates, setCandidates] = useState<Results>()
  const [results, setResults] = useState<Results>()
  const [start, setStart] = useState(0)
  const [file, setFile] = useState('')
  const [data, setData] = useState<Preview>()
  const [problem, setProblem] = useState('')
  const [expand, setExpand] = useState(false)
  const id = current.session_id
  const running = job?.state === 'running'
  const analyze = <T,>(action: string, options: object = {}) =>
    disk<T>('analysis', { session_id: id, action, ...options })

  useEffect(() => {
    if (!active) return
    let ignore = false
    let timer: number
    async function poll() {
      try {
        const value = await analyze<Job>('status')
        if (ignore) return
        setJob(value)
        if (value.state === 'running') timer = window.setTimeout(poll, 600)
      } catch (e) { if (!ignore) setProblem(String(e)) }
    }
    void poll()
    return () => { ignore = true; clearTimeout(timer) }
  }, [active, id, running])

  useEffect(() => {
    if (!active || !job?.indexed || !searching) return
    let ignore = false
    const timer = window.setTimeout(() => {
      analyze<Results>('results', { query, category, order, offset: start })
        .then(value => { if (!ignore) setResults(value) })
        .catch(e => { if (!ignore) setProblem(String(e)) })
    }, 180)
    return () => { ignore = true; clearTimeout(timer) }
  }, [query, category, order, start, job?.indexed, active, id, searching])

  useEffect(() => {
    if (!active || !carving || !job?.carved) return
    let ignore = false
    analyze<Results>('candidates', { offset: start })
      .then(value => { if (!ignore) setCandidates(value) })
      .catch(e => { if (!ignore) setProblem(String(e)) })
    return () => { ignore = true }
  }, [active, carving, job?.carved, start, id])

  function task(action: string, path = '') {
    void run('正在更新任务…', async () => {
      setProblem('')
      setJob(await analyze<Job>(action, { path }))
    })
  }
  function view(path: string, position = 0) {
    void run('正在读取预览…', async () => {
      const next = await analyze<Preview>('preview', { path, offset: position })
      setPane(true)
      setFile(path)
      setData(next)
    })
  }
  const global = carving ? job?.carved && candidates : searching && job?.indexed && results
  const page = global || listing
  const skip = global ? start : offset
  const step = global ? 100 : 500
  function paginate(value: number) { if (global) setStart(value); else go(folder, value) }
  function clearView() {
    setFile(''); setData(undefined); setExpand(false)
  }
  function openFolder(path: string, travel = 0) {
    setSearching(false)
    setCarving(false)
    setFilter('')
    clearView()
    if (path !== folder) {
      if (travel < 0) setPast(past.slice(0, -1))
      else setPast([...past, folder].slice(-100))
      if (travel < 0) setFuture([...future, folder])
      else setFuture(travel > 0 ? future.slice(0, -1) : [])
    }
    go(path)
  }
  function search(kind = '') {
    setSearching(true); setCarving(false); setStart(0); setCategory(kind); setQuery(''); setFilter(''); clearView()
    if (!job?.indexed && !running) task('index')
  }
  useEffect(() => {
    if (!active) return
    function keys(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
        e.preventDefault()
        input.current?.focus()
        input.current?.select()
      }
      if (e.key === 'Escape') {
        if (expand) setExpand(false)
        else if (data) clearView()
        else if (filter) setFilter('')
      }
    }
    window.addEventListener('keydown', keys)
    return () => window.removeEventListener('keydown', keys)
  }, [active, expand, data, filter])
  const parts = folder ? folder.split('/') : []
  const name = current.image_path.split(/[\\/]/).pop()
  const visible = (page?.items || []).filter(item =>
    searching || item.name.toLocaleLowerCase().includes(filter.toLocaleLowerCase()))
  if (sort && !searching) visible.sort((a, b) => {
    if (a.directory !== b.directory) return a.directory ? -1 : 1
    return direction * (sort === 'name' ? a.name.localeCompare(b.name, 'zh-CN', { numeric: true }) :
      sort === 'type' ? typeName(a.name).localeCompare(typeName(b.name)) :
      sort === 'size' ? a.size - b.size : a.modified - b.modified)
  })
  function sortBy(field: string) {
    if (searching) { setOrder(field === 'modified' ? 'time' : field === 'size' ? 'size' : ''); setStart(0); return }
    setDirection(sort === field ? -direction : 1)
    setSort(field)
  }
  const categoryIcons = [ImageIcon, FileText, Music, Archive, Database, Files]
  return <div className={`im-browser${rail ? '' : ' im-no-rail'}`}>
    <header className="im-bar">
      <div className="im-buttons">
        <button aria-label="返回工具箱" title="返回 HXY 工具箱" onClick={back}><FolderOpen size={19} fill="#ee9b67" stroke="#c95832" /></button>
        <button aria-label="后退" disabled={!past.length} onClick={() => openFolder(past[past.length - 1], -1)}><ArrowLeft size={16} /></button>
        <button aria-label="前进" disabled={!future.length} onClick={() => openFolder(future[future.length - 1], 1)}><ArrowRight size={16} /></button>
        <button aria-label="刷新目录" onClick={refresh}><RefreshCw size={15} /></button>
        <button aria-label="切换侧栏" onClick={() => setRail(!rail)}><PanelLeft size={16} /></button>
      </div>
      <label className="im-quick"><Search size={15} />
        <input ref={input} value={searching ? query : filter}
          placeholder={searching ? '搜索所有可读分区的文件名或路径' : '搜索当前页 · 按 Enter 搜索整个镜像 (Ctrl+F)'}
          onChange={e => { if (searching) { setQuery(e.target.value); setStart(0) } else setFilter(e.target.value) }}
          onKeyDown={e => { if (!searching && e.key === 'Enter') { search(); setQuery(filter) } }} />
      </label>
      <button className="im-return" onClick={back}>返回 HXY</button>
    </header>
    {rail && <aside className="im-rail">
      <button aria-label="目录" onClick={() => openFolder('')}><House size={15} color="#d8632a" />主页</button>
      <div className="im-shortcuts">
        {categories.map((kind, index) => {
          const Icon = categoryIcons[index]
          return <button key={kind} onClick={() => search(kind)}><Icon size={18} color={colors[index]} />{kind}</button>
        })}
      </div>
      <h3>收藏夹</h3>
      {marks.filter(m => m.image === current.image_path).map(m => <button key={m.path} title={m.note || m.path} onClick={() => view(m.path)}>
        <Star size={14} fill="#ffca51" color="#eeaf38" /><span>{m.path.split('/').pop()}</span></button>)}
      <button onClick={() => add(true)}><Bookmark size={15} />案件与标记</button>
      <button aria-pressed={searching} onClick={() => search()}><Search size={15} />全盘搜索与时间线</button>
      <button aria-pressed={carving} onClick={() => { clearView(); setCarving(true); setSearching(false); setFilter(''); setStart(0) }}>
        <ScanLine size={15} />文件雕刻</button>
      <h3>此镜像</h3>
      {current.volumes.map(v => <button key={v.number} onClick={() => openFolder(v.folder)} title={v.folder || name}>
        <HardDrive size={16} color="#538eba" /><span>{current.drive_letter || `分区 ${v.number}`} · {v.filesystem.toUpperCase()}</span><small>{sizeLabel(v.size)}</small>
      </button>)}
      <h3>标签页</h3>
      <button onClick={() => add(false)}><PlusSquare size={15} />新建标签页</button>
      {mounted.map(item => <div key={item.session_id} className="im-tab" aria-current={item.session_id === id}>
        <button title={item.image_path} onClick={() => item.session_id === id ? openFolder('') : select(item.session_id, '')}>
          <Folder size={15} fill="#ffca51" strokeWidth={0} /><span>{item.image_path.split(/[\\/]/).pop()}</span></button>
        <button aria-label={item.drive_letter ? '卸载盘符' : '关闭镜像'} title="关闭镜像并释放盘符" onClick={() => close(item.session_id)}><X size={13} /></button>
      </div>)}
      <div className="im-bottom"><ShieldCheck size={15} />{current.format.toUpperCase()} · 只读</div>
    </aside>}
    <main className="im-files">
    <div className="im-path">
      <button aria-label="上一级" disabled={!folder && !carving && !searching} onClick={() => openFolder((searching || carving) ? folder : parts.slice(0, -1).join('/'))}><ArrowUp size={16} /></button>
      <div className="im-crumbs">
        <button title={current.image_path} onClick={() => openFolder('')}>{current.drive_letter || name}</button><ChevronRight size={13} />
        {searching || carving ? <strong>{carving ? '文件雕刻' : '搜索结果'}</strong> : parts.map((part, i) => <span key={i}>
          <button onClick={() => openFolder(parts.slice(0, i + 1).join('/'))}>{part}</button><ChevronRight size={13} /></span>)}
      </div>
      {data && <small>已选择 1 项 · {sizeLabel(data.size)}</small>}
      <div className="im-buttons">
        <button aria-label="导出选中项" title="导出" disabled={!file} onClick={() => save(file)}><Download size={16} /></button>
        <button aria-label="复制路径" title="复制镜像内路径" onClick={() => void navigator.clipboard.writeText(file || folder || '/')}><Copy size={15}/></button>
        <button aria-label="标记选中项" title="标记" disabled={!file || file.startsWith(':carve/')} onClick={() => bookmark(file)}><Bookmark size={15}/></button>
        <i />
        <button aria-label="列表视图" aria-pressed={!grid} onClick={() => setGrid(false)}><List size={16} /></button>
        <button aria-label="图标视图" aria-pressed={grid} onClick={() => setGrid(true)}><LayoutGrid size={15} /></button>
        <button aria-label="切换预览窗格" aria-pressed={pane} onClick={() => { setPane(!pane); setExpand(false) }}><PanelRight size={16} /></button>
      </div>
    </div>
    {carving && <div className="im-line im-search">
      <span className="im-hint">扫描镜像中的连续 PNG、JPEG、PDF，结果以偏移量命名。单项上限 64 MiB，最多 1 万项。可能包含现有文件、误报或不完整文件。</span>
      <button className="jbtn" disabled={running} onClick={() => {
        setStart(0); setCandidates(undefined); setData(undefined); setFile(''); setExpand(false); task('carve')
      }}>{job?.carved ? '重新扫描' : '开始扫描'}</button>
    </div>}
    {carving && job?.action === 'carve' && job.state === 'cancelled' && <p>扫描已停止，仅显示已发现的候选文件。</p>}
    {running && <div className="im-line">
      <span className="im-hint">{job.action === 'index' ? `正在建立索引，已找到 ${job.count} 个文件` :
        job.action === 'carve' ? `扫描进度 ${sizeLabel(job.count)} / ${sizeLabel(job.total || 0)}，找到 ${job.found || 0} 项` :
        `正在校验 ${job.path} · ${sizeLabel(job.count)} / ${sizeLabel(job.total || 0)}`}</span>
      <button onClick={() => task('cancel')}>停止任务</button>
    </div>}
    {(problem || job?.error) && <p className="im-error">{problem || job?.error}</p>}
    {searching && job?.indexed && <>
      <div className="im-line im-search">
        <span className="im-hint">按名称和路径搜索 · {global ? global.total : 0} 项</span>
        <select aria-label="文件类型" value={category} onChange={e => { setCategory(e.target.value); setStart(0) }}>
          <option value="">所有类型</option>
          {categories.map(name => <option key={name}>{name}</option>)}
        </select>
        <select aria-label="排序" value={order} onChange={e => { setOrder(e.target.value); setStart(0) }}>
          <option value="">索引顺序</option><option value="time">时间线 · 最近修改</option><option value="size">大小 · 从大到小</option>
        </select>
      </div>
      {(job.index_limit || job.skipped > 0) && <p className="im-error">{job.index_limit && '已达到 20 万项索引上限。'}跳过 {job.skipped} 个目录，结果可能不完整。</p>}
    </>}
    {searching && !job?.indexed && !running && <button className="jbtn" onClick={() => task('index')}>建立文件索引</button>}
    <div className={data && pane ? `im-split${expand ? ' im-expanded' : ''}` : 'im-split im-single'}>
      {(!data || !expand || !pane) && <div className="im-list">
        {page && ((!searching && !carving) || global) && <>
          <div className="im-table" key={folder + ':' + skip + ':' + grid}>
            {grid ? <div className="im-grid">{visible.map(item => {
              const path = global ? item.name : join(folder, item.name)
              return <button key={path} title={item.name} className={file === path ? 'im-chosen' : ''}
                onClick={() => item.directory ? openFolder(path) : view(path)}>
                <Thumbnail id={id} path={path} dir={item.directory} />
                <span>{item.name.replace(/^:carve\//, '')}</span>
              </button>
            })}</div> : <table>
              <thead><tr>{[['name','名称'], ['modified','修改日期'], ['type','类型'], ['size','大小']].map(([field, label]) =>
                <th key={field}><button onClick={() => sortBy(field)}>{label}{!searching && sort === field && <ChevronUp size={12} style={{ transform: direction < 0 ? 'rotate(180deg)' : '' }}/>}</button></th>)}
                <th aria-label="操作" /></tr></thead>
              <tbody>{visible.map(item => {
                const path = global ? item.name : join(folder, item.name)
                const open = () => item.directory ? openFolder(path) : view(path)
                return <tr key={path} className={file === path ? 'im-chosen' : ''} onClick={open}>
                  <td><button title={path}><ItemIcon path={path} dir={item.directory} /><span>{item.name.replace(/^:carve\//, '')}</span></button></td>
                  <td>{time(item.modified)}</td>
                  <td>{item.directory ? '文件夹' : typeName(path)}</td>
                  <td>{item.directory ? '—' : sizeLabel(item.size)}</td>
                  <td>{!item.directory && <button aria-label="导出" title="导出文件" onClick={e => { e.stopPropagation(); save(path) }}><Download size={14} /></button>}</td>
                </tr>
              })}</tbody>
            </table>}
            {!visible.length && <p className="im-empty">{global || filter ? '没有匹配的文件' : '此目录没有可显示的文件'}</p>}
          </div>
          <div className="im-line im-footer">
            <span className="im-hint">{global ? `共 ${global.total} 项` : `本页 ${page.items.length} 项`}</span>
            {(skip > 0 || (global ? skip + step < global.total : page.more)) && <>
              <button className="jbtn" disabled={!skip} onClick={() => paginate(skip - step)}>上一页</button>
              <span>第 {skip / step + 1} 页</span>
              <button className="jbtn" disabled={global ? skip + step >= global.total : !page.more} onClick={() => paginate(skip + step)}>下一页</button>
            </>}
          </div>
        </>}
      </div>}
      {data && pane && <aside className="im-preview">
        <ViewData key={file} data={data} />
        <div className="im-line">
          <ItemIcon path={file} dir={false} />
          <strong>{file.replace(/^:carve\//, '')}</strong>
          <button onClick={() => setExpand(!expand)}>{expand ? '分栏' : '展开'}</button>
          <button aria-label="关闭预览" onClick={() => { setFile(''); setData(undefined); setExpand(false) }}><X size={15} /></button>
        </div>
        <dl>
          <dt>类型</dt><dd>{typeName(file)}</dd>
          <dt>大小</dt><dd>{sizeLabel(data.size)}</dd>
          <dt>修改日期</dt><dd>{time(data.modified)}</dd>
          <dt>位置</dt><dd>{file.split('/').slice(0, -1).join('/') || '/'}</dd>
        </dl>
        <div className="im-line im-footer">
          <button className="jbtn" disabled={running} onClick={() => task('digest', file)}>计算 SHA-256</button>
          <button className="jbtn" onClick={() => save(file)}>导出文件</button>
          {!file.startsWith(':carve/') && <button className="jbtn" onClick={() => bookmark(file)}>添加标记</button>}
          {(data.offset > 0 || data.more) && <>
            <button disabled={!data.offset} onClick={() => view(file, data.offset - 16384)}>上一段</button>
            <span>0x{hex(data.offset)}</span>
            <button disabled={!data.more} onClick={() => view(file, data.offset + 16384)}>下一段</button>
          </>}
        </div>
        {job?.sha256 && job.path === file && <code className="im-digest">{job.sha256}</code>}
      </aside>}
    </div>
    </main>
  </div>
}
