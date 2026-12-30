import { lazy, memo } from 'react'
import type { ToolId } from './catalog'

const CoordinateLocator = lazy(() => import('../pages/CoordinateLocator'))
const ZeroWidthStego = lazy(() => import('../pages/ZeroWidthStego'))
const ToolboxUtilities = lazy(() => import('../pages/ToolboxUtilities'))
const OfflineTranslator = lazy(() => import('../pages/OfflineTranslator'))
const Jigsaw = lazy(() => import('../pages/全流程拼图'))
const ImageMount = lazy(() => import('../pages/ImageMount'))
const Notebook = lazy(() => import('../pages/笔记本'))
const Chat = lazy(() => import('../pages/HXY_Chat'))
const GlobalSearch = lazy(() => import('../pages/GlobalSearch'))
const MCP = lazy(() => import('../pages/MCPService'))

function ExistingTool({ id, active, onBack, theme }: { id: ToolId; active: boolean; onBack: () => void; theme: 'light' | 'dark' }) {
  switch (id) {
    case 'coordinates': return <CoordinateLocator onBack={onBack} />
    case 'zero-width': return <ZeroWidthStego onBack={onBack} />
    case 'translate': return <OfflineTranslator onBack={onBack} />
    case 'jigsaw': return <Jigsaw onBack={onBack} />
    case 'aim-mount': return <ImageMount active={active} onBack={onBack} />
    case 'notebook': return <Notebook active={active} onBack={onBack} />
    case 'group-chat': return <Chat onBack={onBack} mode="group" desktopTheme={theme} />
    case 'single-chat': return <Chat onBack={onBack} mode="single" desktopTheme={theme} />
    case 'global-search': return <GlobalSearch onBack={onBack} active={active} />
    case 'mcp': return <MCP onBack={onBack} />
    case 'lsb':
    case 'image-dimensions':
    case 'ocr-barcode':
    case 'exif':
    case 'image-combine':
    case 'gif-extract':
    case 'mnemonic-autocomplete':
      return <ToolboxUtilities onBack={onBack} mode={id} embedded />
    default: return null
  }
}

export default memo(ExistingTool)
