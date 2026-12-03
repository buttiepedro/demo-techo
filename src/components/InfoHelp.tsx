import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Info, X } from 'lucide-react'

function HelpDialog({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  const close = () => {
    ref.current?.close()
    onClose()
  }
  return createPortal(<dialog ref={ref} aria-labelledby={id}
    onKeyDown={(event) => { if (event.key === 'Escape') event.stopPropagation() }}
    onCancel={(event) => { event.preventDefault(); close() }}
    onClick={(event) => { if (event.target === event.currentTarget) close() }}
    className="help-dialog m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-xl rounded-2xl border border-slate-200 bg-white p-0 text-slate-700 shadow-2xl backdrop:bg-slate-950/50">
    <div className="bg-white p-6 sm:p-7">
      <div className="mb-5 flex items-start justify-between gap-5">
        <h2 id={id} className="text-base font-semibold text-slate-900">{title}</h2>
        <button type="button" onClick={close} aria-label="Cerrar ayuda" className="-mr-1 -mt-1 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100">
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      </div>
      <div className="help-content space-y-3 text-sm leading-7 text-slate-600">{children}</div>
    </div>
  </dialog>, document.body)
}

export function InfoHelp({ title, children }: { title: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return <>
    <button type="button" aria-label={`Información: ${title}`} aria-haspopup="dialog" onClick={() => setOpen(true)}
      className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-slate-400 transition hover:bg-brand-50 hover:text-brand-700">
      <Info aria-hidden="true" className="h-4 w-4" />
    </button>
    {open && <HelpDialog title={title} onClose={() => setOpen(false)}>{children}</HelpDialog>}
  </>
}
