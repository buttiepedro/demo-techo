import { useEffect, useId, useRef, useState } from 'react'
import { CheckCircle2, Loader2, Search, UserRound } from 'lucide-react'
import { buscarContactos, type ContactoOdoo } from '../lib/ventas'
import { mensajeError } from '../lib/cobranzas'
import { inputClass } from './ui'

export function ContactoSelector({
  value,
  onChange,
}: {
  value: ContactoOdoo | null
  onChange: (contacto: ContactoOdoo | null) => void
}) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const lista = useRef<HTMLUListElement>(null)
  const [busqueda, setBusqueda] = useState('')
  const [contactos, setContactos] = useState<ContactoOdoo[]>([])
  const [abierto, setAbierto] = useState(false)
  const [activo, setActivo] = useState(-1)
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const termino = busqueda.trim()

  useEffect(() => {
    if (abierto && activo >= 0) lista.current?.children.item(activo)?.scrollIntoView({ block: 'nearest' })
  }, [activo, abierto])

  useEffect(() => {
    if (value || !abierto || termino.length < 2) return
    const controller = new AbortController()
    setCargando(true)
    setError('')
    setContactos([])
    setActivo(-1)
    const timer = setTimeout(() => {
      buscarContactos(termino, controller.signal).then((datos) => {
        if (!controller.signal.aborted) setContactos(datos.contactos)
      }).catch((causa: unknown) => {
        if (!controller.signal.aborted) setError(mensajeError(causa))
      }).finally(() => {
        if (!controller.signal.aborted) setCargando(false)
      })
    }, 300)
    return () => { clearTimeout(timer); controller.abort() }
  }, [termino, abierto, value, revision])

  const seleccionar = (contacto: ContactoOdoo) => {
    onChange(contacto)
    setAbierto(false)
    setBusqueda('')
    setContactos([])
    setActivo(-1)
  }

  return (
    <div>
      <label htmlFor={`${id}-buscar`} className="mb-1 block text-xs font-medium text-slate-600">Familia / Contacto</label>
      {value ? (
        <div className="flex items-center gap-3 rounded-xl border border-brand-200 bg-brand-50 p-3">
          <div className="rounded-full bg-white p-2 text-brand-600"><UserRound className="h-5 w-5" /></div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5 text-xs font-medium text-brand-700">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" /> Contacto seleccionado
            </div>
            <p className="break-words text-sm font-semibold text-slate-800">{value.name}</p>
            {value.vat && <p className="text-xs text-slate-600">DNI / CUIT: {value.vat}</p>}
            {value.phone && <p className="text-xs text-slate-600">Tel.: {value.phone}</p>}
          </div>
          <button type="button" className="shrink-0 rounded-lg px-2 py-1 text-xs font-semibold text-brand-700 hover:bg-brand-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500"
            onClick={() => {
              onChange(null)
              setBusqueda('')
              setAbierto(true)
              requestAnimationFrame(() => input.current?.focus())
            }}>Cambiar</button>
        </div>
      ) : (
        <div className="relative" onBlur={(evento) => {
          if (!evento.currentTarget.contains(evento.relatedTarget)) setAbierto(false)
        }}>
          <div className="relative">
            <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input ref={input} id={`${id}-buscar`} role="combobox" autoComplete="off"
              aria-autocomplete="list" aria-expanded={abierto} aria-controls={`${id}-resultados`}
              aria-describedby={`${id}-ayuda`}
              aria-activedescendant={abierto && activo >= 0 ? `${id}-opcion-${activo}` : undefined}
              className={`${inputClass} pl-9 pr-9`} value={busqueda} placeholder="Buscar por nombre o DNI / CUIT…"
              onFocus={() => setAbierto(true)}
              onChange={(evento) => {
                setBusqueda(evento.target.value)
                setContactos([])
                setActivo(-1)
                setError('')
                setCargando(evento.target.value.trim().length >= 2)
                setAbierto(true)
              }}
              onKeyDown={(evento) => {
                if (evento.key === 'Escape') { setAbierto(false); setActivo(-1) }
                if (evento.key === 'ArrowDown' || evento.key === 'ArrowUp') {
                  evento.preventDefault()
                  setAbierto(true)
                  setActivo((anterior) => {
                    if (!contactos.length) return -1
                    if (anterior < 0) return evento.key === 'ArrowDown' ? 0 : contactos.length - 1
                    return (anterior + (evento.key === 'ArrowDown' ? 1 : -1) + contactos.length) % contactos.length
                  })
                }
                if (evento.key === 'Enter') {
                  evento.preventDefault()
                  if (abierto && activo >= 0 && contactos[activo]) seleccionar(contactos[activo])
                }
              }} />
            {!value && abierto && termino.length >= 2 && cargando && <Loader2 aria-hidden="true" className="pointer-events-none absolute right-3 top-2.5 h-4 w-4 animate-spin text-brand-600" />}
          </div>
          {abierto && (
            <div className="absolute z-30 mt-1 w-full overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
              <div role="status" className="border-b border-slate-100 px-3 py-2 text-xs text-slate-500">
                {termino.length < 2 ? 'Escribí al menos 2 caracteres para buscar en Odoo.'
                  : cargando ? 'Buscando contactos en Odoo…'
                  : error ? 'No se pudo completar la búsqueda.'
                  : contactos.length ? `${contactos.length === 50 ? 'Primeras 50' : contactos.length} coincidencias · Elegí un contacto`
                  : 'No encontramos contactos con esos datos. Probá otro nombre o DNI / CUIT.'}
              </div>
              {error && termino.length >= 2 && <div className="p-3 text-xs">
                <p role="alert" className="mb-2 text-rose-700">{error}</p>
                <button type="button" className="font-semibold text-brand-700 hover:underline" onClick={() => setRevision((n) => n + 1)}>Volver a buscar</button>
              </div>}
              <ul ref={lista} id={`${id}-resultados`} role="listbox" aria-label="Contactos de Odoo" aria-busy={cargando}
                className="max-h-64 overflow-y-auto">
                {!cargando && !error && termino.length >= 2 && contactos.map((contacto, indice) => (
                  <li key={contacto.id} id={`${id}-opcion-${indice}`} role="option" aria-selected={activo === indice}
                    className={`flex cursor-pointer items-start gap-2.5 px-3 py-3 ${activo === indice ? 'bg-brand-50' : 'hover:bg-slate-50'}`}
                    onMouseDown={(evento) => evento.preventDefault()}
                    onClick={() => seleccionar(contacto)}>
                    <UserRound aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                    <div className="min-w-0">
                      <p className="break-words text-sm font-medium text-slate-800">{contacto.name}</p>
                      <p className="text-xs text-slate-500">
                        {contacto.vat ? `DNI / CUIT: ${contacto.vat}` : 'Sin DNI / CUIT registrado'}
                        {contacto.phone && ` · ${contacto.phone}`}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
      <p id={`${id}-ayuda`} className="mt-1.5 text-xs text-slate-500">
        {value ? 'Datos del contacto existente en Odoo.' : 'Buscá y elegí una coincidencia. No se crean contactos nuevos.'}
      </p>
    </div>
  )
}
