import { API_BASE } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { useEffect, useMemo, useState } from 'react'

interface Props {
  onBack: () => void
}

type Direction = 'en2zh' | 'zh2en'

type TranslateStatus = {
  available: boolean
  bundled: boolean
  ready: boolean
  model: {
    name: string
    file: string
    size: number
    path: string
  }
  engine: string
  message: string
  error?: string | null
}


const EXAMPLES: { label: string; direction: Direction; text: string }[] = [
  { label: '问候', direction: 'en2zh', text: 'Good morning. How are you today?' },
  { label: '技术', direction: 'zh2en', text: '这个工具可以在完全离线的环境下完成翻译。' },
  { label: '取证', direction: 'en2zh', text: 'Volatility is a memory forensics framework.' },
  { label: '字段', direction: 'en2zh', text: 'kLastAppTerminatedDate' },
]

function formatSize(bytes: number) {
  if (!bytes) return '未内置'
  const mb = bytes / 1024 / 1024
  return `${mb.toFixed(mb >= 100 ? 0 : 1)} MB`
}

function isPlistXml(value: string) {
  if (!value.trimStart().startsWith('<')) return false
  const document = new DOMParser().parseFromString(value, 'application/xml')
  return document.documentElement.tagName === 'plist' && !document.querySelector('parsererror')
}

