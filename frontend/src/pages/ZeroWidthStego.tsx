import { useMemo, useState } from 'react'
import { WorkspaceHeader } from '../WorkspaceHeader'

interface Props {
  onBack: () => void
}

type ZeroWidthChar = {
  char: string
  code: string
  name: string
}

export type DecodeCandidate = {
  key: string
  chars: string[]
  hidden: string
  original: string
  score: number
  remainder: number
  overflow: number
  radix: number
  width: number
  encoding: DecodeEncoding
  assignment: number[]
  detectedChars: string[]
}

type DecodeEncoding = 'UTF-16' | 'UTF-8' | 'Latin-1'

type AutoDecodeResult = {
  candidates: DecodeCandidate[]
  tried: number
  truncated: boolean
}

const ZERO_WIDTH_CATALOG: ZeroWidthChar[] = [
  { char: '\u200a', code: 'U+200A', name: 'HAIR SPACE' },
  { char: '\u200b', code: 'U+200B', name: 'ZERO WIDTH SPACE' },
  { char: '\u200c', code: 'U+200C', name: 'ZERO WIDTH NON-JOINER' },
  { char: '\u200d', code: 'U+200D', name: 'ZERO WIDTH JOINER' },
  { char: '\u200e', code: 'U+200E', name: 'LEFT-TO-RIGHT MARK' },
  { char: '\u200f', code: 'U+200F', name: 'RIGHT-TO-LEFT MARK' },
  { char: '\u202a', code: 'U+202A', name: 'LEFT-TO-RIGHT EMBEDDING' },
  { char: '\u202c', code: 'U+202C', name: 'POP DIRECTIONAL FORMATTING' },
  { char: '\u202d', code: 'U+202D', name: 'LEFT-TO-RIGHT OVERRIDE' },
  { char: '\u2060', code: 'U+2060', name: 'WORD JOINER' },
  { char: '\u2062', code: 'U+2062', name: 'INVISIBLE TIMES' },
  { char: '\u2063', code: 'U+2063', name: 'INVISIBLE SEPARATOR' },
  { char: '\ufeff', code: 'U+FEFF', name: 'ZERO WIDTH NO-BREAK SPACE' },
]

const DEFAULT_CHARS = ['\u200c', '\u200d', '\u202c', '\ufeff']

function codeLength(maxValue: number, radix: number) {
  return Math.ceil(Math.log(maxValue + 1) / Math.log(radix))
}

function encodeValues(values: number[], maxValue: number, chars: string[]) {
  const width = codeLength(maxValue, chars.length)
  return values.map(value => value.toString(chars.length).padStart(width, '0'))
    .join('')
    .replace(/[0-9a-z]/gi, digit => chars[parseInt(digit, 36)] || '')
}

function extractDigits(input: string, chars: string[]) {
  const lookup = new Map(chars.map((char, index) => [char, index]))
  const digits: number[] = []
  for (const char of Array.from(input)) {
    const digit = lookup.get(char)
    if (digit !== undefined) digits.push(digit)
  }
  return digits
}

function decodeValues(input: string, maxValue: number, chars: string[]) {
  const width = codeLength(maxValue, chars.length)
  const digits = extractDigits(input, chars)
  const values: number[] = []
  const usable = Math.floor(digits.length / width) * width
  for (let offset = 0; offset < usable; offset += width) {
    let value = 0
    for (let index = 0; index < width; index += 1) value = value * chars.length + digits[offset + index]
    values.push(value)
  }
  return { values, digits, width, remainder: digits.length - usable }
}

function textToCodeUnits(text: string) {
  return Array.from({ length: text.length }, (_, index) => text.charCodeAt(index))
}

function codeUnitsToText(values: number[]) {
  let text = ''
  for (let offset = 0; offset < values.length; offset += 8192) text += String.fromCharCode(...values.slice(offset, offset + 8192))
  return text
}

function cleanCarrier(text: string, chars: string[]) {
  const hidden = new Set(chars)
  return Array.from(text).filter(char => !hidden.has(char)).join('')
}

function combineCarrier(carrier: string, encoded: string, width: number) {
  const visible = Array.from(carrier)
  if (!visible.length) return encoded
  const groups = encoded.match(new RegExp(`.{1,${width}}`, 'gu')) || []
  const buckets = Array.from({ length: visible.length }, () => '')
  groups.forEach((group, index) => { buckets[index % visible.length] += group })
  return visible.map((char, index) => char + buckets[index]).join('')
}

