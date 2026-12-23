import { API_BASE, waitForNativeApi } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { useCallback, useEffect, useState } from 'react'



interface Props { onBack: () => void }
interface TaskResult {
  task_id: string
  status: string
  command: string
  log: string
  returncode: number | null
  output?: string
}
interface MountedEntry {
  image_path?: string
  mounted_source_path?: string
  device_path?: string
  strategy?: string
  provider?: string
  read_only?: boolean
  staged?: boolean
  drive_letter?: string
  volumes?: Array<{
    DriveLetter?: string | null
    PartitionNumber?: number | null
    Size?: number | null
    Type?: string | null
    VolumeLabel?: string | null
    FileSystem?: string | null
  }>
}
interface AimStatus {
  available: boolean
  admin?: boolean
  adapter_ready?: boolean
  message?: string
  mounted?: MountedEntry[]
}

function parseJsonError(data: unknown) {
  if (data && typeof data === 'object' && 'detail' in data) return String((data as any).detail)
  if (data && typeof data === 'object' && 'message' in data) return String((data as any).message)
  return JSON.stringify(data)
}

function isDone(status: string) {
  return ['completed', 'failed', 'timeout', 'cancelled'].includes(status)
}

function fmtSize(size?: number | null) {
  if (!size || size <= 0) return ''
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = size
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1 }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`
}


export default function AIMImageMount({ onBack }: Props) {
  const [imagePath, setImagePath] = useState('')
  const [readOnly, setReadOnly] = useState(true)
  const [fakeSignature, setFakeSignature] = useState(true)
  const [stageToLocal, setStageToLocal] = useState(false)
  const [available, setAvailable] = useState(false)
  const [isAdmin, setIsAdmin] = useState(false)
  const [adapterReady, setAdapterReady] = useState(false)
  const [statusMessage, setStatusMessage] = useState('正在检测 AIM...')
  const [mounted, setMounted] = useState<MountedEntry[]>([])
  const [command, setCommand] = useState('')
  const [log, setLog] = useState('')
  const [running, setRunning] = useState(false)
  const [showHelp, setShowHelp] = useState(false)

  useEffect(() => {
    if (!showHelp) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setShowHelp(false)
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [showHelp])

  const refreshStatus = useCallback(async () => {
    try {
      const statusRes = await fetch(`${API_BASE}/api/disk/aim/status`)
      const status: AimStatus = await statusRes.json()
      setAvailable(Boolean(status.available))
      setIsAdmin(Boolean(status.admin))
      setAdapterReady(Boolean(status.adapter_ready))
      setStatusMessage(status.message || '状态未知')
      setMounted(status.mounted || [])
    } catch (e: any) {
      setAvailable(false)
      setStatusMessage(`检测失败：${e.message}`)
    }
  }, [])

  useEffect(() => { refreshStatus() }, [refreshStatus])

  const chooseImage = async () => {
    const api = await waitForNativeApi()
    const picked = api?.choose_file ? await api.choose_file('disk') : ''
    if (picked) {
      const pickedPath = String(picked)
      setImagePath(pickedPath)
      setStageToLocal(/^[zZ]:\\/.test(pickedPath))
    } else {
      setLog('没有选择文件，也可以手动输入完整镜像路径。')
    }
  }

  const chooseAim = async () => {
    try {
      const picked = await (await waitForNativeApi())?.choose_any_file?.()
      if (!picked) return
      const response = await fetch(`${API_BASE}/api/config`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ aim_cli_path: picked }),
      })
      if (!response.ok) throw new Error('请选择已安装的 aim_cli.exe')
      await refreshStatus()
    } catch (error) { setStatusMessage(error instanceof Error ? error.message : '无法保存 AIM 路径') }
  }

  const pollTask = async (task: TaskResult) => {
    setCommand(task.command || '')
    setLog(task.log || `任务已排队：${task.task_id}`)
    if (!task.task_id || isDone(task.status)) {
      await refreshStatus()
      return task
    }
    let current = task
    while (!isDone(current.status)) {
      await new Promise(resolve => window.setTimeout(resolve, 1000))
      const poll = await fetch(`${API_BASE}/api/tasks/${current.task_id}`)
      const next = await poll.json()
      if (!poll.ok) throw new Error(parseJsonError(next))
      current = next
      setCommand(current.command || '')
      setLog(current.log || `任务状态：${current.status}`)
    }
    setCommand(current.command || '')
    setLog(current.log || `任务结束：${current.status}`)
    await refreshStatus()
    return current
  }

  const mountImage = async () => {
    if (!imagePath.trim()) { setLog('请先选择镜像文件。'); return }
    setRunning(true)
    setCommand('')
    setLog(stageToLocal ? 'AIM 挂载任务启动中，将先复制到本地临时目录...' : 'AIM 挂载任务启动中...')
    try {
      const res = await fetch(`${API_BASE}/api/disk/aim/mount`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: imagePath,
          read_only: readOnly,
          fake_signature: fakeSignature,
          stage_to_local: stageToLocal,
          timeout_seconds: 7200,
        }),
      })
      const task = await res.json()
      if (!res.ok) throw new Error(parseJsonError(task))
      await pollTask(task)
    } catch (e: any) {
      setLog(`挂载失败：${e.message}`)
      await refreshStatus()
    } finally {
      setRunning(false)
    }
  }

  const dismountImage = async (entry?: MountedEntry) => {
    setRunning(true)
    setCommand('')
    setLog('AIM 卸载任务启动中...')
    try {
      const res = await fetch(`${API_BASE}/api/disk/aim/dismount`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_path: entry?.image_path || imagePath,
          device_path: entry?.device_path || '',
          strategy: 'aim',
          timeout_seconds: 300,
        }),
      })
      const task = await res.json()
      if (!res.ok) throw new Error(parseJsonError(task))
      await pollTask(task)
    } catch (e: any) {
      setLog(`卸载失败：${e.message}`)
      await refreshStatus()
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="disk-page">
      <WorkspaceHeader
        actions={<button className="jbtn vol-help-btn" onClick={() => setShowHelp(true)}>使用教程</button>}
        legacy={actions => <>
          <button className="back-btn" onClick={onBack}>返回</button>
          <div className="jigsaw-header vol-title-row"><div><h2>AIM 镜像挂载</h2><p>使用 Arsenal Image Mounter 挂载 E01、RAW、VMDK、VHDX、VDI、QCOW2 等镜像。</p></div>{actions}</div>
        </>}
      />

      <div className="jigsaw-body disk-grid">
        <div className="jcard">
          <h3>参数区</h3>
          <p className={`jmeta ${available && isAdmin && adapterReady ? 'ok-text' : 'danger-text'}`}>{statusMessage}</p>
          <div className="disk-status-strip">
            <span className={available ? 'ok-text' : 'danger-text'}>AIM 程序：{available ? '已检测到' : '未检测到'}</span>
            <span className={isAdmin ? 'ok-text' : 'danger-text'}>管理员权限：{isAdmin ? '是' : '否'}</span>
            <span className={adapterReady ? 'ok-text' : 'danger-text'}>AIM 驱动/适配器：{adapterReady ? '已检测到' : '未检测到'}</span>
          </div>
          <div className="jrow"><button className="jbtn" type="button" disabled={running} onClick={chooseAim}>选择 AIM CLI</button></div>
          <div className="jrow">
            <input className="jinp flex-1" value={imagePath} onChange={e => {
              const next = e.target.value
              setImagePath(next)
              setStageToLocal(/^[zZ]:\\/.test(next))
            }} placeholder="镜像路径，例如 E:\cases\disk.E01" />
            <button className="jbtn" onClick={chooseImage}>选择镜像</button>
          </div>
          <div className="param-row">
            <div>
              <label>写入模式</label>
              <select className="jselect" value={readOnly ? 'readonly' : 'writable'} onChange={e => setReadOnly(e.target.value === 'readonly')}>
                <option value="readonly">只读挂载</option>
                <option value="writable">读写挂载</option>
              </select>
            </div>
            <div className="disk-auto-note">
              <label>AIM 自动处理</label>
              <p>镜像格式和盘符由 AIM 自动识别、自动分配。</p>
            </div>
          </div>
          <label className="vol-check">
            <input type="checkbox" checked={fakeSignature} onChange={e => setFakeSignature(e.target.checked)} />
            <span>启用随机磁盘签名，减少签名冲突导致无法上线的问题</span>
          </label>
          <label className="vol-check">
            <input type="checkbox" checked={stageToLocal} onChange={e => setStageToLocal(e.target.checked)} />
            <span>VC/加密容器/网络盘兼容模式：先复制到本地临时目录，再交给 AIM 挂载</span>
          </label>
          <div className="jrow action-row">
            <button className="jbtn jbtn-primary jbtn-run" onClick={mountImage} disabled={!available || !isAdmin || running}>启动挂载</button>
            <button className="jbtn jbtn-danger" onClick={() => dismountImage()} disabled={!available || running}>卸载当前/最近设备</button>
            <button className="jbtn" onClick={refreshStatus} disabled={running}>刷新状态</button>
          </div>
        </div>

        <div className="jcard">
          <h3>已挂载镜像</h3>
          {mounted.length === 0 ? <p className="jmeta">暂无本软件记录的 AIM 挂载。</p> : mounted.map((entry, index) => (
            <div className="disk-mounted-card" key={`${entry.device_path || entry.image_path}-${index}`}>
              <div>
                <strong>{entry.device_path || 'AIM 设备'}</strong>
                <p>{entry.image_path || 'AIM 检测到的外部设备'}</p>
                {entry.staged && <p className="jmeta">已使用本地临时副本：{entry.mounted_source_path}</p>}
                <span>AIM 自动识别 | {entry.read_only ? '只读' : '读写'}</span>
              </div>
              <button className="jbtn jbtn-danger" onClick={() => dismountImage(entry)} disabled={running}>卸载</button>
              {(entry.volumes || []).map((vol, i) => (
                <div className="disk-volume" key={i}>
                  <b>{vol.DriveLetter || '?'}</b>
                  <span>分区 {vol.PartitionNumber || i + 1}</span>
                  <span>{vol.FileSystem || vol.Type || '未知文件系统'}</span>
                  <span>{fmtSize(vol.Size)}</span>
                </div>
              ))}
            </div>
          ))}
        </div>

        <div className="jcard"><h3>命令投影</h3><textarea className="jlog jigsaw-cmd-projection" readOnly value={command} rows={3} placeholder="AIM 命令会显示在这里..." /></div>
        <div className="jcard"><h3>实时日志</h3><textarea className="jlog log-tall jigsaw-realtime-log" readOnly value={log} rows={9} placeholder="任务日志会显示在这里..." /></div>
      </div>

      {showHelp && (
        <div className="dialog-overlay" onClick={() => setShowHelp(false)}>
          <div className="dialog-content vol-help-dialog" onClick={e => e.stopPropagation()}>
            <div className="vol-help-header">
              <h2>使用教程</h2>
              <button className="dialog-close" onClick={() => setShowHelp(false)}>关闭</button>
            </div>
            <div className="vol-help-grid">
              <div className="vol-help-card"><h3>操作流程</h3><ol><li>选择 E01、RAW、VMDK、VHDX、VDI、QCOW2 等镜像。</li><li>默认只读挂载，镜像格式和盘符交给 AIM 自动处理。</li><li>点击“启动挂载”，查看命令投影和实时日志。</li><li>分析结束后点击“卸载”。</li></ol></div>
              <div className="vol-help-card"><h3>VC/虚拟盘路径</h3><p>如果镜像位于 VeraCrypt、网络盘或其他虚拟盘中，请启用兼容模式。软件会先把镜像复制到 `runtime/aim_staging`，再让 AIM 挂载本地副本，避免 AIM 驱动无法访问虚拟盘路径。</p></div>
              <div className="vol-help-card"><h3>AIM 程序</h3><p>从 Arsenal Recon 官方渠道安装或解压 AIM，在本页选择其中的 aim_cli.exe。</p></div>
              <div className="vol-help-card"><h3>权限要求</h3><p>AIM 挂载真实磁盘设备通常需要管理员权限。如果日志提示驱动、权限或服务失败，请用管理员身份启动本软件。</p></div>
              <div className="vol-help-card"><h3>自动识别</h3><p>软件不提供解析器和盘符选择，直接调用 AIM 自动判断镜像格式并分配可用盘符。</p></div>
              <div className="vol-help-card"><h3>关闭清理</h3><p>软件关闭或调用系统清理接口时，会尝试卸载本软件记录的 AIM 挂载，减少盘符长期占用。</p></div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
