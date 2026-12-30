import { useEffect, useRef, useState } from 'react'
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, type SimulationNodeDatum } from 'd3-force'
import { title } from './vault'

interface Point extends SimulationNodeDatum { path: string; radius: number }
interface Props {
  path: string
  outgoing: Map<string, string[]>
  incoming: Map<string, string[]>
  select: (path: string) => void
}

export default function Graph({ path, incoming, outgoing, select }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [local, setLocal] = useState(false)
  const [query, setQuery] = useState('')
  const [count, setCount] = useState(0)
  const [reset, setReset] = useState(0)
  useEffect(() => {
    const el = canvas.current!
    const ctx = el.getContext('2d')!
    const neighbors = new Set([path, ...incoming.get(path) || [], ...outgoing.get(path) || []])
    const points = new Map<string, Point>()
    for (const [name, links] of outgoing) {
      if ((local && !neighbors.has(name)) || !name.toLowerCase().includes(query.toLowerCase())) continue
      const degree = (incoming.get(name)?.length || 0) + links.length
      points.set(name, { path: name, radius: 5 + Math.min(11, Math.sqrt(degree) * 2) })
    }
    setCount(points.size)
    const nodes = [...points.values()]
    const edges: { source: Point; target: Point }[] = []
    for (const source of nodes) for (const name of outgoing.get(source.path) || []) {
      const target = points.get(name)
      if (target) edges.push({ source, target })
    }
    const simulation = forceSimulation(nodes).force('center', forceCenter())
      .force('links', forceLink(edges).distance(95))
      .force('charge', forceManyBody().strength(-340).distanceMax(400))
      .force('collision', forceCollide(34)).alphaDecay(.055)
    let zoom = Math.min(1.15, 5 / Math.sqrt(Math.max(1, nodes.length))), dx = 0, dy = 0
    let hover: Point | undefined, drag: Point | undefined, down = false, distance = 0
    const style = getComputedStyle(el)
    function draw() {
      const w = el.clientWidth, h = el.clientHeight
      ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0)
      ctx.clearRect(0, 0, w, h)
      ctx.translate(w / 2 + dx, h / 2 + dy)
      ctx.scale(zoom, zoom)
      const ink = style.getPropertyValue('--desk-ink'), muted = style.getPropertyValue('--desk-muted')
      const accent = style.getPropertyValue('--desk-accent'), line = style.getPropertyValue('--desk-border')
      const focus = hover?.path || path
      ctx.lineWidth = 1.3 / zoom
      for (const { source, target } of edges) {
        ctx.strokeStyle = source.path === focus || target.path === focus ? accent : line
        ctx.beginPath()
        ctx.moveTo(source.x!, source.y!)
        ctx.lineTo(target.x!, target.y!)
        ctx.stroke()
      }
      ctx.textAlign = 'center'
      ctx.font = '12px "Microsoft YaHei UI", sans-serif'
      for (const node of nodes) {
        const selected = node.path === focus || node.path === path
        ctx.fillStyle = selected ? accent : muted
        ctx.beginPath()
        ctx.arc(node.x!, node.y!, node.radius, 0, Math.PI * 2)
        ctx.fill()
        if (zoom > .55 || selected) {
          ctx.fillStyle = selected ? accent : ink
          ctx.fillText(title(node.path), node.x!, node.y! + node.radius + 16, 126)
        }
      }
    }
    const resize = new ResizeObserver(() => {
      el.width = el.clientWidth * devicePixelRatio
      el.height = el.clientHeight * devicePixelRatio
      draw()
    })
    resize.observe(el)
    const theme = new MutationObserver(draw)
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    simulation.on('tick', draw)
    function point(e: PointerEvent) {
      return [(e.offsetX - el.clientWidth / 2 - dx) / zoom, (e.offsetY - el.clientHeight / 2 - dy) / zoom]
    }
    el.onpointerdown = e => {
      el.setPointerCapture(e.pointerId)
      down = true
      distance = 0
      drag = simulation.find(...point(e) as [number, number], 14 / zoom)
    }
    el.onpointermove = e => {
      const [x, y] = point(e)
      if (down) {
        distance += Math.abs(e.movementX) + Math.abs(e.movementY)
        if (drag) {
          drag.fx = x
          drag.fy = y
          simulation.alpha(.18).restart()
        } else { dx += e.movementX; dy += e.movementY }
      }
      hover = simulation.find(x, y, 14 / zoom)
      el.style.cursor = hover ? 'pointer' : down ? 'grabbing' : 'grab'
      el.title = hover?.path || ''
      draw()
    }
    el.onpointerup = el.onpointercancel = e => {
      if (drag && distance < 5 && e.type === 'pointerup') select(drag.path)
      if (drag) drag.fx = drag.fy = null
      down = false
      drag = undefined
    }
    el.onwheel = e => {
      e.preventDefault()
      const scale = Math.max(.03, Math.min(4, zoom * Math.exp(-e.deltaY * .0015)))
      dx += (e.offsetX - el.clientWidth / 2 - dx) * (1 - scale / zoom)
      dy += (e.offsetY - el.clientHeight / 2 - dy) * (1 - scale / zoom)
      zoom = scale
      draw()
    }
    return () => {
      simulation.stop()
      resize.disconnect()
      theme.disconnect()
      el.onpointerdown = el.onpointermove = el.onpointerup = el.onpointercancel = el.onwheel = null
    }
  }, [path, incoming, outgoing, select, local, query, reset])
  return <div className="nb-graph">
    <div className="nb-row">
      <input placeholder="筛选节点" value={query} onChange={e => setQuery(e.target.value)} />
      <button aria-pressed={local} disabled={!path} onClick={() => setLocal(!local)}>局部图谱</button>
      <button onClick={() => setReset(v => v + 1)}>复位</button>
      <small>{count} 篇</small>
    </div>
    <canvas ref={canvas} aria-label="关系图谱" />
    <small>点击打开笔记 · 拖动平移 · 滚轮缩放</small>
  </div>
}
