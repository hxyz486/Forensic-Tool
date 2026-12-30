import { API_BASE, waitForNativeApi } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { useCallback, useEffect, useMemo, useState } from 'react'



interface Props { onBack: () => void }
interface ImageFile { folder: string; count: number; files: string[]; full_paths: string[] }
interface AutoConfig { found: boolean; piece_size?: number; cols?: number; rows?: number; total_pieces?: number; generations?: number; population?: number; error?: string }
interface TaskResult { task_id: string; status: string; command: string; stdout: string; stderr: string; log: string; returncode: number | null; output?: string; output_dir?: string }
interface SmartResult { output: string; rows: number; cols: number; width: number; height: number; method: 'filename' | 'edges' }


async function pickFile() { const api = await waitForNativeApi(); return api?.choose_file ? await api.choose_file('image') : '' }
async function pickFolder() { const api = await waitForNativeApi(); return api?.choose_folder ? await api.choose_folder() : '' }
async function pickSave(defaultName = '') { const api = await waitForNativeApi(); return api?.choose_save_file ? await api.choose_save_file(defaultName) : '' }

function parseJsonError(data: unknown) {
  if (data && typeof data === 'object' && 'detail' in data) return String((data as any).detail)
  if (data && typeof data === 'object' && 'message' in data) return String((data as any).message)
  return JSON.stringify(data)
}
function imageListOutput(folder: string) { return `${folder.replace(/[\\/]+$/, '')}/拼接结果.png` }
function previewUrl(path: string) { return `${API_BASE}/api/images/preview?path=${encodeURIComponent(path)}&t=${Date.now()}` }
function isDone(status: string) { return ['completed', 'failed', 'timeout', 'cancelled'].includes(status) }
function parseIntOr(value: string, fallback: number) {
  const parsed = parseInt(value, 10)
  return Number.isFinite(parsed) ? parsed : fallback
}
const DEFAULT_MONTAGE_SETTINGS = {
  cols: 0,
  cellWidth: 0,
  cellHeight: 0,
  gap: 0,
  background: 'white',
  sort: 'name_asc',
}

