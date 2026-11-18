import { useAuthStore } from '../store/useAuthStore'

let renovacion: Promise<boolean> | null = null

export async function solicitarApi<T>(ruta: string, init?: RequestInit): Promise<T> {
  const { token, refreshAccessToken } = useAuthStore.getState()
  const enviar = (accessToken: string | null) => fetch(`/api${ruta}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${accessToken}`,
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
    },
  })
  let res = await enviar(token)
  if (res.status === 401 && !init?.signal?.aborted) {
    if (useAuthStore.getState().token === token) {
      renovacion ??= refreshAccessToken().finally(() => { renovacion = null })
      await renovacion
    }
    if (useAuthStore.getState().token) res = await enviar(useAuthStore.getState().token)
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    throw new Error(data?.error ?? `No se pudo completar la operación (${res.status}).`)
  }
  return res.json()
}
