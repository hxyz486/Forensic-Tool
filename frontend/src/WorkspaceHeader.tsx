import { createContext, useContext, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

const DesktopActions = createContext<HTMLDivElement | null | undefined>(undefined)

export function WorkspaceHeader({ actions, legacy }: { actions?: ReactNode; legacy: (actions: ReactNode) => ReactNode }) {
  const target = useContext(DesktopActions)
  if (target === undefined) return <>{legacy(actions)}</>
  return target && actions ? createPortal(actions, target) : null
}

export function WorkspaceFrame({ title, description, icon, children }: { title: string; description: string; icon: ReactNode; children: ReactNode }) {
  const [actions, setActions] = useState<HTMLDivElement | null>(null)
  return <DesktopActions.Provider value={actions}>
    <article className="desk-workbench" aria-label={title}>
      <header className="desk-workbench-header">
        <span className="desk-tool-symbol" aria-hidden="true">{icon}</span>
        <div className="desk-workbench-title"><h1>{title}</h1><p>{description}</p></div>
        <div className="desk-workbench-actions" ref={setActions} />
      </header>
      <div className="desk-workbench-body">{children}</div>
    </article>
  </DesktopActions.Provider>
}
