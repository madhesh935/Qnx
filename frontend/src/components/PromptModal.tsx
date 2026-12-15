import { useState } from 'react'
import { Btn, Field, Modal } from './ui'

/** Electron has no window.prompt(); this is the replacement. */
export function PromptModal({ title, label, initial = '', onSubmit, onClose }: { title: string; label: string; initial?: string; onSubmit: (v: string) => void; onClose: () => void }) {
  const [v, setV] = useState(initial)
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); if (v.trim()) onSubmit(v.trim()) }}>
        <Field label={label}><input autoFocus className="inp mono" value={v} onChange={(e) => setV(e.target.value)} /></Field>
        <div className="mt-4 flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn primary type="submit">OK</Btn></div>
      </form>
    </Modal>
  )
}
