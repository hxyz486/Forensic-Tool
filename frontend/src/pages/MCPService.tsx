import { API_BASE } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { useEffect, useMemo, useState } from 'react'


interface MCPServiceProps {
  onBack: () => void
}

interface MCPConfigPayload {
  config?: Record<string, any>
  stdioConfig?: Record<string, any>
  httpConfig?: Record<string, any>
  stdioJson?: string
  httpJson?: string
  httpUrl?: string
  json?: string
  text?: string
}

export default function MCPService({ onBack }: MCPServiceProps) {
  const [payload, setPayload] = useState<MCPConfigPayload | null>(null)
  const [status, setStatus] = useState('正在生成配置')
  const [copied, setCopied] = useState('')

  const loadConfig = async () => {
    setStatus('正在生成配置')
    try {
      const res = await fetch(`${API_BASE}/api/mcp-service/config`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      setPayload(data)
      setStatus('配置已生成')
    } catch (error) {
      setStatus(`生成失败：${error instanceof Error ? error.message : String(error)}`)
    }
  }

  useEffect(() => {
    loadConfig()
  }, [])

  const server = useMemo(() => {
    const servers = payload?.stdioConfig?.mcpServers || payload?.config?.mcpServers || {}
    const first = Object.values(servers)[0]
    return (servers['hxy-mcp-service'] || first || {}) as Record<string, any>
  }, [payload])

  const httpJsonText = payload?.httpJson || (payload?.httpConfig ? JSON.stringify(payload.httpConfig, null, 2) : '')
  const stdioJsonText = payload?.stdioJson || payload?.json || (payload?.config ? JSON.stringify(payload.config, null, 2) : '')
  const guideText = payload?.text || '正在生成可复制文本...'
  const command = server.command || 'python'
  const args = Array.isArray(server.args) ? server.args.join(' ') : ''
  const baseUrl = server.env?.HXY_MCP_BASE_URL || 'http://127.0.0.1:8000'
  const httpUrl = payload?.httpUrl || `${baseUrl}/mcp`

  const copyText = async (value: string, label: string) => {
    if (!value) return
    await navigator.clipboard.writeText(value)
    setCopied(`${label}已复制`)
    window.setTimeout(() => setCopied(''), 1600)
  }

  return (
    <div className="mcp-service-page">
      <WorkspaceHeader
        actions={<button className="secondary-button" type="button" onClick={loadConfig}>刷新配置</button>}
        legacy={actions => <>
          <button className="back-btn mcp-service-back" type="button" onClick={onBack}>返回</button>
          <div className="tool-page-header mcp-service-header"><div><h1>MCP服务</h1><p>自动检测当前软件路径，生成 Codex、Cline、Claude Desktop 可直接复制的 MCP 配置。</p></div>{actions}</div>
        </>}
      />

      <section className="mcp-service-hero">
        <div className="mcp-service-card">
          <span className="mcp-service-eyebrow">当前状态</span>
          <strong>{status}</strong>
          <p>GUI 启动后会直接提供 HTTP MCP；stdio 配置继续保留给旧客户端。</p>
        </div>
        <div className="mcp-service-card">
          <span className="mcp-service-eyebrow">HTTP MCP</span>
          <strong>{httpUrl}</strong>
          <p>支持 Streamable HTTP 的客户端优先使用这个端点。</p>
        </div>
        <div className="mcp-service-card">
          <span className="mcp-service-eyebrow">stdio 兼容</span>
          <strong>{command}</strong>
          <p>{args || '--mcp-service'}</p>
        </div>
      </section>

      <section className="mcp-service-grid">
        <div className="mcp-service-panel">
          <div className="mcp-service-panel-head">
            <div>
              <h2>HTTP 配置</h2>
              <p>支持 HTTP MCP / Streamable HTTP 的客户端优先使用。</p>
            </div>
            <button type="button" onClick={() => copyText(httpJsonText, 'HTTP 配置')}>复制 JSON</button>
          </div>
          <pre className="mcp-service-code">{httpJsonText || '正在生成...'}</pre>
        </div>

        <div className="mcp-service-panel">
          <div className="mcp-service-panel-head">
            <div>
              <h2>stdio 配置</h2>
              <p>不支持 HTTP MCP 的客户端继续使用这个配置。</p>
            </div>
            <button type="button" onClick={() => copyText(stdioJsonText, 'stdio 配置')}>复制 JSON</button>
          </div>
          <pre className="mcp-service-code">{stdioJsonText || '正在生成...'}</pre>
        </div>
      </section>

      <section className="mcp-service-panel mcp-service-guide-panel">
        <div className="mcp-service-panel-head">
          <div>
            <h2>说明文本</h2>
            <p>适合直接发给使用者或复制到项目文档。</p>
          </div>
          <button type="button" onClick={() => copyText(guideText, '说明')}>复制说明</button>
        </div>
        <pre className="mcp-service-code mcp-service-guide">{guideText}</pre>
      </section>

      <section className="mcp-service-capabilities">
        <h2>可调用能力</h2>
        <div>
          {['后端健康检查', '工具箱目录读取', '全局搜索', 'AIM 镜像挂载', '后台清理'].map(item => (
            <span key={item}>{item}</span>
          ))}
        </div>
      </section>
      {copied && <div className="mcp-service-toast">{copied}</div>}
    </div>
  )
}