function scoreDecodedText(text: string, remainder: number, overflow = 0) {
  if (!text.length) return -10000
  const characters = Array.from(text)
  let printable = 0
  let ascii = 0
  let readable = 0
  let controls = 0
  let unusual = 0
  for (const char of characters) {
    const code = char.codePointAt(0) || 0
    const allowedWhitespace = char === '\t' || char === '\n' || char === '\r'
    if (/\p{Cc}|\p{Cf}|\p{Cs}|\p{Co}|\p{Cn}/u.test(char) && !allowedWhitespace) controls += 1
    else printable += 1
    if (code >= 0x20 && code <= 0x7e) ascii += 1
    if (/\p{L}|\p{N}/u.test(char)) readable += 1
    if (/\p{S}/u.test(char)) unusual += 1
  }
  const length = Math.max(1, characters.length)
  let score = printable / length * 120 + ascii / length * 50 + readable / length * 80
  score -= controls * 70 + unusual * 35 + remainder * 8 + overflow * 100
  if (remainder === 0) score += 40
  if (/^[\p{L}\p{N}\s]+$/u.test(text)) score += 30
  if (/^[A-Za-z0-9\s]+$/.test(text)) score += 40
  if (/\b(?:flag|ctf)\b|(?:flag|ctf)\s*\{/i.test(text)) score += 350
  if (/\{[^{}]{3,}\}/.test(text)) score += 180
  if (/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i.test(text)) score += 260
  return score
}

function decodeAssignedDigits(symbols: number[], radix: number, assignment: number[], maxValue: number, maxGroups = Number.POSITIVE_INFINITY) {
  const width = codeLength(maxValue, radix)
  const groupCount = Math.min(Math.floor(symbols.length / width), maxGroups)
  const values: number[] = []
  let overflow = 0
  for (let group = 0; group < groupCount; group += 1) {
    let value = 0
    const start = group * width
    for (let index = 0; index < width; index += 1) value = value * radix + assignment[symbols[start + index]]
    if (value > maxValue) overflow += 1
    values.push(value % (maxValue + 1))
  }
  return { values, width, overflow, remainder: symbols.length % width }
}

function decodeAssignedText(symbols: number[], radix: number, assignment: number[], encoding: DecodeEncoding, maxGroups = Number.POSITIVE_INFINITY) {
  const maxValue = encoding === 'UTF-16' ? 0xffff : 0xff
  const decoded = decodeAssignedDigits(symbols, radix, assignment, maxValue, maxGroups)
  if (encoding === 'UTF-16') return { ...decoded, hidden: codeUnitsToText(decoded.values) }
  const bytes = Uint8Array.from(decoded.values)
  if (encoding === 'UTF-8') {
    const hidden = new TextDecoder('utf-8').decode(bytes)
    const replacements = Array.from(hidden).filter(char => char === '\ufffd').length
    return { ...decoded, hidden, overflow: decoded.overflow + replacements }
  }
  return { ...decoded, hidden: codeUnitsToText(decoded.values) }
}

function completeCharacterMap(detected: string[], radix: number, assignment: number[]) {
  const result: Array<string | undefined> = Array.from({ length: radix })
  detected.forEach((char, index) => { result[assignment[index]] = char })
  const unused = [...DEFAULT_CHARS, ...ZERO_WIDTH_CATALOG.map(item => item.char)]
    .filter((char, index, all) => !detected.includes(char) && all.indexOf(char) === index)
  for (let digit = 0; digit < result.length; digit += 1) {
    if (!result[digit]) result[digit] = unused.shift()
  }
  return result as string[]
}

function visitAssignments(radix: number, symbolCount: number, limit: number, visit: (assignment: number[]) => void) {
  const assignment = Array.from({ length: symbolCount }, () => 0)
  const used = Array.from({ length: radix }, () => false)
  let count = 0
  function walk(index: number) {
    if (count >= limit) return
    if (index === symbolCount) {
      count += 1
      visit([...assignment])
      return
    }
    for (let digit = 0; digit < radix && count < limit; digit += 1) {
      if (used[digit]) continue
      used[digit] = true
      assignment[index] = digit
      walk(index + 1)
      used[digit] = false
    }
  }
  walk(0)
  return count
}

function insertProbe<T extends { score: number }>(probes: T[], probe: T, limit: number) {
  if (probes.length >= limit && probe.score <= probes[probes.length - 1].score) return
  probes.push(probe)
  probes.sort((left, right) => right.score - left.score)
  if (probes.length > limit) probes.pop()
}

function characterSubsets(chars: string[]) {
  const subsets: string[][] = [[...chars]]
  const minimumSize = chars.length <= 6 ? 2 : Math.max(2, chars.length - 1)
  function choose(size: number, start: number, selected: string[]) {
    if (selected.length === size) {
      if (selected.length !== chars.length) subsets.push([...selected])
      return
    }
    for (let index = start; index <= chars.length - (size - selected.length); index += 1) {
      selected.push(chars[index])
      choose(size, index + 1, selected)
      selected.pop()
    }
  }
  for (let size = chars.length - 1; size >= minimumSize; size -= 1) choose(size, 0, [])
  return subsets
}

function mappingPreference(detectedChars: string[], radix: number, assignment: number[], allDetectedCount: number, encoding: DecodeEncoding) {
  let bonus = detectedChars.length === allDetectedCount ? 25 : 0
  if (encoding === 'UTF-16') bonus += 4
  bonus -= Math.max(0, radix - detectedChars.length) * 15
  if (radix === DEFAULT_CHARS.length && detectedChars.every((char, index) => DEFAULT_CHARS.indexOf(char) === assignment[index])) bonus += 60
  else if (radix === 2 || radix === 4) bonus += 4
  return bonus
}

export function autoDetectText(input: string): AutoDecodeResult | null {
  const detected = ZERO_WIDTH_CATALOG.map(item => item.char).filter(char => input.includes(char))
  if (detected.length < 2) return null
  const original = cleanCarrier(input, detected)
  const probeLimit = 24
  const assignmentBudget = 75000
  const probes: Array<{ score: number; radix: number; encoding: DecodeEncoding; assignment: number[]; detectedChars: string[]; symbols: number[] }> = []
  let tried = 0
  for (const detectedChars of characterSubsets(detected)) {
    if (tried >= assignmentBudget) break
    const detectedLookup = new Map(detectedChars.map((char, index) => [char, index]))
    const symbols = Array.from(input).flatMap(char => {
      const symbol = detectedLookup.get(char)
      return symbol === undefined ? [] : [symbol]
    })
    const radixOrder = [4, 2, detectedChars.length, ...Array.from({ length: ZERO_WIDTH_CATALOG.length - 1 }, (_, index) => index + 2)]
      .filter((radix, index, all) => radix >= detectedChars.length && all.indexOf(radix) === index)
    for (const radix of radixOrder) {
      if (tried >= assignmentBudget) break
      tried += visitAssignments(radix, detectedChars.length, assignmentBudget - tried, assignment => {
        for (const encoding of ['UTF-16', 'UTF-8', 'Latin-1'] as DecodeEncoding[]) {
          const decoded = decodeAssignedText(symbols, radix, assignment, encoding, 64)
          const score = scoreDecodedText(decoded.hidden, decoded.remainder, decoded.overflow)
            + mappingPreference(detectedChars, radix, assignment, detected.length, encoding)
          insertProbe(probes, { score, radix, encoding, assignment, detectedChars, symbols }, probeLimit)
        }
      })
    }
  }
  const materialized = probes.map(probe => {
    const decoded = decodeAssignedText(probe.symbols, probe.radix, probe.assignment, probe.encoding)
    const hidden = decoded.hidden
    return {
      key: `${probe.detectedChars.map(codeLabel).join('+')}:${probe.radix}:${probe.encoding}:${probe.assignment.join('-')}`,
      chars: completeCharacterMap(probe.detectedChars, probe.radix, probe.assignment),
      hidden,
      original,
      score: scoreDecodedText(hidden.slice(0, 2048), decoded.remainder, decoded.overflow)
        + mappingPreference(probe.detectedChars, probe.radix, probe.assignment, detected.length, probe.encoding),
      remainder: decoded.remainder,
      overflow: decoded.overflow,
      radix: probe.radix,
      width: decoded.width,
      encoding: probe.encoding,
      assignment: probe.assignment,
      detectedChars: probe.detectedChars,
    }
  }).sort((left, right) => right.score - left.score)
  const unique = new Map<string, DecodeCandidate>()
  for (const candidate of materialized) {
    if (!unique.has(candidate.hidden)) unique.set(candidate.hidden, candidate)
    if (unique.size >= 12) break
  }
  return { candidates: [...unique.values()], tried, truncated: tried >= assignmentBudget }
}

function codeLabel(char: string) {
  return ZERO_WIDTH_CATALOG.find(item => item.char === char)?.code || `U+${(char.codePointAt(0) || 0).toString(16).toUpperCase().padStart(4, '0')}`
}

function candidatePreview(text: string) {
  if (!text) return '（空结果）'
  return Array.from(text.slice(0, 120)).map(char => /\p{Cc}|\p{Cf}|\p{Cs}|\p{Co}|\p{Cn}/u.test(char)
    ? `\\u${(char.codePointAt(0) || 0).toString(16).toUpperCase().padStart(4, '0')}`
    : char).join('')
}

function downloadBlob(filename: string, value: BlobPart, type: string) {
  const url = URL.createObjectURL(new Blob([value], { type }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

async function copyText(value: string) {
  await navigator.clipboard.writeText(value)
}

export default function ZeroWidthStego({ onBack }: Props) {
  const [chars, setChars] = useState(DEFAULT_CHARS)
  const [carrier, setCarrier] = useState('')
  const [hiddenText, setHiddenText] = useState('')
  const [stegoText, setStegoText] = useState('')
  const [decodedCarrier, setDecodedCarrier] = useState('')
  const [decodedText, setDecodedText] = useState('')
  const [decodeCandidates, setDecodeCandidates] = useState<DecodeCandidate[]>([])
  const [selectedCandidate, setSelectedCandidate] = useState('')
  const [textStatus, setTextStatus] = useState('等待输入')
  const analysisSource = stegoText
  const { detectedStats, sourceLength, activeDigits, digitCount } = useMemo(() => {
    const counts = new Map(ZERO_WIDTH_CATALOG.map(item => [item.char, 0]))
    const lookup = new Map(chars.map((char, index) => [char, index]))
    const activeDigits: number[] = []
    let sourceLength = 0
    let digitCount = 0
    for (const char of analysisSource) {
      sourceLength++
      const count = counts.get(char)
      if (count === undefined) continue
      counts.set(char, count + 1)
      const digit = lookup.get(char)
      if (digit !== undefined) {
        digitCount++
        if (activeDigits.length < 512) activeDigits.push(digit)
      }
    }
    const detectedStats = ZERO_WIDTH_CATALOG.map(item => ({
      ...item, count: counts.get(item.char) || 0,
    })).filter(item => item.count > 0)
    return { detectedStats, sourceLength, activeDigits, digitCount }
  }, [analysisSource, chars])
  const currentWidth = codeLength(0xffff, chars.length)
  const activeCharSet = new Set(chars)

  function encodeText() {
    if (!hiddenText) {
      setTextStatus('请输入要隐藏的文字')
      return
    }
    const encoded = encodeValues(textToCodeUnits(hiddenText), 0xffff, chars)
    const output = combineCarrier(cleanCarrier(carrier, chars), encoded, codeLength(0xffff, chars.length))
    setStegoText(output)
    setDecodedCarrier('')
    setDecodedText('')
    setDecodeCandidates([])
    setSelectedCandidate('')
    setTextStatus(`已加密 ${hiddenText.length} 个 UTF-16 代码单元，共 ${encoded.length} 个零宽字符`)
  }

  function decodeText(manualChars = chars) {
    if (!stegoText) {
      setTextStatus('请粘贴待解密文本')
      return
    }
    const decoded = decodeValues(stegoText, 0xffff, manualChars)
    setDecodedCarrier(cleanCarrier(stegoText, manualChars))
    setDecodedText(codeUnitsToText(decoded.values))
    setDecodeCandidates([])
    setSelectedCandidate('')
    setTextStatus(`已解密 ${decoded.values.length} 个字符${decoded.remainder ? `，末尾剩余 ${decoded.remainder} 位` : ''}`)
  }

  function applyCandidate(candidate: DecodeCandidate) {
    setChars(candidate.chars)
    setDecodedCarrier(candidate.original)
    setDecodedText(candidate.hidden)
    setSelectedCandidate(candidate.key)
  }

  function autoDecode() {
    const result = autoDetectText(stegoText)
    if (!result || !result.candidates.length) {
      setTextStatus('至少需要检测到两种受支持的零宽字符')
      return
    }
    const best = result.candidates[0]
    setDecodeCandidates(result.candidates)
    applyCandidate(best)
    setTextStatus(`已尝试 ${result.tried.toLocaleString()} 种映射，自动采用最优的 ${best.encoding} / ${best.radix} 进制结果${best.remainder ? `，末尾剩余 ${best.remainder} 位` : ''}${result.truncated ? '；组合过多，已按上限筛选' : ''}`)
  }

  function toggleCharacter(char: string) {
    if (activeCharSet.has(char)) {
      if (chars.length <= 2) {
        setTextStatus('字符集至少保留两个字符')
        return
      }
      setChars(chars.filter(item => item !== char))
    } else {
      setChars([...chars, char])
    }
  }

  function replaceCharacter(index: number, char: string) {
    if (chars.includes(char)) return
    const next = [...chars]
    next[index] = char
    setChars(next)
  }

  function moveCharacter(index: number, direction: -1 | 1) {
    const target = index + direction
    if (target < 0 || target >= chars.length) return
    const next = [...chars]
    ;[next[index], next[target]] = [next[target], next[index]]
    setChars(next)
  }

  const totalZeroWidth = detectedStats.reduce((sum, item) => sum + item.count, 0)

  return (
    <div className="jigsaw-page zw-page">
      <WorkspaceHeader legacy={() => <div className="jigsaw-header zw-header">
        <button className="back-btn" onClick={onBack}>← 返回工具箱</button>
        <div>
          <h2>零宽字符隐写</h2>
          <p>零宽文字加密、解密、载体还原和字符映射分析</p>
        </div>
        <span className="zw-local-badge">纯本地处理</span>
      </div>} />

      <div className="zw-work-grid">
          <section className="jcard zw-work-panel">
            <div className="zw-panel-title"><div><span className="zw-step">01</span><h3>加密</h3></div><span>{hiddenText.length} 字符</span></div>
            <label className="zw-field"><span>载体文本</span><textarea value={carrier} onChange={event => setCarrier(event.target.value)} placeholder="输入看起来正常的公开文本；留空则只输出零宽密文" /></label>
            <label className="zw-field"><span>隐藏文字</span><textarea value={hiddenText} onChange={event => setHiddenText(event.target.value)} placeholder="输入要隐藏的真实内容" /></label>
            <div className="zw-actions"><button className="jbtn jbtn-primary" onClick={encodeText}>生成隐写文本</button><button className="jbtn" onClick={() => { setCarrier(''); setHiddenText('') }}>清空输入</button></div>
          </section>

          <section className="jcard zw-work-panel">
            <div className="zw-panel-title"><div><span className="zw-step">02</span><h3>解密</h3></div><span>{totalZeroWidth} 零宽字符</span></div>
            <label className="zw-field zw-field-grow"><span>隐写文本</span><textarea value={stegoText} onChange={event => { setStegoText(event.target.value); setDecodeCandidates([]); setSelectedCandidate('') }} placeholder="粘贴包含零宽字符的完整文本" /></label>
            <div className="zw-actions"><button className="jbtn jbtn-primary" onClick={autoDecode}>智能穷举并解密</button><button className="jbtn" onClick={() => decodeText()}>按当前映射解密</button></div>
            <div className="zw-status">{textStatus}</div>
          </section>

          <section className="jcard zw-result-panel">
            <div className="zw-panel-title"><div><span className="zw-step">03</span><h3>结果</h3></div><div className="zw-actions"><button className="jbtn" onClick={() => copyText(decodedText)} disabled={!decodedText}>复制隐藏文字</button><button className="jbtn" onClick={() => downloadBlob('zero-width-decoded.txt', `\ufeff${decodedText}`, 'text/plain;charset=utf-8')} disabled={!decodedText}>导出结果</button></div></div>
            <div className="zw-result-grid">
              <label className="zw-field"><span>还原载体</span><textarea value={decodedCarrier} readOnly placeholder="移除零宽字符后的原文" /></label>
              <label className="zw-field"><span>隐藏文字</span><textarea value={decodedText} readOnly placeholder="解密结果" /></label>
            </div>
            {decodeCandidates.length ? (
              <div className="zw-candidates">
                <div className="zw-candidates-heading"><strong>筛选后的候选结果</strong><span>已按可读性排序，点击可切换</span></div>
                <div className="zw-candidate-list">
                  {decodeCandidates.map((candidate, index) => (
                    <button type="button" className={selectedCandidate === candidate.key ? 'selected' : ''} onClick={() => applyCandidate(candidate)} key={candidate.key}>
                      <span className="zw-candidate-rank">{index === 0 ? '推荐' : `#${index + 1}`}</span>
                      <code>{candidatePreview(candidate.hidden)}</code>
                      <small>{candidate.encoding} · {candidate.radix} 进制 · 每组 {candidate.width} 位 · {candidate.detectedChars.map((char, charIndex) => `${codeLabel(char)}→${candidate.assignment[charIndex].toString(candidate.radix).toUpperCase()}`).join('，')}</small>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            {stegoText ? <div className="zw-export-row"><button className="jbtn" onClick={() => copyText(stegoText)}>复制隐写文本</button><button className="jbtn" onClick={() => downloadBlob('zero-width-stego.txt', stegoText, 'text/plain;charset=utf-8')}>导出隐写文本</button></div> : null}
          </section>
      </div>

      <section className="jcard zw-analysis-panel">
        <div className="zw-panel-title">
          <div><span className="zw-step">MAP</span><h3>字符映射与实时分析</h3></div>
          <div className="zw-actions"><button className="jbtn" onClick={() => setChars(DEFAULT_CHARS)}>恢复兼容映射</button></div>
        </div>
        <div className="zw-analysis-summary">
          <div><span>总字符</span><strong>{sourceLength}</strong></div><div><span>零宽字符</span><strong>{totalZeroWidth}</strong></div><div><span>检测种类</span><strong>{detectedStats.length}</strong></div><div><span>当前基数</span><strong>{chars.length}</strong></div><div><span>每组位数</span><strong>{currentWidth}</strong></div><div><span>完整分组</span><strong>{Math.floor(digitCount / currentWidth)}</strong></div>
        </div>
        <div className="zw-analysis-grid">
          <div>
            <h4>当前数字映射</h4>
            <div className="zw-map-list">
              {chars.map((char, index) => (
                <div className="zw-map-row" key={`${char}-${index}`}>
                  <b>{index.toString(36).toUpperCase()}</b>
                  <select value={char} onChange={event => replaceCharacter(index, event.target.value)}>
                    {ZERO_WIDTH_CATALOG.map(item => <option key={item.code} value={item.char} disabled={chars.includes(item.char) && item.char !== char}>{item.code} · {item.name}</option>)}
                  </select>
                  <button title="上移" aria-label={`映射 ${index} 上移`} onClick={() => moveCharacter(index, -1)} disabled={index === 0}>↑</button>
                  <button title="下移" aria-label={`映射 ${index} 下移`} onClick={() => moveCharacter(index, 1)} disabled={index === chars.length - 1}>↓</button>
                </div>
              ))}
            </div>
          </div>
          <div>
            <h4>可用字符</h4>
            <div className="zw-char-picker">
              {ZERO_WIDTH_CATALOG.map(item => (
                <label key={item.code} className={activeCharSet.has(item.char) ? 'selected' : ''}>
                  <input type="checkbox" checked={activeCharSet.has(item.char)} onChange={() => toggleCharacter(item.char)} />
                  <span><strong>{item.code}</strong><small>{item.name}</small></span>
                  {detectedStats.find(stat => stat.char === item.char)?.count ? <em>{detectedStats.find(stat => stat.char === item.char)?.count}</em> : null}
                </label>
              ))}
            </div>
          </div>
        </div>
        <div className="zw-digit-preview">
          <span>分组预览</span>
          <code>{activeDigits.length ? activeDigits.map(digit => digit.toString(chars.length)).join('').match(new RegExp(`.{1,${currentWidth}}`, 'g'))?.join(' ') : '尚无可分析数据'}</code>
        </div>
      </section>
    </div>
  )
}
