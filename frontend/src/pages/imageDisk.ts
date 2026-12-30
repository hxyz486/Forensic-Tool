import { API_BASE } from '../localApi'

export type Session = {
  session_id: string
  image_path: string
  drive_letter: string
  size: number
  format: string
  volumes: { folder: string; number: number; filesystem: string; size: number }[]
}
export type Status = { dokan: boolean; available_drives: string[]; mounted: Session[] }
export type Entry = { name: string; directory: boolean; size: number; modified: number }
export type Listing = { items: Entry[]; more: boolean }
export function sizeLabel(size: number) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB']
  let index = 0
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index++ }
  return `${size.toFixed(index ? 1 : 0)} ${units[index]}`
}

export async function disk<T>(op: string, data?: object): Promise<T> {
  const response = await fetch(`${API_BASE}/api/disk/${op}`, data ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  } : { cache: 'no-store' })
  const result = await response.json()
  if (!response.ok) throw new Error(result.detail || '镜像操作失败')
  return result
}
