import { useAuthStore } from '../store/useAuthStore'
import { useUIStore } from '../store/useUIStore'

let renovacion: Promise<boolean> | null = null

export class ErrorApi extends Error {
  constructor(message: string, public readonly status: number) {
    super(message)
  }
}

export async function solicitarApi<T>(ruta: string, init?: RequestInit): Promise<T> {
  const res = await solicitarRespuestaApi(ruta, init)
  return res.json()
}

export async function descargarArchivo(ruta: string, nombre: string): Promise<void> {
  const respuesta = await solicitarRespuestaApi(ruta)
  const blob = await respuesta.blob()
  const url = URL.createObjectURL(blob)
  const enlace = document.createElement('a')
  enlace.href = url
  enlace.download = nombre
  enlace.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export async function solicitarRespuestaApi(ruta: string, init?: RequestInit): Promise<Response> {
  const finish = useUIStore.getState().beginRequest()
  try {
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
      throw new ErrorApi(data?.error ?? data?.msg ?? `No se pudo completar la operación (${res.status}).`, res.status)
    }
    return res
  } catch (error: unknown) {
    if (!init?.signal?.aborted && !(error instanceof DOMException && error.name === 'AbortError')) {
      useUIStore.getState().notify(error instanceof Error ? error.message : 'No se pudo completar la solicitud.')
    }
    throw error
  } finally {
    finish()
  }
}
