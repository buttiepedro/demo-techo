import { useState } from 'react'
import { User, Mail, Lock, CheckCircle2, AlertCircle, X } from 'lucide-react'
import { useAuthStore } from '../store/useAuthStore'

export function PerfilModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const { user, token, checkAuth } = useAuthStore()

  const [nombre, setNombre] = useState(user?.nombre || '')
  const [email, setEmail] = useState(user?.email || '')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')

  const [savingPerfil, setSavingPerfil] = useState(false)
  const [savingPass, setSavingPass] = useState(false)
  const [msgPerfil, setMsgPerfil] = useState<{ tipo: 'ok' | 'err'; text: string } | null>(null)
  const [msgPass, setMsgPass] = useState<{ tipo: 'ok' | 'err'; text: string } | null>(null)

  if (!isOpen || !user) return null

  const handleUpdateProfile = async (e: React.FormEvent) => {
    e.preventDefault()
    setSavingPerfil(true)
    setMsgPerfil(null)

    try {
      const res = await fetch('/api/users/profile', {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ nombre, email }),
      })
      const data = await res.json()
      if (res.ok) {
        setMsgPerfil({ tipo: 'ok', text: 'Datos personales actualizados correctamente' })
        checkAuth()
      } else {
        setMsgPerfil({ tipo: 'err', text: data.error || 'Error al actualizar perfil' })
      }
    } catch {
      setMsgPerfil({ tipo: 'err', text: 'Error de conexión con el servidor' })
    } finally {
      setSavingPerfil(false)
    }
  }

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!currentPassword || !newPassword) return

    setSavingPass(true)
    setMsgPass(null)

    try {
      const res = await fetch('/api/auth/change-password', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ currentPassword, newPassword }),
      })
      const data = await res.json()
      if (res.ok) {
        setMsgPass({ tipo: 'ok', text: 'Contraseña cambiada exitosamente' })
        setCurrentPassword('')
        setNewPassword('')
      } else {
        setMsgPass({ tipo: 'err', text: data.error || 'Error al cambiar contraseña' })
      }
    } catch {
      setMsgPass({ tipo: 'err', text: 'Error de conexión' })
    } finally {
      setSavingPass(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <h3 className="text-lg font-bold text-slate-900">Mi Perfil</h3>
            <p className="text-xs text-slate-500">Editá tus datos de contacto y credenciales de acceso</p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 space-y-6">
          {/* Form Datos Personales */}
          <form onSubmit={handleUpdateProfile} className="space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">Datos Personales</h4>

            {msgPerfil && (
              <div
                className={`flex items-center gap-2 rounded-xl p-3 text-xs ${
                  msgPerfil.tipo === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
                }`}
              >
                {msgPerfil.tipo === 'ok' ? <CheckCircle2 className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
                <span>{msgPerfil.text}</span>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-700">Nombre completo</label>
              <div className="relative mt-1">
                <User className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  required
                  value={nombre}
                  onChange={(e) => setNombre(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700">Correo electrónico</label>
              <div className="relative mt-1">
                <Mail className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                />
              </div>
            </div>

            <div className="flex justify-end pt-1">
              <button
                type="submit"
                disabled={savingPerfil}
                className="rounded-xl bg-brand-900 px-4 py-2 text-xs font-semibold text-white transition hover:bg-brand-800 disabled:opacity-50"
              >
                {savingPerfil ? 'Guardando…' : 'Guardar Datos'}
              </button>
            </div>
          </form>

          {/* Form Contraseña */}
          <form onSubmit={handleChangePassword} className="border-t border-slate-100 pt-5 space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">Cambiar Contraseña</h4>

            {msgPass && (
              <div
                className={`flex items-center gap-2 rounded-xl p-3 text-xs ${
                  msgPass.tipo === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
                }`}
              >
                {msgPass.tipo === 'ok' ? <CheckCircle2 className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
                <span>{msgPass.text}</span>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Contraseña actual</label>
                <div className="relative mt-1">
                  <Lock className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    type="password"
                    required
                    placeholder="••••••••"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700">Nueva contraseña</label>
                <div className="relative mt-1">
                  <Lock className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    type="password"
                    required
                    placeholder="Mínimo 6 caracteres"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                  />
                </div>
              </div>
            </div>

            <div className="flex justify-end pt-1">
              <button
                type="submit"
                disabled={savingPass}
                className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                {savingPass ? 'Actualizando…' : 'Actualizar Contraseña'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  )
}
