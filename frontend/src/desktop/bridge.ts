import { invoke, isTauri } from '@tauri-apps/api/core'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { open, save, type DialogFilter } from '@tauri-apps/plugin-dialog'
import { setDesktopDialogs, setLocalApiBase } from '../localApi'

const filters: Record<string, DialogFilter[]> = {
  image: [{ name: '图片', extensions: ['jpg', 'jpeg', 'png', 'bmp', 'gif', 'webp', 'tif', 'tiff', 'avif'] }, { name: '所有文件', extensions: ['*'] }],
  sql: [{ name: 'SQL / TXT', extensions: ['sql', 'txt'] }, { name: '所有文件', extensions: ['*'] }],
  disk: [{ name: '磁盘镜像', extensions: ['e01', 'ex01', 's01', 'l01', 'raw', 'img', 'dd', '001', 'vmdk', 'vhd', 'vhdx', 'vdi', 'qcow', 'qcow2', 'aff', 'aff4', 'iso'] }, { name: '所有文件', extensions: ['*'] }],
}

async function pickFile(kind = 'any') {
  return await open({ multiple: false, filters: filters[kind] }) ?? ''
}

async function setTheme(theme: string) {
  if (!isTauri()) return false
  await getCurrentWindow().setTheme(theme === 'dark' ? 'dark' : 'light')
  return true
}

if (isTauri()) setDesktopDialogs({
  choose_file: pickFile,
  choose_any_file: () => pickFile(),
  choose_folder: async () => await open({ directory: true, multiple: false }) ?? '',
  choose_save_file: async (defaultName = 'output.jpg') => await save({ defaultPath: defaultName || 'output.jpg' }) ?? '',
  set_window_theme: setTheme,
})

let startup: Promise<string> | undefined

export function connectLocalBackend() {
  if (!isTauri()) return Promise.reject(new Error('请在 HXY 桌面窗口中打开这个工具'))
  startup ??= invoke<string>('start_local_backend').then(base => {
    setLocalApiBase(base)
    return base
  }).finally(() => { startup = undefined })
  return startup
}

export function applyWindowTheme(theme: 'light' | 'dark') {
  void setTheme(theme).catch(() => {})
}
