import { useEffect, useId, useLayoutEffect, useRef, useState, type SelectHTMLAttributes } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown } from 'lucide-react'
import { cn } from '../lib/cn'
import { inputClass } from './ui'

type SelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, 'multiple' | 'size'> & {
  'aria-label': string
}

interface Opcion {
  valor: string
  texto: string
  deshabilitada: boolean
}

export function Select({ children, className, 'aria-label': label, ...props }: SelectProps) {
  const id = useId()
  const nativo = useRef<HTMLSelectElement>(null)
  const boton = useRef<HTMLButtonElement>(null)
  const lista = useRef<HTMLUListElement>(null)
  const busqueda = useRef({ texto: '', fecha: 0 })
  const [opciones, setOpciones] = useState<Opcion[]>([])
  const [seleccionado, setSeleccionado] = useState('')
  const [abierto, setAbierto] = useState(false)
  const [activo, setActivo] = useState(-1)
  const [invalido, setInvalido] = useState(false)
  const [posicion, setPosicion] = useState({ top: 0, left: 0, width: 0, maxHeight: 256, transform: '' })

  // El control nativo conserva los eventos, los formularios y la validación required.
  useLayoutEffect(() => {
    const select = nativo.current
    if (!select) return
    setOpciones(Array.from(select.options, (opcion) => ({
      valor: opcion.value, texto: opcion.label, deshabilitada: opcion.disabled,
    })))
    setSeleccionado(select.value)
    if (select.matches(':disabled')) setAbierto(false)
  }, [children, props.value, props.disabled])

  useLayoutEffect(() => {
    if (!abierto) return
    const posicionar = () => {
      const rect = boton.current?.getBoundingClientRect()
      if (!rect) return
      const abajo = window.innerHeight - rect.bottom - 12
      const arriba = rect.top - 12
      const haciaArriba = abajo < 160 && arriba > abajo
      const alto = Math.min(256, Math.max(80, haciaArriba ? arriba : abajo))
      const width = Math.min(rect.width, window.innerWidth - 16)
      setPosicion({
        top: haciaArriba ? rect.top - 4 : rect.bottom + 4,
        left: Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)),
        width, maxHeight: alto, transform: haciaArriba ? 'translateY(-100%)' : '',
      })
    }
    posicionar()
    window.addEventListener('resize', posicionar)
    window.addEventListener('scroll', posicionar, true)
    return () => {
      window.removeEventListener('resize', posicionar)
      window.removeEventListener('scroll', posicionar, true)
    }
  }, [abierto])

  useEffect(() => {
    if (!abierto) return
    const cerrar = (evento: PointerEvent) => {
      if (evento.target instanceof Node && !boton.current?.contains(evento.target) && !lista.current?.contains(evento.target)) {
        setAbierto(false)
      }
    }
    document.addEventListener('pointerdown', cerrar)
    return () => document.removeEventListener('pointerdown', cerrar)
  }, [abierto])

  useLayoutEffect(() => {
    if (abierto && activo >= 0) lista.current?.children.item(activo)?.scrollIntoView({ block: 'nearest' })
  }, [activo, abierto])

  const abrir = () => {
    if (nativo.current?.matches(':disabled')) return
    setActivo(opciones.findIndex((opcion) => opcion.valor === seleccionado && !opcion.deshabilitada))
    busqueda.current = { texto: '', fecha: 0 }
    setAbierto(true)
  }

  const elegir = (indice: number) => {
    const select = nativo.current
    const opcion = opciones[indice]
    if (!select || select.matches(':disabled') || !opcion || opcion.deshabilitada) return
    select.value = opcion.valor
    setSeleccionado(opcion.valor)
    setInvalido(false)
    setAbierto(false)
    if (seleccionado !== opcion.valor) select.dispatchEvent(new Event('change', { bubbles: true }))
    boton.current?.focus()
  }

  const mover = (direccion: number) => {
    let indice = activo < 0 && direccion < 0 ? 0 : activo
    for (let pasos = 0; pasos < opciones.length; pasos++) {
      indice = (indice + direccion + opciones.length) % opciones.length
      if (!opciones[indice].deshabilitada) { setActivo(indice); break }
    }
  }

  return (
    <span className="relative block min-w-0">
      <select {...props} ref={nativo} aria-label={label} aria-hidden="true" tabIndex={-1}
        className="pointer-events-none absolute h-px w-px opacity-0"
        onFocus={() => boton.current?.focus()}
        onInvalid={(evento) => {
          evento.preventDefault()
          props.onInvalid?.(evento)
          setInvalido(true)
          boton.current?.focus()
          abrir()
        }}>{children}</select>
      <button ref={boton} type="button" role="combobox" aria-label={label}
        aria-haspopup="listbox" aria-expanded={abierto} aria-controls={abierto ? `${id}-opciones` : undefined}
        aria-activedescendant={abierto && activo >= 0 ? `${id}-opcion-${activo}` : undefined}
        aria-required={props.required} aria-invalid={invalido || undefined}
        aria-describedby={invalido ? `${id}-error` : props['aria-describedby']}
        disabled={props.disabled}
        className={cn(inputClass, className, 'flex items-center justify-between gap-3 text-left disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400', invalido && 'border-rose-400')}
        onClick={() => abierto ? setAbierto(false) : abrir()}
        onBlur={() => setAbierto(false)}
        onKeyDown={(evento) => {
          if (evento.key === 'Escape') {
            if (abierto) { evento.preventDefault(); evento.stopPropagation(); setAbierto(false) }
          } else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(evento.key)) {
            evento.preventDefault()
            if (!abierto) { abrir(); return }
            if (evento.key === 'Home') setActivo(opciones.findIndex((opcion) => !opcion.deshabilitada))
            else if (evento.key === 'End') setActivo(opciones.reduce((ultimo, opcion, indice) => opcion.deshabilitada ? ultimo : indice, -1))
            else mover(evento.key === 'ArrowDown' ? 1 : -1)
          } else if (evento.key === 'Enter' || evento.key === ' ') {
            evento.preventDefault()
            if (abierto) elegir(activo)
            else abrir()
          } else if (evento.key.length === 1 && !evento.ctrlKey && !evento.metaKey && !evento.altKey) {
            evento.preventDefault()
            const texto = Date.now() - busqueda.current.fecha > 700 ? evento.key : busqueda.current.texto + evento.key
            busqueda.current = { texto, fecha: Date.now() }
            if (!abierto) setAbierto(true)
            const indice = opciones.findIndex((opcion) => !opcion.deshabilitada && opcion.texto.toLocaleLowerCase().startsWith(texto.toLocaleLowerCase()))
            if (indice >= 0) setActivo(indice)
          }
        }}>
        <span className="min-w-0 flex-1 break-words">{opciones.find((opcion) => opcion.valor === seleccionado)?.texto ?? 'Seleccionar…'}</span>
        <ChevronDown aria-hidden="true" className={cn('h-4 w-4 shrink-0 text-slate-400 transition-transform', abierto && 'rotate-180')} />
      </button>
      {invalido && <span id={`${id}-error`} className="mt-1 block text-xs text-rose-700">Seleccioná una opción.</span>}
      {abierto && createPortal(
        <ul ref={lista} id={`${id}-opciones`} role="listbox" aria-label={label} style={posicion}
          className="fixed z-[100] overflow-y-auto overscroll-contain rounded-xl border border-slate-200 bg-white py-1 shadow-lg"
          onMouseDown={(evento) => evento.preventDefault()}>
          {opciones.map((opcion, indice) => (
            <li key={`${opcion.valor}-${indice}`} id={`${id}-opcion-${indice}`} role="option"
              aria-selected={opcion.valor === seleccionado} aria-disabled={opcion.deshabilitada || undefined}
              className={cn('flex items-start gap-2 px-3 py-2.5 text-sm',
                opcion.deshabilitada ? 'cursor-not-allowed text-slate-300' : 'cursor-pointer text-slate-700 hover:bg-slate-50',
                activo === indice && !opcion.deshabilitada && 'bg-brand-50 text-brand-800')}
              onClick={() => elegir(indice)}>
              <span className="min-w-0 flex-1 break-words">{opcion.texto}</span>
              {opcion.valor === seleccionado && <Check aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />}
            </li>
          ))}
        </ul>, document.body,
      )}
    </span>
  )
}
