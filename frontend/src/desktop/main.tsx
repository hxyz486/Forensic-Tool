import './smoothCaret.js'
import React from 'react'
import { createRoot } from 'react-dom/client'
import '../tool-pages.css'
import './desktop.css'
import './workspace.css'
import DesktopApp from './DesktopApp'

createRoot(document.getElementById('root')!).render(
  <React.StrictMode><DesktopApp /></React.StrictMode>,
)
