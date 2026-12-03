import { create } from 'zustand'

export type Rol = 'admin' | 'ventas' | 'microcreditos'
export const ROL_LABEL: Record<Rol, string> = {
  admin: 'Admin',
  ventas: 'Ventas',
  microcreditos: 'Microcreditos',
}

export interface User {
  id: number
  nombre: string
  email: string
  rol: Rol
  activo: boolean
}

interface AuthState {
  user: User | null
  token: string | null
  refreshToken: string | null
  loading: boolean
  error: string | null

  login: (email: string, password: string) => Promise<boolean>
  logout: () => Promise<void>
  checkAuth: () => Promise<void>
  refreshAccessToken: () => Promise<boolean>
}

const TOKEN_KEY = 'techo_access_token'
const REFRESH_KEY = 'techo_refresh_token'

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  token: localStorage.getItem(TOKEN_KEY),
  refreshToken: localStorage.getItem(REFRESH_KEY),
  loading: false,
  error: null,

  login: async (email, password) => {
    set({ loading: true, error: null })
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.trim().toLowerCase(), password }),
      })
      const data = await res.json()

      if (!res.ok) {
        set({ loading: false, error: data.error || 'Credenciales inválidas' })
        return false
      }

      localStorage.setItem(TOKEN_KEY, data.token)
      localStorage.setItem(REFRESH_KEY, data.refreshToken)
      set({
        user: data.user,
        token: data.token,
        refreshToken: data.refreshToken,
        loading: false,
        error: null,
      })
      return true
    } catch {
      set({ loading: false, error: 'No se pudo conectar con el servidor de autenticación' })
      return false
    }
  },

  logout: async () => {
    const token = get().token
    if (token) {
      try {
        await fetch('/api/auth/logout', {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
        })
      } catch {
        // Ignorar si falla red
      }
    }
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_KEY)
    set({ user: null, token: null, refreshToken: null, error: null })
  },

  refreshAccessToken: async () => {
    const rToken = get().refreshToken
    if (!rToken) return false

    try {
      const res = await fetch('/api/auth/refresh', {
        method: 'POST',
        headers: { Authorization: `Bearer ${rToken}` },
      })
      if (res.ok) {
        const data = await res.json()
        localStorage.setItem(TOKEN_KEY, data.token)
        set({ token: data.token })
        return true
      }
    } catch {
      // Ignorar
    }

    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_KEY)
    set({ user: null, token: null, refreshToken: null })
    return false
  },

  checkAuth: async () => {
    const token = get().token
    if (!token) {
      set({ loading: false, user: null })
      return
    }

    set({ loading: true })
    try {
      const controller = new AbortController()
      const timeoutId = setTimeout(() => controller.abort(), 4000) // Timeout de 4s para no colgarse

      const res = await fetch('/api/auth/me', {
        headers: { Authorization: `Bearer ${token}` },
        signal: controller.signal,
      })
      clearTimeout(timeoutId)

      if (res.ok) {
        const data = await res.json()
        set({ user: data.user, loading: false })
      } else if (res.status === 401) {
        const renewed = await get().refreshAccessToken()
        if (renewed) {
          const retryRes = await fetch('/api/auth/me', {
            headers: { Authorization: `Bearer ${get().token}` },
          })
          if (retryRes.ok) {
            const data = await retryRes.json()
            set({ user: data.user, loading: false })
            return
          }
        }
        localStorage.removeItem(TOKEN_KEY)
        localStorage.removeItem(REFRESH_KEY)
        set({ user: null, token: null, refreshToken: null, loading: false })
      } else {
        localStorage.removeItem(TOKEN_KEY)
        localStorage.removeItem(REFRESH_KEY)
        set({ user: null, token: null, refreshToken: null, loading: false })
      }
    } catch {
      // Si el backend no responde o da timeout, limpiar token y enviar a login
      localStorage.removeItem(TOKEN_KEY)
      localStorage.removeItem(REFRESH_KEY)
      set({ user: null, token: null, refreshToken: null, loading: false })
    }
  },
}))
