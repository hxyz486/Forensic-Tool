import type { InputHTMLAttributes } from 'react'

// Number controls do not expose selectionStart. Keep integer validation and
// arrow-key stepping while allowing the shared caret to track the selection.
type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value'> & {
  value: string
  max: number
  onValue: (value: string) => void
}

export function IntegerInput({ value, max, onValue, ...props }: Props) {
  return <input {...props} role="spinbutton" type="text" inputMode="numeric" pattern="[0-9]*"
    value={value} aria-valuemin={1} aria-valuemax={max} aria-valuenow={value ? Number(value) : undefined}
    onChange={e => {
      const next = e.target.value
      if (!/^\d*$/.test(next)) return
      e.target.setCustomValidity(next && (+next < 1 || +next > max) ? `请输入 1 到 ${max} 之间的整数` : '')
      onValue(next)
    }}
    onKeyDown={e => {
      if (e.nativeEvent.isComposing || !['ArrowUp', 'ArrowDown'].includes(e.key)) return
      e.preventDefault()
      e.currentTarget.setCustomValidity('')
      onValue(String(Math.max(1, Math.min(max, Number(value) + (e.key === 'ArrowUp' ? 1 : -1)))))
    }} />
}
