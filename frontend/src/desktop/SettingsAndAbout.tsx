import { useEffect, useState } from 'react'
import { license, version } from '../../package.json'
import { API_BASE, waitForNativeApi } from '../localApi'

export type WorkspaceAppearance = { fontSize: number; background: string; opacity: number }

type Config = { font_size: number; home_background_image: string; home_background_opacity: number }
type ImageEntry = { name: string; path: string }
type Props = {
  section: 'settings' | 'about' | 'projects'
  theme: 'dark' | 'light'
  onTheme: (theme: 'dark' | 'light') => void
  onAppearance: (appearance: WorkspaceAppearance) => void
}

function asset(path: string, thumbnail = false) {
  return `${API_BASE}/api/images/${thumbnail ? 'thumbnail' : 'preview'}?path=${encodeURIComponent(path)}${thumbnail ? '&width=320&height=180' : ''}`
}

async function api(path: string, body?: unknown) {
  const response = await fetch(`${API_BASE}${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!response.ok) throw new Error('请求未能完成')
  return response.json()
}

export default function SettingsAndAbout({ section, theme, onTheme, onAppearance }: Props) {
  const [config, setConfig] = useState<Config>({ font_size: 14, home_background_image: '', home_background_opacity: 50 })
  const [draft, setDraft] = useState('')
  const [wallpapers, setWallpapers] = useState<ImageEntry[]>([])
  const [images, setImages] = useState<ImageEntry[]>([])
  const [imageIndex, setImageIndex] = useState(0)
  const [status, setStatus] = useState('')

  useEffect(() => {
    let active = true
    api('/api/config').then(value => {
      if (!active) return
      setConfig(value)
      setDraft(value.home_background_image || '')
    }).catch(() => { if (active) setStatus('读取外观设置失败') })
    api('/api/wallpapers').then(value => { if (active) setWallpapers(value.wallpapers ?? []) }).catch(() => {})
    api('/api/about/images').then(value => { if (active) setImages(value.images ?? []) }).catch(() => {})
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (section !== 'about' || images.length < 2) return
    const frame = window.setInterval(() => setImageIndex(previous => (previous + 1) % images.length), 700)
    return () => window.clearInterval(frame)
  }, [section, images.length])

  useEffect(() => {
    if (!status) return
    const timer = window.setTimeout(() => setStatus(''), 2400)
    return () => window.clearTimeout(timer)
  }, [status])

  function updateAppearance(value: Config) {
    setConfig(value)
    onAppearance({
      fontSize: value.font_size,
      background: value.home_background_image ? asset(value.home_background_image) : '',
      opacity: value.home_background_opacity / 100,
    })
  }

  async function save(patch: Partial<Config> & { theme?: Props['theme'] }) {
    try {
      const payload = await api('/api/config', patch)
      updateAppearance(payload.config)
      setDraft(payload.config.home_background_image || '')
      if (patch.theme) onTheme(patch.theme)
      setStatus('已保存')
    } catch { setStatus('保存失败') }
  }

  function selectWallpaper(path: string) {
    setDraft(path)
    void save({ home_background_image: path })
  }

  if (section === 'about') {
    const image = images[imageIndex]
    return <section className="about-page">
      <h1>关于</h1>
      <div className="about-card"><div className="about-image-stage"><img className="about-main-image" src={image ? asset(image.path) : `${API_BASE}/hxy.ico`} alt={image?.name ?? 'HXY'} /></div>
        <h2>HXY 工具箱</h2><p>版本 {version} · {license}</p>
        <button className="settings-button" type="button" onClick={() => void api('/api/open-url', {
          url: 'https://github.com/hxyz486/Forensic-Tool/tree/v' + version,
        }).catch(() => setStatus('打开源码页面失败'))}>查看源码与许可证</button>
        {status && <p role="status">{status}</p>}
      </div>
    </section>
  }

  if (section === 'projects') return <section className="settings-page">
    <div className="settings-header"><h1>更多项目</h1></div>
    <div className="settings-card"><h2>作者博客</h2>{[
      { title: 'GitHub Pages · 郝杏芸的博客', url: 'https://hxyz486.github.io/' },
      { title: '博客园 · 郝杏芸', url: 'https://www.cnblogs.com/hxyz486' },
    ].map(({ title, url }) => <div className="settings-row" key={url}>
      <button className="settings-button" type="button" onClick={() => void api('/api/open-url', { url }).catch(() => window.open(url, '_blank', 'noopener,noreferrer'))}>{title}</button>
    </div>)}</div>
  </section>

  return <section className="settings-page">
    <div className="settings-header"><h1>设置</h1>{status && <span className="settings-status" role="status">{status}</span>}</div>
    <div className="settings-card"><h2>外观设置</h2>
      <div className="settings-row"><span className="settings-label">深色主题</span>
        <button type="button" className={`settings-switch${theme === 'dark' ? ' active' : ''}`} role="switch" aria-label="深色主题" aria-checked={theme === 'dark'} onClick={() => void save({ theme: theme === 'dark' ? 'light' : 'dark' })}><span /></button>
      </div>
      <div className="settings-row"><span className="settings-label">工具字体大小</span>
        <div className="font-control"><button className="btn-font" type="button" aria-label="减小工具字体" disabled={config.font_size <= 10} onClick={() => void save({ font_size: config.font_size - 1 })}>−</button><span className="font-size-display">{config.font_size}px</span><button className="btn-font" type="button" aria-label="增大工具字体" disabled={config.font_size >= 24} onClick={() => void save({ font_size: config.font_size + 1 })}>+</button></div>
      </div>
    </div>
    <div className="settings-card"><h2>工作区背景</h2>
      <div className="settings-row settings-slider-row"><label className="settings-label" htmlFor="wallpaper-opacity">背景不透明度</label>
        <input id="wallpaper-opacity" className="settings-range" type="range" min={0} max={100} value={config.home_background_opacity}
          onChange={event => updateAppearance({ ...config, home_background_opacity: event.currentTarget.valueAsNumber })}
          onPointerUp={event => void save({ home_background_opacity: event.currentTarget.valueAsNumber })}
          onKeyUp={event => { if (event.key.startsWith('Arrow') || event.key === 'Home' || event.key === 'End') void save({ home_background_opacity: event.currentTarget.valueAsNumber }) }} />
        <span className="settings-percent">{config.home_background_opacity}%</span>
      </div>
      <div className="settings-row settings-file-row"><label className="settings-label" htmlFor="wallpaper-path">背景图片</label>
        <input className="settings-path" id="wallpaper-path" placeholder="完整图片路径" value={draft} onChange={event => setDraft(event.currentTarget.value)} />
        <button type="button" className="settings-button" onClick={async () => { const path = await (await waitForNativeApi())?.choose_file?.('image'); if (path) selectWallpaper(path) }}>浏览图片</button>
        <button type="button" className="settings-button muted" onClick={() => selectWallpaper(draft.trim())}>应用</button>
        {config.home_background_image && <button type="button" className="settings-button muted" onClick={() => selectWallpaper('')}>清除</button>}
      </div>
      {wallpapers.length > 0 && <div className="settings-wallpaper-section"><h3 className="settings-wallpaper-title">内置壁纸</h3><div className="settings-wallpaper-grid">
        {wallpapers.map(wallpaper => <button key={wallpaper.path} className={`settings-wallpaper-card${wallpaper.path === config.home_background_image ? ' active' : ''}`} type="button" onClick={() => selectWallpaper(wallpaper.path)}>
          <img className="settings-wallpaper-thumb" src={asset(wallpaper.path, true)} alt="" loading="lazy" /><span className="settings-wallpaper-name">{wallpaper.name}</span>
        </button>)}
      </div></div>}
    </div>
  </section>
}
