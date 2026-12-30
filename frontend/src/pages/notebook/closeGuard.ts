let save: (() => Promise<boolean>) | undefined

export function registerNotebookGuard(handler: () => Promise<boolean>) {
  save = handler
  return () => { if (save === handler) save = undefined }
}

export async function canCloseNotebook() {
  return !save || await save()
}
