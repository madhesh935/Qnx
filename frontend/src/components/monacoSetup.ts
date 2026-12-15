// Bundle Monaco locally (no CDN) so the desktop app works offline.
import { loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor'
import EditorWorker from 'monaco-editor/editor/editor.worker?worker'

;(self as any).MonacoEnvironment = { getWorker: () => new EditorWorker() }
loader.config({ monaco })
export { monaco }

export function languageFor(path: string): string {
  const p = path.toLowerCase()
  if (/\.(c|h)$/.test(p)) return 'c'
  if (/\.(cpp|cc|cxx|hpp|ino|hh)$/.test(p)) return 'cpp'
  if (p.endsWith('.json')) return 'json'
  if (p.endsWith('.md')) return 'markdown'
  if (p.endsWith('.py')) return 'python'
  if (p.endsWith('.sh')) return 'shell'
  if (p.endsWith('.bat')) return 'bat'
  if (p.endsWith('makefile') || p.endsWith('.mk')) return 'plaintext'
  return 'plaintext'
}
