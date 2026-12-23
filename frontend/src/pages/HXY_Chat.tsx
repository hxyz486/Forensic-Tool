import { API_BASE } from '../localApi'
import { WorkspaceHeader } from '../WorkspaceHeader'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'


type ChatMode = 'group' | 'single'

interface ChatStatus {
  label: string
  port: number
  url: string
  available: boolean
  running: boolean
  owned: boolean
  external: boolean
  message?: string
}

interface LanIpInfo {
  ip: string
  prefix_length?: number | null
  interface_alias?: string
  interface_description?: string
  interface_index?: number | null
  adapter_status?: string
  gateway?: string
  category?: 'lan' | 'mesh' | 'virtual' | 'bad' | 'public' | 'loopback' | 'other'
  score?: number
  tags?: string[]
  reason?: string
  recommended?: boolean
}

interface Props {
  onBack: () => void
  mode: ChatMode
  desktopTheme?: 'light' | 'dark'
}

type IpFilter = 'all' | 'recommended' | 'lan' | 'mesh' | 'virtual' | 'bad'

export default function HXYChatWorkbench({ onBack, mode, desktopTheme }: Props) {
  const firstTheme = useRef(desktopTheme)
  const chatFrame = useRef<HTMLIFrameElement>(null)
  const [status, setStatus] = useState<ChatStatus | null>(null)
  const [log, setLog] = useState('正在启动聊天服务...')
  const [frameKey, setFrameKey] = useState(0)
  const [showGuide, setShowGuide] = useState(false)
  const [lanIps, setLanIps] = useState<string[]>([])
  const [lanIpItems, setLanIpItems] = useState<LanIpInfo[]>([])
  const [ipFilter, setIpFilter] = useState<IpFilter>('recommended')
  const [showIpDialog, setShowIpDialog] = useState(false)
  const [ipLookupStatus, setIpLookupStatus] = useState('尚未查询本机地址')
  const [ipLookupLoading, setIpLookupLoading] = useState(false)

  useEffect(() => {
    if (!showGuide) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setShowGuide(false)
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [showGuide])

  const meta = useMemo(() => {
    if (mode === 'group') {
      return {
        title: '群聊',
        subtitle: '内置 WebSocket 群聊服务，可在局域网内多人实时交流。',
        clientPath: '/hxy-chat/group',
        startPath: '/api/hxy-chat/group/start',
        stopPath: '/api/hxy-chat/group/stop',
        hint: '服务端口：8765 | WebSocket：ws://127.0.0.1:8765/ws',
      }
    }
    return {
      title: '单聊',
      subtitle: '内置 WebRTC 单聊工具，通过本地信令服务建立点对点会话。',
      clientPath: '/hxy-chat/single',
      startPath: '/api/hxy-chat/single/start',
      stopPath: '/api/hxy-chat/single/stop',
      hint: '服务端口：8766 | 信令地址：ws://127.0.0.1:8766/signal',
    }
  }, [mode])

  const startService = async () => {
    setLog('正在启动聊天服务...')
    try {
      const res = await fetch(`${API_BASE}${meta.startPath}`, { method: 'POST' })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || '启动失败')
      setStatus(data)
      setLog(data.message || '服务已启动')
      setFrameKey(prev => prev + 1)
    } catch (err) {
      setLog(err instanceof Error ? err.message : '启动失败')
    }
  }

  const stopService = async () => {
    try {
      const res = await fetch(`${API_BASE}${meta.stopPath}`, { method: 'POST' })
      const data = await res.json()
      setStatus(data)
      setLog(data.message || (data.running ? '服务仍在运行，请查看是否被外部程序占用端口。' : '服务已停止'))
    } catch (err) {
      setLog(err instanceof Error ? err.message : '停止失败')
    }
  }

  const loadLanIps = async (openDialog = false) => {
    if (openDialog) setShowIpDialog(true)
    setIpLookupLoading(true)
    setIpLookupStatus('查询中：正在读取本机网卡和局域网地址...')
    try {
      const res = await fetch(`${API_BASE}/api/hxy-chat/lan-ips`)
      if (!res.ok) {
        const text = await res.text()
        throw new Error(text || `接口返回 ${res.status}`)
      }
      const data = await res.json()
      const ips = Array.isArray(data.ips) ? data.ips : []
      const items = Array.isArray(data.items) ? data.items : []
      setLanIps(ips)
      setLanIpItems(items)
      if (ips.length) {
        const best = items.find((item: LanIpInfo) => item.recommended) || items[0]
        setIpLookupStatus(`查询完成：检测到 ${ips.length} 个地址${best?.ip ? `，推荐使用 ${best.ip}` : ''}`)
        setLog(`查询完成：检测到 ${ips.length} 个本机地址`)
      } else {
        setIpLookupStatus('查询完成：未检测到可用局域网 IP，请确认已连接网络。')
        setLog('未检测到局域网 IP，请确认已连接网络。')
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : '未知错误'
      setIpLookupStatus(`查询失败：${message}`)
      setLog(`查询本机局域网 IP 失败：${message}`)
    } finally {
      setIpLookupLoading(false)
    }
  }

  const handleBack = () => {
    onBack()
  }

  useEffect(() => {
    startService()
    loadLanIps()
  }, [meta.startPath])

  const clientUrl = `${API_BASE}${meta.clientPath}${firstTheme.current ? `?desktop_theme=${firstTheme.current}` : ''}`
  const styleChat = useCallback(() => {
    if (desktopTheme) chatFrame.current?.contentWindow?.postMessage({ type: 'hxy-theme', theme: desktopTheme }, new URL(clientUrl).origin)
  }, [clientUrl, desktopTheme])
  useEffect(styleChat, [styleChat])
  const filteredLanIpItems = useMemo(() => {
    if (ipFilter === 'all') return lanIpItems
    if (ipFilter === 'recommended') return lanIpItems.filter(item => item.recommended)
    if (ipFilter === 'bad') return lanIpItems.filter(item => item.category === 'bad' || item.category === 'loopback')
    return lanIpItems.filter(item => item.category === ipFilter)
  }, [ipFilter, lanIpItems])
  const preferredIp = lanIpItems.find(item => item.recommended) || lanIpItems[0]

  const copyIp = async (ip: string) => {
    try {
      await navigator.clipboard.writeText(ip)
      setLog(`已复制 IP：${ip}`)
    } catch {
      setLog(`请手动复制 IP：${ip}`)
    }
  }

  return (
    <div className="jpage">
      <WorkspaceHeader actions={<div className="jactions">
          <button className="jbtn secondary" onClick={() => setShowGuide(true)}>使用教程</button>
          <button className="jbtn secondary" onClick={() => loadLanIps(true)} disabled={ipLookupLoading}>
            {ipLookupLoading ? '查询中...' : '查询本机局域网 IP'}
          </button>
          <button className="jbtn secondary" onClick={startService}>重启服务</button>
          <button className="jbtn danger" onClick={stopService}>停止服务</button>
          <button className="jbtn secondary" onClick={() => setFrameKey(prev => prev + 1)}>刷新页面</button>
      </div>} legacy={actions => <>
        <button className="back-btn" onClick={handleBack}>返回</button>
        <div className="jhero"><div><h1>{meta.title}</h1><p>{meta.subtitle}</p></div>{actions}</div>
      </>} />

      <section className="jcard hxy-chat-status">
        <div>
          <h2>当前状态</h2>
          <p>{status?.running ? '服务运行中' : '服务未运行'}{status?.external ? '（检测到外部进程占用端口）' : ''}</p>
        </div>
        <div>
          <span>{meta.hint}</span>
          <span>页面：{clientUrl}</span>
          <span>推荐连接 IP：{preferredIp ? `${preferredIp.ip}（${preferredIp.interface_alias || '未知网卡'}）` : '未检测到'}</span>
          <span>检测到地址：{lanIps.length ? `${lanIps.length} 个` : '0 个'}</span>
          <span>查询状态：{ipLookupStatus}</span>
        </div>
        <pre>{log}</pre>
      </section>

      {showIpDialog ? (
        <div className="dialog-overlay" onClick={() => setShowIpDialog(false)}>
          <div className="dialog-content hxy-ip-dialog" onClick={e => e.stopPropagation()}>
            <div className="hxy-ip-panel-head">
              <div>
                <h2>本机地址详情</h2>
                <p>{ipLookupStatus}</p>
              </div>
              <div className="hxy-ip-filters">
                {[
                  ['recommended', '推荐'],
                  ['lan', '局域网'],
                  ['mesh', '虚拟组网'],
                  ['virtual', '虚拟网卡'],
                  ['bad', '不推荐'],
                  ['all', '全部'],
                ].map(([value, label]) => (
                  <button
                    key={value}
                    className={ipFilter === value ? 'active' : ''}
                    onClick={() => setIpFilter(value as IpFilter)}
                    type="button"
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            {ipLookupLoading ? (
              <div className="hxy-ip-loading">查询中，请稍候...</div>
            ) : filteredLanIpItems.length ? (
              <div className="hxy-ip-list">
                {filteredLanIpItems.map(item => (
                  <article className={item.recommended ? 'hxy-ip-row recommended' : 'hxy-ip-row'} key={`${item.ip}-${item.interface_index ?? item.interface_alias}`}>
                    <div>
                      <div className="hxy-ip-main">
                        <code>{item.ip}{item.prefix_length ? `/${item.prefix_length}` : ''}</code>
                        {item.recommended ? <span className="hxy-ip-badge good">推荐</span> : null}
                        {(item.tags || []).map(tag => <span className="hxy-ip-badge" key={tag}>{tag}</span>)}
                      </div>
                      <p>{item.reason}</p>
                      <small>
                        网卡：{item.interface_alias || '未知'} ｜ 描述：{item.interface_description || '无'} ｜ 状态：{item.adapter_status || '未知'} ｜ 网关：{item.gateway || '无'}
                      </small>
                    </div>
                    <button className="jbtn secondary" type="button" onClick={() => copyIp(item.ip)}>复制</button>
                  </article>
                ))}
              </div>
            ) : (
              <p className="hxy-ip-empty">当前筛选下没有可显示的地址。</p>
            )}
            <div className="shortcut-dialog-actions">
              <button className="jbtn secondary" type="button" onClick={() => loadLanIps(false)} disabled={ipLookupLoading}>
                {ipLookupLoading ? '查询中...' : '重新查询'}
              </button>
              <button className="dialog-close" type="button" onClick={() => setShowIpDialog(false)}>关闭</button>
            </div>
          </div>
        </div>
      ) : null}

      {showGuide ? (
        <div className="dialog-overlay" onClick={() => setShowGuide(false)}>
          <div className="dialog-content hxy-chat-guide-dialog" onClick={event => event.stopPropagation()}>
            <div className="vol-help-header">
              <h2>使用教程</h2>
              <button className="dialog-close" onClick={() => setShowGuide(false)}>关闭</button>
            </div>
            <div className="hxy-chat-guide">
          {mode === 'group' ? (
            <div className="hxy-chat-guide-grid">
              <article>
                <h3>操作流程：开一个群聊</h3>
                <ol>
                  <li>打开“群聊”任务卡后，软件会自动开启群聊服务。</li>
                  <li>在聊天页面的“连接配置”里填写你的昵称。</li>
                  <li>服务器地址填本页“本机地址详情”里标记为“推荐”的 IP，端口填 `8765`。</li>
                  <li>点击“连接”，进入“聊天室”后就可以发送消息。</li>
                </ol>
              </article>
              <article>
                <h3>让其他用户加入</h3>
                <ol>
                  <li>群主电脑保持软件打开；返回工具列表不会停止服务，点击“停止服务”才会结束群聊。</li>
                  <li>点击上方“查询本机局域网 IP”，把标记为“推荐”的 IP 发给其他用户。</li>
                  <li>其他用户打开同一个群聊页面，把服务器地址改成群主电脑推荐的 IP。</li>
                  <li>其他用户端口仍填 `8765`，输入昵称后点击“连接”。</li>
                </ol>
              </article>
              <article>
                <h3>注意事项</h3>
                <ul>
                  <li>点击左上角“返回”不会停止当前群聊服务；需要结束时点击“停止服务”。</li>
                  <li>`169.254.x.x` 通常不要选；虚拟网卡地址只有确定双方在同一虚拟网络时使用。</li>
                  <li>连接失败时先点上方“重启服务”，再点聊天页面里的“连接”。</li>
                  <li>局域网加入失败时，检查 Windows 防火墙是否放行 `8765` 端口。</li>
                </ul>
              </article>
            </div>
          ) : (
            <div className="hxy-chat-guide-grid">
              <article>
                <h3>操作流程：作为主机创建房间</h3>
                <ol>
                  <li>打开“单聊”任务卡后，软件会自动开启信令服务。</li>
                  <li>在“连接配置”里填写昵称。</li>
                  <li>服务器地址填本页“本机地址详情”里标记为“推荐”的 IP，端口填 `8766`。</li>
                  <li>点击“连接”，再点击“创建房间”。</li>
                  <li>把生成的房间号发给对方。</li>
                </ol>
              </article>
              <article>
                <h3>加入对方房间</h3>
                <ol>
                  <li>先确认对方已经创建房间，并把房间号发给你。</li>
                  <li>服务器地址填对方电脑“本机地址详情”里标记为“推荐”的 IP。</li>
                  <li>端口填 `8766`，点击“连接”。</li>
                  <li>输入房间号，点击“加入”，连接成功后即可单聊。</li>
                </ol>
              </article>
              <article>
                <h3>注意事项</h3>
                <ul>
                  <li>点击左上角“返回”不会停止当前单聊服务；需要结束时点击“停止服务”。</li>
                  <li>`169.254.x.x` 通常不要选；虚拟网卡地址只有确定双方在同一虚拟网络时使用。</li>
                  <li>单聊房间只适合两个人，第三个人不能加入同一房间。</li>
                  <li>局域网加入失败时，检查 Windows 防火墙是否放行 `8766` 端口。</li>
                  <li>跨公网直连可能受 NAT 影响，局域网使用最稳定。</li>
                </ul>
              </article>
            </div>
          )}
            </div>
          </div>
        </div>
      ) : null}

      <section className="jcard hxy-chat-frame-card">
        <iframe
          key={frameKey}
          ref={chatFrame}
          className="hxy-chat-frame"
          src={clientUrl}
          title={meta.title}
          allow={desktopTheme ? 'clipboard-write' : undefined}
          onLoad={styleChat}
        />
      </section>
    </div>
  )
}