export default function JigsawPuzzle({ onBack }: Props) {
  const [activeTab, setActiveTab] = useState('smart')
  const [showHelp, setShowHelp] = useState(false)
  const [mMode, setMMode] = useState<'default' | 'custom'>('default')

  useEffect(() => {
    if (!showHelp) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setShowHelp(false)
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [showHelp])

  const [mFolder, setMFolder] = useState('')
  const [mFiles, setMFiles] = useState<ImageFile | null>(null)
  const [mCols, setMCols] = useState('0')
  const [mCW, setMCW] = useState('0')
  const [mCH, setMCH] = useState('0')
  const [mGap, setMGap] = useState('0')
  const [mBg, setMBg] = useState('white')
  const [mSort, setMSort] = useState('name_asc')
  const [mOutput, setMOutput] = useState('')
  const [mRunning, setMRunning] = useState(false)
  const [mInfo, setMInfo] = useState('')
  const [mResult, setMResult] = useState('')
  const [smartFolder, setSmartFolder] = useState('')
  const [smartWidth, setSmartWidth] = useState('')
  const [smartHeight, setSmartHeight] = useState('')
  const [smartOutput, setSmartOutput] = useState('')
  const [smartRunning, setSmartRunning] = useState(false)
  const [smartError, setSmartError] = useState('')
  const [smartResult, setSmartResult] = useState<SmartResult | null>(null)

  const [sImage, setSImage] = useState('')
  const [sCols, setSCols] = useState('4')
  const [sRows, setSRows] = useState('3')
  const [sMode, setSMode] = useState('area')
  const [sOutput, setSOutput] = useState('')
  const [sResult, setSResult] = useState('')

  const [gSrc, setGSrc] = useState('')
  const [gPuzzle, setGPuzzle] = useState('')
  const [gSize, setGSize] = useState('64')
  const [gGen, setGGen] = useState('20')
  const [gPop, setGPop] = useState('200')
  const [gOutput, setGOutput] = useState('')
  const [gLog, setGLog] = useState('')
  const [gCommand, setGCommand] = useState('')
  const [gPreview, setGPreview] = useState('')
  const gPreviewUrl = useMemo(() => previewUrl(gPreview), [gPreview])
  const [gRunning, setGRunning] = useState(false)
  const [gTask, setGTask] = useState<'create' | 'solve' | ''>('')
  const [gActiveTaskId, setGActiveTaskId] = useState('')
  const [gAutoConfig, setGAutoConfig] = useState<AutoConfig | null>(null)

  const updateInfo = useCallback((data: ImageFile | null) => {
    if (!data?.count) { setMInfo('没有图片'); return }
    const total = data.count
    const cols = (mMode === 'default' ? DEFAULT_MONTAGE_SETTINGS.cols : parseIntOr(mCols, 0)) || Math.max(Math.floor(Math.sqrt(total)), 1)
    const cw = mMode === 'default' ? DEFAULT_MONTAGE_SETTINGS.cellWidth : parseIntOr(mCW, 0)
    const ch = mMode === 'default' ? DEFAULT_MONTAGE_SETTINGS.cellHeight : parseIntOr(mCH, 0)
    const gap = mMode === 'default' ? DEFAULT_MONTAGE_SETTINGS.gap : parseIntOr(mGap, 0)
    const rows = Math.ceil(total / cols)
    if (cw > 0 && ch > 0) {
      const canW = cols * cw + (cols + 1) * gap
      const canH = rows * ch + (rows + 1) * gap
      setMInfo(`总数：${total} | 网格：${cols}x${rows} | 画布：${canW}x${canH}px`)
      return
    }
    setMInfo(`总数：${total} | 网格：${cols}x${rows} | 单格：自动（按原图最大尺寸）`)
  }, [mCH, mCW, mCols, mGap, mMode])

  const refreshFiles = useCallback(async (folderOverride?: string) => {
    const folder = folderOverride || mFolder
    if (!folder) return
    try {
      const res = await fetch(`${API_BASE}/api/images/list?limit=100&folder=${encodeURIComponent(folder)}`)
      const data = await res.json()
      if (!res.ok) throw new Error(parseJsonError(data))
      setMFiles(data)
      if (!mOutput || folderOverride) setMOutput(imageListOutput(data.folder))
      updateInfo(data)
    } catch (e: any) {
      setMFiles(null)
      setMInfo(e.message || '读取文件夹失败')
    }
  }, [mFolder, mOutput, updateInfo])

  const chooseFolder = async () => {
    const p = await pickFolder()
    if (!p) { setMInfo('没有选择文件夹，也可以手动输入路径。'); return }
    setMFolder(p)
    setMOutput(imageListOutput(p))
    await refreshFiles(p)
  }

  const chooseInputFile = async (setter: (value: string) => void, logSetter?: (value: string) => void) => {
    const p = await pickFile()
    if (!p) { logSetter?.('没有选择文件，也可以手动输入完整路径。'); return }
    setter(p)
  }

  const chooseSaveFile = async (setter: (value: string) => void, defaultName = '') => {
    const p = await pickSave(defaultName)
    if (p) setter(p)
  }

  const restoreFromFolder = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (smartRunning || !smartFolder.trim()) return
    setSmartRunning(true)
    setSmartResult(null)
    setSmartError('')
    try {
      const response = await fetch(`${API_BASE}/api/jigsaw/smart`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          folder: smartFolder.trim(),
          width: Number(smartWidth),
          height: Number(smartHeight),
          output: smartOutput.trim(),
        }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(parseJsonError(data))
      setSmartResult(data)
    } catch (error) {
      setSmartError(error instanceof Error ? error.message : String(error))
    } finally {
      setSmartRunning(false)
    }
  }

  const doMontage = async () => {
    if (!mFolder) { setMResult('请先选择图片文件夹。'); return }
    setMRunning(true)
    setMResult('正在拼接...')
    try {
      const payload = mMode === 'default'
        ? {
            folder: mFolder,
            mode: 'fidelity',
            cols: DEFAULT_MONTAGE_SETTINGS.cols,
            cell_width: DEFAULT_MONTAGE_SETTINGS.cellWidth,
            cell_height: DEFAULT_MONTAGE_SETTINGS.cellHeight,
            gap: DEFAULT_MONTAGE_SETTINGS.gap,
            background: DEFAULT_MONTAGE_SETTINGS.background,
            sort_mode: DEFAULT_MONTAGE_SETTINGS.sort,
            output: mOutput,
          }
        : {
            folder: mFolder,
            mode: 'custom',
            cols: parseIntOr(mCols, 0),
            cell_width: parseIntOr(mCW, 0),
            cell_height: parseIntOr(mCH, 0),
            gap: parseIntOr(mGap, 0),
            background: mBg,
            sort_mode: mSort,
            output: mOutput,
          }
      const res = await fetch(`${API_BASE}/api/montage`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      const d = await res.json()
      setMResult(res.ok && d.status === 'completed' ? `完成 -> ${d.output}\n${d.info || ''}` : `失败：${parseJsonError(d)}`)
    } catch (e: any) { setMResult(`错误：${e.message}`) } finally { setMRunning(false) }
  }

  const doStretch = async () => {
    if (!sImage) { setSResult('请先选择输入图片。'); return }
    setSResult('正在转换...')
    try {
      const res = await fetch(`${API_BASE}/api/stretch`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ image_path: sImage, cols: parseInt(sCols, 10), rows: parseInt(sRows, 10), mode: sMode, output: sOutput }) })
      const d = await res.json()
      setSResult(res.ok && d.status === 'completed' ? `完成 -> ${d.output}\n${d.info || ''}` : `失败：${parseJsonError(d)}`)
    } catch (e: any) { setSResult(`错误：${e.message}`) }
  }

  const doAutoConfig = async () => {
    if (!gSrc) { setGLog('请先选择原图。'); return }
    try {
      const res = await fetch(`${API_BASE}/api/gaps/auto`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ src_path: gSrc }) })
      const d: AutoConfig = await res.json()
      setGAutoConfig(d)
      if (res.ok && d.found) {
        setGSize(String(d.piece_size)); setGGen(String(d.generations)); setGPop(String(d.population))
        setGLog(`碎片：${d.piece_size}px | 网格：${d.cols}x${d.rows} | 总数：${d.total_pieces}`)
      } else setGLog(d.error || parseJsonError(d))
    } catch (e: any) { setGLog(`错误：${e.message}`) }
  }

  const pollGapsTask = async (task: TaskResult) => {
    setGActiveTaskId(task.task_id)
    setGCommand(task.command || '')
    setGLog(task.log || `任务已排队：${task.task_id}`)
    let current = task
    while (!isDone(current.status)) {
      await new Promise(resolve => window.setTimeout(resolve, 1000))
      const poll = await fetch(`${API_BASE}/api/tasks/${current.task_id}`)
      const next: TaskResult = await poll.json()
      if (!poll.ok) throw new Error(parseJsonError(next))
      current = next
      setGCommand(current.command || '')
      setGLog(current.log || `任务状态：${current.status} / ${current.task_id}`)
    }
    setGCommand(current.command || '')
    setGLog(current.log || `任务结束：${current.status}`)
    return current
  }

  const doGapsCreate = async () => {
    if (!gSrc) { setGLog('请先选择原图。'); return }
    setGRunning(true); setGTask('create'); setGActiveTaskId(''); setGPreview(''); setGCommand(''); setGLog('拼图生成任务启动中...')
    try {
      const res = await fetch(`${API_BASE}/api/gaps/create`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ src_path: gSrc, piece_size: parseInt(gSize, 10) || 64, output: gOutput }) })
      const task: TaskResult = await res.json()
      if (!res.ok) throw new Error(parseJsonError(task))
      const done = await pollGapsTask(task)
      if (done.status === 'completed' && done.output) { setGPuzzle(done.output); setGPreview(done.output) }
    } catch (e: any) { setGLog(`错误：${e.message}`) } finally { setGRunning(false); setGTask(''); setGActiveTaskId('') }
  }

  const doGapsSolve = async () => {
    if (!gPuzzle) { setGLog('请先选择要还原的拼图。'); return }
    setGRunning(true); setGTask('solve'); setGActiveTaskId(''); setGPreview(''); setGCommand(''); setGLog('拼图还原任务启动中...')
    try {
      const res = await fetch(`${API_BASE}/api/gaps/solve`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ puzzle_path: gPuzzle, piece_size: parseInt(gSize, 10) || 64, generations: parseInt(gGen, 10) || 20, population: parseInt(gPop, 10) || 200, output: gOutput }) })
      const task: TaskResult = await res.json()
      if (!res.ok) throw new Error(parseJsonError(task))
      const done = await pollGapsTask(task)
      if (done.status === 'completed' && done.output) setGPreview(done.output)
    } catch (e: any) { setGLog(`错误：${e.message}`) } finally { setGRunning(false); setGTask(''); setGActiveTaskId('') }
  }

  const cancelGapsTask = async () => {
    try {
      if (gActiveTaskId) await fetch(`${API_BASE}/api/tasks/${gActiveTaskId}/cancel`, { method: 'POST' })
      else await fetch(`${API_BASE}/api/gaps/cancel`, { method: 'POST' })
      setGLog(prev => `${prev}\n已请求取消...`)
    } catch (e: any) { setGLog(`取消失败：${e.message}`) }
  }

  useEffect(() => { if (activeTab === 'montage' && mFolder) refreshFiles() }, [activeTab, mFolder, refreshFiles])

  return (
    <div className="jigsaw-page">
      <WorkspaceHeader
        actions={<button className="jbtn vol-help-btn" onClick={() => setShowHelp(true)}>使用教程</button>}
        legacy={actions => <>
          <button className="back-btn" onClick={onBack}>返回</button>
          <div className="jigsaw-header vol-title-row"><div><h2>全流程拼图</h2><p>智能拼图 | 拼接 | 正方形转换 | 拼图排序</p></div>{actions}</div>
        </>}
      />
      <div className="jigsaw-tabs">
        <button className={`jtab ${activeTab === 'smart' ? 'active' : ''}`} onClick={() => setActiveTab('smart')}>智能拼图</button>
        <button className={`jtab ${activeTab === 'montage' ? 'active' : ''}`} onClick={() => setActiveTab('montage')}>拼接</button>
        <button className={`jtab ${activeTab === 'stretch' ? 'active' : ''}`} onClick={() => setActiveTab('stretch')}>正方形转换</button>
        <button className={`jtab ${activeTab === 'gaps' ? 'active' : ''}`} onClick={() => setActiveTab('gaps')}>拼图排序</button>
      </div>

      {activeTab === 'smart' && <div className="jigsaw-body">
        <form className="jcard jform" onSubmit={restoreFromFolder}>
          <h3>文件夹碎块还原</h3>
          <label htmlFor="smart-jigsaw-folder">碎块文件夹</label>
          <div className="jrow">
            <input id="smart-jigsaw-folder" className="jinp flex-1" value={smartFolder} onChange={e => setSmartFolder(e.target.value)} placeholder="选择同一张图的矩形碎块所在目录" disabled={smartRunning} required />
            <button type="button" className="jbtn" disabled={smartRunning} onClick={async () => {
              const folder = await pickFolder()
              if (folder) setSmartFolder(folder)
            }}>选择文件夹</button>
          </div>
          <p className="jmeta">优先识别 r1_c1 这样的行列编号，否则按图像边缘推断网格和碎块顺序。</p>
          <div className="jrow">
            <div className="param-item">
              <label htmlFor="smart-jigsaw-width">目标宽度（像素）</label>
              <input id="smart-jigsaw-width" className="jinp" type="number" min="1" max="16384" value={smartWidth} onChange={e => setSmartWidth(e.target.value)} placeholder="自动" disabled={smartRunning} />
            </div>
            <div className="param-item">
              <label htmlFor="smart-jigsaw-height">目标高度（像素）</label>
              <input id="smart-jigsaw-height" className="jinp" type="number" min="1" max="16384" value={smartHeight} onChange={e => setSmartHeight(e.target.value)} placeholder="自动" disabled={smartRunning} />
            </div>
          </div>
          <p className="jmeta">留空按碎块尺寸还原，只填一边则等比例调整，两边都填则拉伸到指定尺寸。</p>
          <label htmlFor="smart-jigsaw-output">输出 PNG</label>
          <div className="jrow">
            <input id="smart-jigsaw-output" className="jinp flex-1" value={smartOutput} onChange={e => setSmartOutput(e.target.value)} placeholder="默认保存到拼图输出目录" disabled={smartRunning} />
            <button type="button" className="jbtn" disabled={smartRunning} onClick={() => chooseSaveFile(setSmartOutput, '智能还原.png')}>另存为</button>
          </div>
          <div className="jrow action-row"><button type="submit" className="jbtn jbtn-primary jbtn-run" disabled={!smartFolder.trim() || smartRunning}>{smartRunning ? '正在匹配碎块…' : '自动拼接并还原'}</button></div>
          {smartError && <p role="alert" className="jmeta">{smartError}</p>}
          {smartResult && <div role="status">
            <p className="jmeta">{smartResult.method === 'filename' ? '按文件名行列还原' : '按边缘匹配还原'} · {smartResult.rows} 行 × {smartResult.cols} 列 · {smartResult.width} × {smartResult.height} px</p>
            <input className="jinp" aria-label="还原图片路径" value={smartResult.output} readOnly />
          </div>}
        </form>
      </div>}

      {activeTab === 'montage' && <div className="jigsaw-body">
        <div className="jigsaw-grid-2col">
          <div className="jcard"><h3>源文件夹</h3><div className="jrow"><input className="jinp flex-1" value={mFolder} onChange={e => setMFolder(e.target.value)} placeholder="文件夹路径" /><button className="jbtn" onClick={chooseFolder}>选择</button></div><div className="jrow"><button className="jbtn" onClick={() => refreshFiles()}>刷新列表</button></div>{mFiles && <p className="jmeta">共 {mFiles.count} 张图片</p>}<div className="jfilelist">{mFiles?.files?.slice(0, 100).map((f, i) => <span key={i} className="jfile">{f}</span>)}</div></div>
          <div className="jcard"><h3>排版设置</h3><div className="jform"><label>模式</label><div className="radio-group"><label className={`jradio ${mMode === 'default' ? 'active' : ''}`} onClick={() => setMMode('default')}>LSB/隐写保真模式（推荐）</label><label className={`jradio ${mMode === 'custom' ? 'active' : ''}`} onClick={() => setMMode('custom')}>自定义</label></div>{mMode === 'default' ? <div className="jmeta">LSB/隐写保真模式会默认按原图最大尺寸排版、保持比例、优先输出 PNG，尽量减少缩放和有损压缩对最低位隐写信息的破坏。</div> : <><label>列数（0=自动）</label><input className="jinp" value={mCols} onChange={e => setMCols(e.target.value)} /><label>单格宽度（0=自动）</label><input className="jinp" value={mCW} onChange={e => setMCW(e.target.value)} /><label>单格高度（0=自动）</label><input className="jinp" value={mCH} onChange={e => setMCH(e.target.value)} /><label>间距</label><input className="jinp" value={mGap} onChange={e => setMGap(e.target.value)} /><label>背景色</label><div className="jrow"><input className="jinp flex-1" value={mBg} onChange={e => setMBg(e.target.value)} /><input type="color" className="colorpick" onChange={e => setMBg(e.target.value)} /></div><label>排序</label><select className="jselect" value={mSort} onChange={e => setMSort(e.target.value)}><option value="name_asc">名称升序</option><option value="name_desc">名称降序</option><option value="time_asc">修改时间升序</option><option value="time_desc">修改时间降序</option></select></>}<p className="jmeta">预览：{mInfo || '点击刷新'}</p></div></div>
        </div>
        <div className="jcard"><h3>输出与运行</h3><div className="jrow"><input className="jinp flex-1" value={mOutput} onChange={e => setMOutput(e.target.value)} placeholder="输出路径" /><button className="jbtn" onClick={() => chooseSaveFile(setMOutput, '拼接结果.png')}>另存为</button></div><div className="jrow action-row"><button className="jbtn jbtn-primary jbtn-run" onClick={doMontage} disabled={mRunning}>开始拼接</button>{mRunning && <button className="jbtn jbtn-danger" onClick={() => fetch(`${API_BASE}/api/montage/cancel`, { method: 'POST' })}>取消</button>}</div>{mResult && <textarea className="jlog" readOnly value={mResult} rows={3} />}</div>
      </div>}

      {activeTab === 'stretch' && <div className="jigsaw-body">
        <div className="jigsaw-grid-2col"><div className="jcard"><h3>输入图片</h3><div className="jrow"><input className="jinp flex-1" value={sImage} onChange={e => setSImage(e.target.value)} placeholder="图片完整路径" /><button className="jbtn" onClick={() => chooseInputFile(setSImage, setSResult)}>选择</button></div></div><div className="jcard"><h3>网格划分</h3><div className="jform"><label>列数</label><input className="jinp" value={sCols} onChange={e => setSCols(e.target.value)} /><label>行数</label><input className="jinp" value={sRows} onChange={e => setSRows(e.target.value)} /></div></div></div>
        <div className="jcard"><h3>拉伸模式</h3><div className="radio-group"><label className={`jradio ${sMode === 'area' ? 'active' : ''}`} onClick={() => setSMode('area')}>面积不变</label><label className={`jradio ${sMode === 'keep_width' ? 'active' : ''}`} onClick={() => setSMode('keep_width')}>保持宽度</label><label className={`jradio ${sMode === 'keep_height' ? 'active' : ''}`} onClick={() => setSMode('keep_height')}>保持高度</label></div></div>
        <div className="jcard run-card"><h3>输出与运行</h3><div className="jrow"><input className="jinp flex-1" value={sOutput} onChange={e => setSOutput(e.target.value)} placeholder="输出路径" /><button className="jbtn" onClick={() => chooseSaveFile(setSOutput, '转换结果.png')}>选择输出路径</button></div><div className="jrow action-row action-row-prominent"><button className="jbtn jbtn-primary jbtn-run" onClick={doStretch}>开始转换</button></div>{sResult && <textarea className="jlog" readOnly value={sResult} rows={3} />}</div>
      </div>}

      {activeTab === 'gaps' && <div className="jigsaw-body">
        <div className="jigsaw-grid-2col"><div className="jcard"><h3>生成打乱拼图</h3><div className="jrow"><input className="jinp flex-1" value={gSrc} onChange={e => setGSrc(e.target.value)} placeholder="原图路径" /><button className="jbtn" onClick={() => chooseInputFile(setGSrc, setGLog)}>选择</button></div><div className="jrow action-row"><button className="jbtn jbtn-success" onClick={doAutoConfig} disabled={!gSrc || gRunning}>智能适配</button><button className="jbtn jbtn-primary jbtn-run" onClick={doGapsCreate} disabled={!gSrc || gRunning}>生成拼图</button>{gTask === 'create' && <button className="jbtn jbtn-danger" onClick={cancelGapsTask}>取消</button>}</div>{gAutoConfig?.found && <div className="jmeta">推荐碎片 {gAutoConfig.piece_size}px，网格 {gAutoConfig.cols}x{gAutoConfig.rows}</div>}</div><div className="jcard"><h3>还原拼图</h3><div className="jrow"><input className="jinp flex-1" value={gPuzzle} onChange={e => setGPuzzle(e.target.value)} placeholder="拼图路径" /><button className="jbtn" onClick={() => chooseInputFile(setGPuzzle, setGLog)}>选择</button></div><div className="jrow"><input className="jinp flex-1" value={gOutput} onChange={e => setGOutput(e.target.value)} placeholder="输出路径" /><button className="jbtn" onClick={() => chooseSaveFile(setGOutput, '还原结果.png')}>另存为</button></div><div className="jrow action-row"><button className="jbtn jbtn-primary jbtn-run" onClick={doGapsSolve} disabled={!gPuzzle || gRunning}>开始还原</button>{gTask === 'solve' && <button className="jbtn jbtn-danger" onClick={cancelGapsTask}>取消</button>}</div></div></div>
        <div className="jcard"><h3>参数设置</h3><div className="param-row"><div><label>碎片边长</label><input className="jinp" value={gSize} onChange={e => setGSize(e.target.value)} /></div><div><label>进化代数</label><input className="jinp" value={gGen} onChange={e => setGGen(e.target.value)} /></div><div><label>种群大小</label><input className="jinp" value={gPop} onChange={e => setGPop(e.target.value)} /></div></div></div>
        <div className="jcard"><h3>命令投影</h3><textarea className="jlog jigsaw-cmd-projection" readOnly value={gCommand} rows={3} placeholder="运行命令会显示在这里..." /></div>
        <div className="jcard"><h3>实时日志</h3><textarea className="jlog log-tall jigsaw-realtime-log" readOnly value={gLog} rows={8} placeholder="实时日志会显示在这里..." /></div>
        {gPreview && <div className="jcard"><h3>结果预览</h3><img className="jpreview-img" src={gPreviewUrl} alt="拼图结果预览" /><p className="jmeta">{gPreview}</p></div>}
      </div>}

      {showHelp && (
        <div className="dialog-overlay" onClick={() => setShowHelp(false)}>
          <div className="dialog-content vol-help-dialog" onClick={e => e.stopPropagation()}>
            <div className="vol-help-header">
              <h2>使用教程</h2>
              <button className="dialog-close" onClick={() => setShowHelp(false)}>关闭</button>
            </div>
            <ol className="vol-help-list">
              <li>智能拼图可以直接选择散装矩形碎块所在的文件夹。自动识别行列或匹配相邻边缘，拼好的图片保存为 PNG。</li>
              <li>使用“拼接”可把一个文件夹里的图片批量排成大图。先选择源文件夹，刷新列表确认数量，再设置列数、单格尺寸、间距、背景色和排序方式。</li>
              <li>列数填 0 会自动估算接近方形的排版；如果题目截图需要固定行列，请手动输入列数，并根据预览里的画布尺寸调整单格宽高。</li>
              <li>正方形转换用于把图片按指定列数和行数拉伸到规则网格。面积不变适合普通网格题，保持宽度或保持高度适合题目已经给定一边尺寸的情况。</li>
              <li>拼图排序分为生成打乱拼图和还原拼图。先选择原图后可点“智能适配”估算碎片边长、网格和迭代参数，再生成测试拼图或对已有拼图开始还原。</li>
              <li>还原拼图时，碎片边长必须和拼图实际碎片大小一致；代数和种群越大越慢，但对复杂图像通常更稳。</li>
              <li>命令投影会显示实际运行的拼图命令；运行日志会显示进度和错误，长时间还原时可以取消任务。</li>
            </ol>
            <h3>操作流程</h3>
            <ul className="vol-help-list">
              <li>批量截图合并：选择文件夹 → 刷新列表 → 保持 LSB/隐写保真模式 → 另存为 PNG → 开始拼接。</li>
              <li>网格比例修正：选择图片 → 输入列数和行数 → 选择拉伸模式 → 开始转换。</li>
              <li>拼图还原：选择拼图 → 填碎片边长 → 设置代数和种群 → 开始还原 → 查看结果预览。</li>
            </ul>
          </div>
        </div>
      )}
    </div>
  )
}
