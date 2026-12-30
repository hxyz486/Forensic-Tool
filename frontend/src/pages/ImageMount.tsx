import { useEffect, useRef, useState } from 'react'
import { HardDrive, RefreshCw, ShieldCheck, X } from 'lucide-react'
import ImageCases, { type Mark } from './ImageCases'
import ImageExplorer from './ImageExplorer'
import { disk, type Listing, type Session, type Status } from './imageDisk'
import { waitForNativeApi } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import './imageMount.css'

const basename = (path: string) => path.split(/[\\/]/).pop()

export default function ImageMount({ onBack, active }: { onBack: () => void; active: boolean }) {
  const [panel, setPanel] = useState(false)
  const [showCases, setShowCases] = useState(false)
  const [marks, setMarks] = useState<Mark[]>([])
  const [status, setStatus] = useState<Status>()
  const [source, setSource] = useState('')
  const [drive, setDrive] = useState('')
  const [selected, setSelected] = useState('')
  const [folder, setFolder] = useState('')
  const [offset, setOffset] = useState(0)
  const [listing, setListing] = useState<Listing>()
  const [help, setHelp] = useState(false)
  const [busy, setBusy] = useState('')
  const running = useRef(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const current = status?.mounted.find(s => s.session_id === selected)

  async function run(label: string, action: () => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(label)
    setError('')
    setMessage('')
    try { await action() }
    catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { running.current = false; setBusy('') }
  }

  async function browse(id: string, path = '', start = 0) {
    const page = await disk<Listing>('list', { session_id: id, path, offset: start })
    setListing(page)
    setSelected(id)
    setFolder(path)
    setOffset(start)
  }

  async function refresh(preferred = selected) {
    const next = await disk<Status>('status')
    setStatus(next)
    if (!next.dokan || !next.available_drives.includes(drive)) setDrive('')
    const id = next.mounted.find(s => s.session_id === preferred)?.session_id || next.mounted[0]?.session_id
    if (!id) {
      if (selected) { setShowCases(false); setPanel(false) }
      setSelected('')
      setListing(undefined)
      return
    }
    if (id !== selected) {
      setSelected(id)
      setListing(undefined)
      setFolder('')
      setOffset(0)
      await browse(id)
    } else await browse(id, folder, offset)
  }

  useEffect(() => {
    if (active) void run('正在读取镜像状态…', () => refresh())
  }, [active])

  function mount() {
    void run('正在识别文件系统…', async () => {
      const session = await disk<Session>('mount', { image_path: source.trim(), drive_letter: drive, read_only: true })
      setSource('')
      setPanel(false)
      setShowCases(false)
      await refresh(session.session_id)
    })
  }

  function openEvidence(image: string, path: string) {
    void run('正在打开案件中的镜像…', async () => {
      const entry = status?.mounted.find(s => s.image_path === image)
        || await disk<Session>('mount', { image_path: image })
      await refresh(entry.session_id)
      if (path || entry.session_id === selected) await browse(entry.session_id, path)
      setShowCases(false)
      setPanel(false)
    })
  }

  function bookmark(path: string) {
    if (!current) return
    const image = current.image_path
    if (!marks.some(mark => mark.image === image && mark.path === path)) {
      setMarks([...marks, { image, path, note: '' }])
    }
    setShowCases(true)
    setPanel(true)
    setHelp(false)
    setMessage('已添加到标记列表，请保存案件以便下次使用。')
  }

  function close(id: string) {
    void run('正在关闭镜像…', async () => {
      await disk('dismount', { session_id: id })
      await refresh()
    })
  }

  function save(path: string) {
    void run('正在导出文件…', async () => {
      const output = await (await waitForNativeApi())?.choose_save_file?.(basename(path))
      if (!output) return
      await disk('export', { session_id: selected, path, output })
      setMessage(`已导出到 ${output}`)
    })
  }

  const go = (path: string, start = 0) => void run('正在读取目录…', () => browse(selected, path, start))
  const tutorial = <button className="jbtn" aria-expanded={help} onClick={() => setHelp(!help)}>使用教程</button>
  useEffect(() => {
    if (!active || !current || !panel) return
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape') setPanel(false)
    }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [active, panel, current])
  return <div className={current ? 'image-mount im-open' : 'image-mount'}>
    <WorkspaceHeader actions={tutorial} legacy={actions => <header><button onClick={onBack}>返回</button>{actions}</header>} />
    <fieldset disabled={!!busy}>
      <div className="im-panel" hidden={!!current && !panel}>
      <section className="im-box">
        {current && <div className="im-line im-panel-head">{tutorial}<button className="im-panel-close" aria-label="返回浏览" onClick={() => setPanel(false)}><X size={17}/></button></div>}
        {help && <section className="im-help">
      <strong>如何打开镜像</strong>
      <ol>
        <li>选择本地 RAW、IMG、DD 或 E01 等镜像。分卷请放在同一文件夹中并选择第一卷。</li>
        <li>内置浏览无需驱动。要让资源管理器看到只读盘符，请先安装 Dokan 2 Runtime，刷新并选择空闲盘符。</li>
        <li>打开可识别的分区，点击文件夹进入下级目录。导出时请选择新的文件名，已有文件不会被覆盖。</li>
        <li>点击文件名分段查看文本或 Hex。支持的图片可直接预览缩略图。计算 SHA-256 会读取该文件的全部内容。</li>
        <li>点击「全盘搜索与时间线」为可读分区建立临时索引。按文件路径或扩展名筛选，按修改时间查看时间线。索引随镜像关闭释放。</li>
        <li>「文件雕刻」扫描已打开镜像的逻辑磁盘空间，识别连续的 PNG、JPEG 和 PDF。请预览核实再导出，碎片化或已覆盖的数据可能无法恢复。</li>
        <li>在预览中添加标记并写备注，在「案件与标记」中保存镜像路径和标记。重新打开案件时，点击「打开证据」读取对应镜像。</li>
        <li>使用完毕后关闭镜像。退出工具箱也会释放盘符。仅提供文件系统视图，不创建物理磁盘设备，不写入原镜像。</li>
      </ol>
        </section>}
        <div className="im-line im-top">
          <strong>打开镜像</strong>
          <span className="im-badge"><ShieldCheck size={15} />只读</span>
          <span className="im-hint">{!status ? '检测环境中…' : status.dokan ? '已检测到 Dokan 2' : '未检测到 Dokan 2，可使用内置浏览'}</span>
          <button className="jbtn" aria-expanded={showCases} onClick={() => setShowCases(!showCases)}>案件与标记</button>
          <button className="jbtn" onClick={() => run('正在刷新…', () => refresh())}><RefreshCw size={14} />刷新</button>
        </div>
        <div className="im-line">
          <input aria-label="镜像路径" placeholder="本地镜像路径，例如 RAW、IMG、DD、E01" value={source} onChange={e => setSource(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && source.trim()) mount() }} />
          <button className="jbtn" onClick={() => run('正在选择文件…', async () => {
            const path = await (await waitForNativeApi())?.choose_file?.('disk')
            if (path) setSource(path)
          })}>选择镜像</button>
          <select aria-label="打开方式" value={drive} onChange={e => setDrive(e.target.value)}>
            <option value="">内置浏览</option>
            {status?.dokan && status.available_drives.map(d => <option key={d} value={d}>挂载到 {d}</option>)}
          </select>
          <button className="jbtn jbtn-primary" disabled={!source.trim()} onClick={mount}>{drive ? '只读挂载' : '打开镜像'}</button>
        </div>
        <div hidden={!showCases}>
          <ImageCases mounted={status?.mounted || []} selected={selected} folder={folder} marks={marks} change={setMarks} open={openEvidence} />
        </div>
      </section>
      </div>
      {(busy || error || message) && <div role="status" className={`im-notice ${error ? 'im-error' : 'im-hint'}`} onClick={() => { setMessage(''); setError('') }}>{busy || error || message}</div>}
      {current && status ? <section className="im-window">
          <ImageExplorer key={selected} current={current} listing={listing} folder={folder} offset={offset}
            go={go} bookmark={bookmark} save={save} active={active && !panel} run={run}
            back={onBack} add={cases => { setPanel(true); setShowCases(cases); setHelp(false) }}
            refresh={() => run('正在刷新…', () => refresh())} marks={marks} mounted={status.mounted}
            close={close} select={(id, path) => run('正在读取目录…', () => browse(id, path))} />
      </section> : <section className="im-empty">
        <HardDrive size={36} />
        <strong>尚未打开镜像</strong>
        <span>选择镜像后，可在这里浏览可读分区并导出文件。内置浏览无需安装驱动。</span>
      </section>}
    </fieldset>
  </div>
}
