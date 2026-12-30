import { useLayoutEffect, useRef } from 'react'
import { EditorState } from '@codemirror/state'
import { EditorView, keymap, placeholder, highlightActiveLine, Decoration, ViewPlugin, type DecorationSet } from '@codemirror/view'
import { history, defaultKeymap, historyKeymap, indentWithTab } from '@codemirror/commands'
import { autocompletion, completionKeymap } from '@codemirror/autocomplete'
import { searchKeymap } from '@codemirror/search'
import { markdown, markdownKeymap } from '@codemirror/lang-markdown'
import { syntaxHighlighting, HighlightStyle, syntaxTree } from '@codemirror/language'
import { tags } from '@lezer/highlight'
import { api, parent, type Note } from './vault'

const colors = HighlightStyle.define([
  { tag: tags.heading, fontWeight: '660' },
  { tag: tags.heading1, fontSize: '1.75em' },
  { tag: tags.heading2, fontSize: '1.4em' },
  { tag: tags.heading3, fontSize: '1.18em' },
  { tag: tags.strong, fontWeight: 'bold' },
  { tag: tags.emphasis, fontStyle: 'italic' },
  { tag: tags.monospace, fontFamily: 'var(--desk-mono)', color: 'var(--desk-teal)', backgroundColor: 'var(--desk-soft)' },
  { tag: [tags.link, tags.url, tags.processingInstruction], color: 'var(--desk-accent)' },
  { tag: tags.quote, color: 'var(--desk-muted)' },
])

// Only decorate visible lines. Move the cursor into a line to reveal its source markup.
function decorations(view: EditorView) {
  const marks = []
  const { state } = view
  const { from: start, to: end } = state.selection.main
  const selected = (pos: number) => {
    const line = state.doc.lineAt(pos)
    return line.from <= end && line.to >= start
  }
  for (const { from, to } of view.visibleRanges) {
    syntaxTree(state).iterate({ from, to, enter(node) {
      if (['HeaderMark', 'EmphasisMark', 'CodeMark'].includes(node.name) && !selected(node.from)
          && node.node.parent?.name !== 'FencedCode') {
        marks.push(Decoration.replace({}).range(node.from, node.to))
      }
    } })
    for (const match of state.sliceDoc(from, to).matchAll(/\[\[([^\]\n]+)\]\]|(?:^|\s)(#[\w\p{L}/-]+)/gu)) {
      const pos = from + match.index!
      const last = pos + match[0].length
      marks.push(Decoration.mark({ class: 'nb-reference' }).range(match[2] ? last - match[2].length : pos, last))
    }
  }
  return Decoration.set(marks, true)
}

const live = ViewPlugin.fromClass(class {
  decorations: DecorationSet
  constructor(view: EditorView) { this.decorations = decorations(view) }
  update(update: import('@codemirror/view').ViewUpdate) {
    if (update.docChanged || update.viewportChanged || update.selectionSet || syntaxTree(update.state) !== syntaxTree(update.startState))
      this.decorations = decorations(update.view)
  }
}, { decorations: value => value.decorations })

interface Props {
  note: Note
  names: string[]
  onChange: (value: string) => void
  onLink: (value: string) => void
  onMessage: (value: string) => void
  viewRef: React.MutableRefObject<EditorView | null>
}

function wrap(view: EditorView, mark: string) {
  const { from, to } = view.state.selection.main
  view.dispatch({ changes: { from, to, insert: mark + view.state.sliceDoc(from, to) + mark },
    selection: { anchor: from + mark.length, head: to + mark.length } })
  return true
}

export default function Editor(props: Props) {
  const host = useRef<HTMLDivElement>(null)
  const { note, viewRef } = props
  const current = useRef(props)
  current.current = props
  useLayoutEffect(() => {
    // Retain history, selection and scroll across tab switches. Callbacks dereference
    // the latest props so a reopened tab never writes into the previously focused note.
    const context = noteContexts.get(note) ?? { current: props }
    noteContexts.set(note, context)
    context.current = props
    const state = note.editor ?? EditorState.create({
      doc: note.content,
      extensions: [
        EditorView.lineWrapping, history(), highlightActiveLine(), placeholder('开始输入，使用 [[ 链接笔记…'),
        EditorView.contentAttributes.of({ 'aria-label': '笔记内容', spellcheck: 'false' }),
        markdown(), syntaxHighlighting(colors), live,
        autocompletion({ override: [ctx => {
          const token = ctx.matchBefore(/\[\[[^\]\n|]*/)
          if (!token) return null
          const end = ctx.state.sliceDoc(ctx.pos, ctx.pos + 2) === ']]'
          return { from: token.from + 2, options: context.current.names.map(label => ({ label, apply: label + (end ? '' : ']]') })) }
        }] }),
        keymap.of([
          { key: 'Mod-b', run: view => wrap(view, '**') },
          { key: 'Mod-i', run: view => wrap(view, '*') },
          ...completionKeymap, ...markdownKeymap, ...searchKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab,
        ]),
        EditorView.domEventHandlers({
          mousedown(event, view) {
            if (!(event.ctrlKey || event.metaKey)) return false
            const pos = view.posAtCoords(event)
            if (pos == null) return false
            const line = view.state.doc.lineAt(pos)
            for (const match of line.text.matchAll(/\[\[([^\]]+)\]\]/g)) {
              const start = line.from + match.index!
              if (pos >= start && pos <= start + match[0].length) {
                context.current.onLink(match[1].split('|')[0])
                return true
              }
            }
            return false
          },
          paste(event, view) {
            const blob = Array.from(event.clipboardData?.files || []).find(f => f.type.startsWith('image/'))
            if (!blob) return false
            event.preventDefault()
            void api<{ name: string }>('paste?parent=' + encodeURIComponent(parent(note.path)), blob)
              .then(({ name }) => {
                if (view.dom.isConnected) view.dispatch(view.state.replaceSelection('![](' + name + ')'))
                else context.current.onMessage('图片已保存到笔记目录 ' + name)
              }).catch(error => context.current.onMessage(error.message))
            return true
          },
        }),
        EditorView.updateListener.of(update => {
          if (update.docChanged) context.current.onChange(update.state.doc.toString())
        }),
      ],
    })
    const view = new EditorView({ parent: host.current!, state })
    viewRef.current = view
    view.scrollDOM.scrollTop = note.scroll || 0
    return () => {
      note.editor = view.state
      note.scroll = view.scrollDOM.scrollTop
      viewRef.current = null
      view.destroy()
    }
  }, [note, viewRef])
  useLayoutEffect(() => { noteContexts.set(note, Object.assign(noteContexts.get(note) || {}, { current: current.current })) })
  return <div className="nb-editor" ref={host} />
}

const noteContexts = new WeakMap<Note, { current: Props }>()
