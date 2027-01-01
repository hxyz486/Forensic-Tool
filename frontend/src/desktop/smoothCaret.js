// Shared by the webview and the two embedded chat documents. Keep all editing,
// selection, IME and undo operations on the original form control.
;(() => {
  const native = matchMedia('(prefers-reduced-motion: reduce), (forced-colors: active)')
  const mirror = document.createElement('div')
  const text = document.createTextNode('')
  const range = document.createRange()
  mirror.append(text)
  mirror.setAttribute('aria-hidden', 'true')
  mirror.style.cssText = 'all:initial;position:fixed;inset:0 auto auto 0;visibility:hidden;pointer-events:none;contain:layout style paint'
  const caret = document.createElement('span')
  caret.dataset.smoothCaret = ''
  caret.setAttribute('aria-hidden', 'true')
  caret.style.cssText = 'position:fixed;top:0;left:0;width:1px;border-radius:1px;pointer-events:none;z-index:2147483647'
  const typography = [
    'fontFamily', 'fontSize', 'fontWeight', 'fontStyle', 'fontStretch', 'fontVariant',
    'fontKerning', 'fontFeatureSettings', 'fontVariationSettings', 'lineHeight', 'tabSize',
    'letterSpacing', 'wordSpacing', 'textIndent', 'textTransform', 'textAlign', 'direction',
    'wordBreak', 'overflowWrap', 'whiteSpace', 'lineBreak', 'unicodeBidi',
  ]
  let field, originalColor, blink, lastTransform, frame = 0, snap = true
  const resize = new ResizeObserver(reset)
  const intersection = new IntersectionObserver(reset, { threshold: [0, 1] })

  function hide() {
    blink?.cancel()
    caret.remove()
    if (field) field.style.caretColor = originalColor
    snap = true
  }

  function detach() {
    hide()
    resize.disconnect()
    intersection.disconnect()
    field = undefined
    mirror.remove()
    text.data = ''
  }

  function schedule() {
    if (field && !frame) frame = requestAnimationFrame(draw)
  }

  function reset() {
    snap = true
    schedule()
  }

  function focus() {
    detach()
    const el = document.activeElement
    if (!(el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement)
      || el.selectionStart === null || el.disabled || el.readOnly) return
    field = el
    originalColor = el.style.caretColor
    resize.observe(el)
    intersection.observe(el)
    reset()
  }

  function draw() {
    frame = 0
    const el = field
    if (!el || document.activeElement !== el || !el.isConnected) return detach()
    const offset = el.selectionStart
    if (native.matches || el.readOnly || offset === null || el.selectionEnd !== offset || !el.clientWidth) return hide()
    const multiline = el instanceof HTMLTextAreaElement
    const box = el.getBoundingClientRect()
    const style = getComputedStyle(el)
    if (!mirror.isConnected) document.body.append(mirror)
    const css = mirror.style
    for (const key of typography) css[key] = style[key]
    css.width = (el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)) + 'px'
    if (!multiline) css.whiteSpace = 'pre'
    // A final empty line needs a glyph for Range to report its location.
    const value = el.type === 'password' ? '•'.repeat(el.value.length) : el.value
    const content = !value || value.endsWith('\n') ? value + '\u200b' : value
    if (text.data !== content) text.data = content
    range.setStart(text, offset)
    range.collapse(true)
    const pos = range.getBoundingClientRect()
    const top = box.top + el.clientTop
    const left = box.left + el.clientLeft
    const x = left + parseFloat(style.paddingLeft) + pos.left - el.scrollLeft
    const y = top + parseFloat(style.paddingTop) + (multiline ? pos.top - el.scrollTop :
      (el.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom) - pos.height) / 2)
    if (!pos.height || x < left - 1 || x > left + el.clientWidth + 1 || y < top - 1 ||
        y + pos.height > top + el.clientHeight + 1) return hide()
    // Avoid painting over a scroll container, popover or modal that clips the field.
    const hit = document.elementFromPoint(Math.min(x, box.right - 1), y + pos.height / 2)
    if (hit !== el) return hide()
    const host = el.closest('dialog[open]') || document.body
    if (caret.parentNode !== host) host.append(caret)
    const transform = 'translate3d(' + x + 'px, ' + y + 'px, 0px)'
    const height = pos.height + 'px'
    caret.style.backgroundColor = style.getPropertyValue('--desk-accent') || style.getPropertyValue('--accent') || style.color
    if (!snap && lastTransform === transform && caret.style.height === height) return
    caret.style.transition = snap || !value ? 'none' : 'transform 75ms cubic-bezier(.22,1,.36,1)'
    caret.style.height = height
    lastTransform = transform
    caret.style.transform = transform
    el.style.caretColor = 'transparent'
    snap = false
    blink?.cancel()
    blink = caret.animate([{ opacity: 1 }, { opacity: 0 }], {
      delay: 420, duration: 1050, iterations: Infinity, easing: 'steps(2, jump-none)',
    })
  }

  document.addEventListener('focusin', focus)
  document.addEventListener('focusout', detach)
  for (const name of ['input', 'selectionchange', 'compositionupdate', 'compositionend', 'keyup', 'pointerup']) {
    document.addEventListener(name, schedule, true)
  }
  document.addEventListener('scroll', reset, true)
  window.addEventListener('resize', reset)
  window.addEventListener('blur', detach)
  window.addEventListener('focus', focus)
  native.addEventListener('change', reset)
  document.fonts.addEventListener('loadingdone', reset)
  focus()
})()
