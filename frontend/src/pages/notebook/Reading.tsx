import { memo } from 'react'
import Markdown from 'react-markdown'
import gfm from 'remark-gfm'
import { visit } from 'unist-util-visit'
import type { Root, PhrasingContent } from 'mdast'
import { API_BASE } from '../../localApi'
import { parent } from './vault'

// Transform text nodes only, preserving literal examples in fenced and inline code.
function wiki() {
  return (root: Root) => {
    visit(root, 'text', (node, i, container) => {
      if (!container || i === undefined || container.type === 'link') return
      const parts: PhrasingContent[] = []
      let offset = 0
      for (const hit of node.value.matchAll(/(!?)\[\[([^\[\]\n|]+)(?:\|([^\]\n]+))?\]\]/g)) {
        const [source, embed, path, alias] = hit
        if (hit.index! > offset) parts.push({ type: 'text', value: node.value.slice(offset, hit.index) })
        if (embed && /\.(png|webp|jpe?g|gif)$/i.test(path)) parts.push({ type: 'image', url: path, alt: alias || path })
        else parts.push({ type: 'link', url: '#wiki-' + encodeURIComponent(path), children: [{ type: 'text', value: alias || path }] })
        offset = hit.index! + source.length
      }
      if (!parts.length) return
      if (offset < node.value.length) parts.push({ type: 'text', value: node.value.slice(offset) })
      container.children.splice(i, 1, ...parts)
      return i + parts.length
    })
  }
}

function decode(value: string) {
  try { return decodeURIComponent(value) } catch { return value }
}

function Reading({ text, path, follow, task }: {
  text: string; path: string; follow: (value: string) => void; task: (offset: number) => void
}) {
  return <div className="nb-reading">
    <Markdown skipHtml remarkPlugins={[wiki, gfm]} components={{
      a({ href, children }) {
        if (!href) return <span>{children}</span>
        if (/^https?:\/\//i.test(href)) return <a href={href} rel="noopener noreferrer" target="_blank">{children}</a>
        const target = decode(href.replace(/^#wiki-/, ''))
        return <a href="#" title={target} onClick={e => { e.preventDefault(); follow(target) }}>{children}</a>
      },
      img({ src, alt }) {
        if (!src || /^(?:\w+:|\/\/)/.test(src)) return <span>{alt}</span>
        const value = decode(src)
        const folder = parent(path)
        const file = value.startsWith('/') ? value.slice(1) : (folder ? folder + '/' : '') + value
        return <img loading="lazy" alt={alt || file} src={API_BASE + '/api/notebook/image?path=' + encodeURIComponent(file)} />
      },
      li({ node, children, className }) {
        const start = node?.position?.start.offset
        if (start === undefined || !className?.includes('task-list-item')) return <li>{children}</li>
        const match = text.slice(start, start + 40).match(/^(?:[-*+]|\d+[.)])\s+\[([ xX])\]/)
        if (!match) return <li>{children}</li>
        return <li className="nb-task"><input type="checkbox" checked={match[1] !== ' '} aria-label="切换任务状态"
          onChange={() => task(start + match[0].length - 2)} />{children}</li>
      },
      input() { return null },
    }}>{text}</Markdown>
  </div>
}

export default memo(Reading)
