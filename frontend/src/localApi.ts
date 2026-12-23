export let API_BASE = ''

export function setLocalApiBase(base: string) {
  API_BASE = base
}

export type NativeDialogs = {
  choose_file?: (kind?: string) => Promise<string> | string
  choose_any_file?: () => Promise<string> | string
  choose_folder?: () => Promise<string> | string
  choose_save_file?: (defaultName?: string) => Promise<string> | string
  set_window_theme?: (theme: string) => Promise<boolean> | boolean
}

let desktopDialogs: NativeDialogs | undefined

export function setDesktopDialogs(dialogs: NativeDialogs) {
  desktopDialogs = dialogs
}

export async function waitForNativeApi(): Promise<NativeDialogs | null> {
  return desktopDialogs ?? null
}