export default function OfflineTranslator({ onBack }: Props) {
  const [direction, setDirection] = useState<Direction>('en2zh')
  const [text, setText] = useState('')
  const [result, setResult] = useState('')
  const [exportPath, setExportPath] = useState('')
  const [exporting, setExporting] = useState(false)
  const [busy, setBusy] = useState(false)
  const [statusMessage, setStatusMessage] = useState('正在检查离线模型...')
  const [error, setError] = useState('')
  const [status, setStatus] = useState<TranslateStatus | null>(null)
  const isPlistResult = useMemo(() => isPlistXml(result), [result])

  useEffect(() => {
    let cancelled = false
    fetch(`${API_BASE}/api/toolbox/translate/status`)
      .then(response => response.json())
      .then((payload: TranslateStatus) => {
        if (cancelled) return
        setStatus(payload)
        setStatusMessage(payload.message || '')
      })
      .catch(() => {
        if (cancelled) return
        setStatusMessage('无法连接本地翻译服务')
      })
    return () => {
      cancelled = true
    }
  }, [])

  async function runTranslate() {
    const source = text.trim()
    if (!source || busy || exporting) return
    setBusy(true)
    setResult('')
    setExportPath('')
    setError('')
    setStatusMessage(direction === 'en2zh' ? '正在翻译为中文...' : '正在翻译为英文...')
    try {
      const response = await fetch(`${API_BASE}/api/toolbox/translate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: source, direction }),
      })
      const payload = await response.json().catch(() => null)
      if (!response.ok) {
        const detail = payload?.detail
        if (typeof detail === 'string') throw new Error(detail)
        if (Array.isArray(detail)) throw new Error(detail.map(item => item.msg || JSON.stringify(item)).join('；'))
        throw new Error(`翻译失败（${response.status}）`)
      }
      const translated = (payload?.text as string) || ''
      setResult(translated)
      setStatusMessage(isPlistXml(translated) ? '翻译完成，原字段和值已保留，中文说明已添加为注释' : '翻译完成')
      const statusResponse = await fetch(`${API_BASE}/api/toolbox/translate/status`)
      const nextStatus = await statusResponse.json()
      setStatus(nextStatus)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught))
      setStatusMessage('翻译失败')
      try {
        const statusResponse = await fetch(`${API_BASE}/api/toolbox/translate/status`)
        if (statusResponse.ok) setStatus(await statusResponse.json())
      } catch {
        // Keep the original translation failure when the status request fails.
      }
    } finally {
      setBusy(false)
    }
  }

  async function copyResult() {
    if (!result) return
    await navigator.clipboard.writeText(result)
    setStatusMessage('已复制到剪贴板')
  }

  async function exportPlist() {
    if (!isPlistResult || exporting || busy) return
    setExporting(true)
    setError('')
    try {
      const response = await fetch(`${API_BASE}/api/toolbox/translate/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: result }),
      })
      const payload = await response.json().catch(() => null)
      if (!response.ok) throw new Error(typeof payload?.detail === 'string' ? payload.detail : `导出失败（${response.status}）`)
      if (typeof payload?.output !== 'string' || !payload.output) throw new Error('导出服务未返回输出路径')
      setExportPath(payload.output)
      setStatusMessage('已导出中文注释版 plist')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught))
      setStatusMessage('导出失败')
    } finally {
      setExporting(false)
    }
  }

  function sendBack() {
    if (!result) return
    setDirection(direction === 'en2zh' ? 'zh2en' : 'en2zh')
    setText(result)
    setResult('')
    setExportPath('')
    setError('')
    setStatusMessage('')
  }

  function clearAll() {
    setText('')
    setResult('')
    setExportPath('')
    setError('')
    setStatusMessage('')
  }

  function applyExample(example: (typeof EXAMPLES)[number]) {
    setDirection(example.direction)
    setText(example.text)
    setResult('')
    setExportPath('')
    setError('')
    setStatusMessage('')
  }

  return (
    <div className="jigsaw-page coord-page">
      <WorkspaceHeader legacy={() => <div className="jigsaw-header coord-header">
        <button className="back-btn" onClick={onBack}>返回工具箱</button>
        <div>
          <h2>中英翻译</h2>
          <p>Hy-MT2 1.8B 离线翻译</p>
        </div>
        <span className="zw-local-badge">纯本地处理</span>
      </div>} />

      <div className="coord-grid">
        <section className="jcard coord-input-panel">
          <div className="coord-panel-title">
            <div><span className="zw-step">IN</span><h3>原文</h3></div>
            <span>{direction === 'en2zh' ? 'EN → ZH' : 'ZH → EN'}</span>
          </div>
          <div className="coord-system-tabs" role="group" aria-label="翻译方向">
            <button className={direction === 'en2zh' ? 'active' : ''} type="button" onClick={() => setDirection('en2zh')}>英译中</button>
            <button className={direction === 'zh2en' ? 'active' : ''} type="button" onClick={() => setDirection('zh2en')}>中译英</button>
          </div>
          <label className="coord-field">
            <span>待翻译文本</span>
            <textarea
              className="tr-textarea"
              value={text}
              onChange={event => setText(event.target.value)}
              placeholder="输入英文、字段名，或粘贴完整 XML plist 文档"
            />
          </label>
          <p>英译中支持完整 XML plist：自动给字段添加中文注释，保留原字段名、原值及编码数据。普通文本最多 8000 字，plist 最多 200 万字。</p>
          <div className="coord-example-row">
            {EXAMPLES.map(example => (
              <button key={example.label} className="jbtn" type="button" onClick={() => applyExample(example)}>
                {example.label}
              </button>
            ))}
          </div>
          <div className="coord-actions">
            <button className="jbtn jbtn-run" type="button" onClick={runTranslate} disabled={!text.trim() || busy || exporting}>
              {busy ? '翻译中...' : '翻译'}
            </button>
            <button className="jbtn" type="button" onClick={clearAll} disabled={busy || exporting}>清空</button>
          </div>
        </section>

        <section className="jcard coord-result-panel">
          <div className="coord-panel-title">
            <div><span className="zw-step">OUT</span><h3>译文</h3></div>
            <div className="coord-actions">
              <button className="jbtn" type="button" onClick={sendBack} disabled={!result || isPlistResult}>回译</button>
              <button className="jbtn" type="button" onClick={copyResult} disabled={!result}>复制</button>
              {isPlistResult && <button className="jbtn" type="button" onClick={exportPlist} disabled={busy || exporting}>{exporting ? '导出中...' : '导出 plist'}</button>}
            </div>
          </div>
          <div className={`coord-status${error ? ' tr-error' : ''}`}>{error || statusMessage || '等待翻译'}</div>
          {exportPath && <label className="coord-field"><span>输出路径</span><input readOnly value={exportPath} /></label>}
          <label className="coord-field tr-result-field">
            <span>翻译结果</span>
            <textarea className="tr-textarea tr-result-text" readOnly value={result} placeholder="翻译结果会显示在这里" />
          </label>
        </section>
      </div>

      <section className="jcard coord-data-panel">
        <div className="coord-panel-title">
          <div><span className="zw-step">DB</span><h3>离线模型</h3></div>
          <span>{status?.bundled && status?.error ? '已内置，加载失败' : status?.ready ? '已加载' : status?.bundled ? '已内置' : '未找到'}</span>
        </div>
        <div className="coord-data-grid tr-model-grid">
          <div>
            <span>{status?.model.name || 'Hy-MT2-1.8B Q4_K_M'}</span>
            <strong>{formatSize(status?.model.size || 0)}</strong>
          </div>
          <div>
            <span>运行方式</span>
            <strong>完全离线</strong>
          </div>
          <div>
            <span>引擎</span>
            <strong>{status?.engine || 'llama.cpp'}</strong>
          </div>
        </div>
        {status?.model.path && <label className="coord-field"><span>模型路径</span><input readOnly value={status.model.path} /></label>}
      </section>
    </div>
  )
}
