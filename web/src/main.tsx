import '@fontsource-variable/bricolage-grotesque/wght.css'
import '@fontsource-variable/geist/wght.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { Failure } from './ui/Failure'
import './styles.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Failure>
      <App />
    </Failure>
  </StrictMode>,
)
