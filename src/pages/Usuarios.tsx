import { useState, useEffect } from 'react'
import { Select } from '../components/Select'
import {
  Users,
  UserPlus,
  Edit2,
  CheckCircle2,
  XCircle,
  Shield,
  Search,
  Lock,
  Mail,
  User as UserIcon,
} from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, CardHeader } from '../components/ui'
import { useAuthStore, ROL_LABEL, type Rol, type User } from '../store/useAuthStore'
import { Alert, LoadingState } from '../components/Feedback'

export default function Usuarios() {
  const { user: currentUser, token } = useAuthStore()

  const [usuarios, setUsuarios] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [busqueda, setBusqueda] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [okMsg, setOkMsg] = useState<string | null>(null)

  // Modal de Crear / Editar
  const [modalAbierto, setModalAbierto] = useState(false)
  const [usuarioEditando, setUsuarioEditando] = useState<User | null>(null)
  const [formNombre, setFormNombre] = useState('')
  const [formEmail, setFormEmail] = useState('')
  const [formPassword, setFormPassword] = useState('')
  const [formRol, setFormRol] = useState<Rol>('microcreditos')
  const [guardando, setGuardando] = useState(false)
  const [cambiandoEstado, setCambiandoEstado] = useState<number | null>(null)

  const cargarUsuarios = async () => {
    setLoading(true)
    try {
      const res = await fetch('/api/users', {
        headers: { Authorization: `Bearer ${token}` },
      })
      const data = await res.json()
      if (res.ok) {
        setUsuarios(data.users)
      } else {
        setError(data.error || 'Error al cargar usuarios')
      }
    } catch {
      setError('No se pudo conectar con el servidor')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    cargarUsuarios()
  }, [])

  const abrirCrear = () => {
    setUsuarioEditando(null)
    setFormNombre('')
    setFormEmail('')
    setFormPassword('')
    setFormRol('microcreditos')
    setModalAbierto(true)
  }

  const abrirEditar = (u: User) => {
    setUsuarioEditando(u)
    setFormNombre(u.nombre)
    setFormEmail(u.email)
    setFormPassword('')
    setFormRol(u.rol)
    setModalAbierto(true)
  }

  const handleGuardar = async (e: React.FormEvent) => {
    e.preventDefault()
    setGuardando(true)
    setError(null)

    try {
      if (usuarioEditando) {
        // Actualizar
        const payload: Record<string, string> = {
          nombre: formNombre,
          email: formEmail,
          rol: formRol,
        }
        if (formPassword) payload.password = formPassword

        const res = await fetch(`/api/users/${usuarioEditando.id}`, {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify(payload),
        })
        const data = await res.json()
        if (res.ok) {
          setOkMsg(`Usuario ${formNombre} actualizado con éxito`)
          setModalAbierto(false)
          cargarUsuarios()
        } else {
          setError(data.error || 'Error al actualizar usuario')
        }
      } else {
        // Crear
        const res = await fetch('/api/users', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            nombre: formNombre,
            email: formEmail,
            password: formPassword,
            rol: formRol,
          }),
        })
        const data = await res.json()
        if (res.ok) {
          setOkMsg(`Usuario ${formNombre} creado exitosamente`)
          setModalAbierto(false)
          cargarUsuarios()
        } else {
          setError(data.error || 'Error al crear usuario')
        }
      }
    } catch {
      setError('Error al procesar la solicitud')
    } finally {
      setGuardando(false)
      setTimeout(() => setOkMsg(null), 4000)
    }
  }

  const toggleEstado = async (u: User) => {
    if (u.id === currentUser?.id) {
      setError('No podés desactivar tu propio usuario en sesión')
      return
    }

    setCambiandoEstado(u.id)
    try {
      const res = await fetch(`/api/users/${u.id}/toggle-status`, {
        method: 'PATCH',
        headers: { Authorization: `Bearer ${token}` },
      })
      const data = await res.json()
      if (res.ok) {
        setOkMsg(data.message)
        cargarUsuarios()
      } else {
        setError(data.error)
      }
    } catch {
      setError('Error al cambiar el estado del usuario')
    } finally {
      setCambiandoEstado(null)
    }
  }

  const filtrados = usuarios.filter(
    (u) =>
      u.nombre.toLowerCase().includes(busqueda.toLowerCase()) ||
      u.email.toLowerCase().includes(busqueda.toLowerCase()),
  )

  return (
    <div>
      <PageHeader
        title="Gestión de Usuarios y Accesos"
        subtitle="Administrá las cuentas de los ejecutivos y responsables del sistema TECHO"
        actions={
          <Button onClick={abrirCrear}>
            <UserPlus className="h-4 w-4" />
            Nuevo Usuario
          </Button>
        }
      />

      <Alert message={error ?? ''} />
      <Alert message={okMsg ?? ''} tone="success" />

      {/* Buscador */}
      <Card className="mb-5 p-4">
        <div className="relative max-w-md">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            placeholder="Buscar por nombre o correo…"
            value={busqueda}
            onChange={(e) => setBusqueda(e.target.value)}
            className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-4 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
          />
        </div>
      </Card>

      {/* Tabla de Usuarios */}
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50/70 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-5 py-3.5">Usuario</th>
                <th className="px-5 py-3.5">Correo</th>
                <th className="px-5 py-3.5">Rol</th>
                <th className="px-5 py-3.5">Estado</th>
                <th className="px-5 py-3.5 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody className={loading ? 'divide-y divide-slate-100' : 'content-enter divide-y divide-slate-100'}>
              {loading ? (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-slate-400">
                    <LoadingState text="Cargando usuarios…" />
                  </td>
                </tr>
              ) : filtrados.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-slate-400">
                    No se encontraron usuarios
                  </td>
                </tr>
              ) : (
                filtrados.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/50">
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-3">
                        <span
                          className={`flex h-8 w-8 items-center justify-center rounded-full font-semibold ${
                            u.rol === 'admin'
                              ? 'bg-blue-100 text-blue-700 ring-1 ring-blue-300'
                              : 'bg-amber-100 text-amber-700 ring-1 ring-amber-300'
                          }`}
                        >
                          {u.nombre.charAt(0)}
                        </span>
                        <div>
                          <div className="font-semibold text-slate-900">{u.nombre}</div>
                          {u.id === currentUser?.id && (
                            <span className="text-[10px] font-medium text-brand-600">(Tu cuenta)</span>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-4 text-slate-600">{u.email}</td>
                    <td className="px-5 py-4">
                      {u.rol === 'admin' ? (
                        <Badge tone="bg-blue-50 text-blue-700 ring-blue-300">
                          {ROL_LABEL[u.rol]}
                        </Badge>
                      ) : (
                        <Badge tone="bg-orange-50 text-orange-700 ring-orange-300">
                          {ROL_LABEL[u.rol]}
                        </Badge>
                      )}
                    </td>
                    <td className="px-5 py-4">
                      {u.activo ? (
                        <Badge tone="bg-emerald-50 text-emerald-700 ring-emerald-300">
                          Activo
                        </Badge>
                      ) : (
                        <Badge tone="bg-rose-50 text-rose-700 ring-rose-300">
                          Inactivo
                        </Badge>
                      )}
                    </td>
                    <td className="px-5 py-4 text-right">
                      <div className="flex items-center justify-end gap-2">
                        <button
                          onClick={() => abrirEditar(u)}
                          disabled={cambiandoEstado !== null}
                          className="flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
                        >
                          <Edit2 className="h-3.5 w-3.5" />
                          Editar
                        </button>

                        {u.id !== currentUser?.id && (
                          <Button size="sm" variant="ghost"
                            loading={cambiandoEstado === u.id}
                            disabled={cambiandoEstado !== null}
                            onClick={() => toggleEstado(u)}
                            className={`flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                              u.activo
                                ? 'text-rose-600 hover:bg-rose-50'
                                : 'text-emerald-700 hover:bg-emerald-50'
                            }`}
                          >
                            {u.activo ? (
                              <>
                                <XCircle className="h-3.5 w-3.5" />
                                Desactivar
                              </>
                            ) : (
                              <>
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Activar
                              </>
                            )}
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Modal Crear / Editar */}
      {modalAbierto && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div role="dialog" aria-modal="true" aria-labelledby="titulo-usuario" className="max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
            <h3 id="titulo-usuario" className="text-lg font-bold text-slate-900">
              {usuarioEditando ? `Editar Usuario: ${usuarioEditando.nombre}` : 'Nuevo Usuario'}
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              {usuarioEditando
                ? 'Modificá los datos o restablecé la contraseña del usuario'
                : 'Completá los datos para registrar un nuevo integrante del equipo'}
            </p>

            <form onSubmit={handleGuardar} className="mt-4 space-y-3.5">
              <div>
                <label htmlFor="usuario-nombre" className="block text-xs font-semibold text-slate-700">Nombre completo</label>
                <div className="relative mt-1">
                  <UserIcon className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    id="usuario-nombre" disabled={guardando}
                    type="text"
                    required
                    placeholder="Ej. Rodrigo Pérez"
                    value={formNombre}
                    onChange={(e) => setFormNombre(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="usuario-email" className="block text-xs font-semibold text-slate-700">Correo institucional</label>
                <div className="relative mt-1">
                  <Mail className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    id="usuario-email" disabled={guardando}
                    type="email"
                    required
                    placeholder="ejemplo@techo.org"
                    value={formEmail}
                    onChange={(e) => setFormEmail(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700">Rol</label>
                <Select aria-label="Rol" disabled={guardando}
                  value={formRol}
                  onChange={(e) => {
                    const rol = e.target.value
                    if (rol === 'admin' || rol === 'ventas' || rol === 'microcreditos') setFormRol(rol)
                  }}
                  className="mt-1 w-full rounded-xl border border-slate-300 bg-white py-2 px-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                >
                  <option value="ventas">Ventas</option>
                  <option value="microcreditos">Microcreditos</option>
                  <option value="admin">Admin</option>
                </Select>
              </div>

              <div>
                <label htmlFor="usuario-password" className="block text-xs font-semibold text-slate-700">
                  {usuarioEditando ? 'Nueva contraseña (opcional)' : 'Contraseña inicial'}
                </label>
                <div className="relative mt-1">
                  <Lock className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    id="usuario-password" disabled={guardando}
                    type="password"
                    required={!usuarioEditando}
                    placeholder={usuarioEditando ? 'Dejar vacío para no modificar' : 'Mínimo 6 caracteres'}
                    value={formPassword}
                    onChange={(e) => setFormPassword(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                  />
                </div>
              </div>

              <div className="mt-6 flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  disabled={guardando}
                  onClick={() => setModalAbierto(false)}
                  className="rounded-xl px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <Button
                  type="submit"
                  loading={guardando}
                  className="rounded-xl bg-brand-900 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:opacity-50"
                >
                  {guardando ? 'Guardando…' : usuarioEditando ? 'Guardar Cambios' : 'Crear Usuario'}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
