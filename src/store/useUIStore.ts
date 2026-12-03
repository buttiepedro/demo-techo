import { create } from 'zustand'

export type NotificationTone = 'error' | 'warning' | 'success' | 'info'
export interface Notification {
  id: string
  message: string
  tone: NotificationTone
}

interface UIState {
  pending: number
  notifications: Notification[]
  beginRequest: () => () => void
  notify: (message: string, tone?: NotificationTone) => void
  dismiss: (id: string) => void
  clearNotifications: () => void
}

export const useUIStore = create<UIState>((set) => ({
  pending: 0,
  notifications: [],
  beginRequest: () => {
    set((state) => ({ pending: state.pending + 1 }))
    let finished = false
    return () => {
      if (finished) return
      finished = true
      set((state) => ({ pending: state.pending - 1 }))
    }
  },
  notify: (message, tone = 'error') => {
    if (!message.trim()) return
    set((state) => state.notifications.some((n) => n.message === message && n.tone === tone)
      ? state
      : { notifications: [...state.notifications, { id: crypto.randomUUID(), message, tone }] })
  },
  dismiss: (id) => set((state) => ({ notifications: state.notifications.filter((n) => n.id !== id) })),
  clearNotifications: () => set({ notifications: [] }),
}))
