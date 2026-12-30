// Keep encoded groups contiguous. Round-robin buckets reorder the payload as
// soon as the number of UTF-16 units exceeds the number of visible characters.
export function combineCarrier(carrier: string, encoded: string, width: number) {
  if (!carrier || !encoded) return carrier || encoded
  const visible = Array.from(carrier)
  const groups = encoded.length / width
  const perChar = Math.floor(groups / visible.length)
  const extra = groups % visible.length
  let start = 0
  for (let i = 0; i < visible.length && start < encoded.length; i++) {
    const end = start + width * (perChar + (i < extra ? 1 : 0))
    visible[i] += encoded.slice(start, end)
    start = end
  }
  return visible.join('')
}
