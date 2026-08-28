import { create } from 'zustand'
import { createSession, deleteSession, listSessions } from '../services/api'
import type { Session } from '../services/types'

interface SessionState {
  sessionId: string | null
  sessions: Session[]
  isInitializing: boolean
  error: string | null
  isIdle: boolean
  initializeSession: () => Promise<void>
  refreshSessions: () => Promise<void>
  selectSession: (id: string) => void
  createNewSession: () => Promise<string | null>
  removeSession: (id: string) => Promise<void>
  resetWorkspace: () => void
  setIdle: (idle: boolean) => void
}

export const useSessionStore = create<SessionState>((set, get) => ({
  sessionId: null,
  sessions: [],
  isInitializing: false,
  error: null,
  isIdle: false,

  initializeSession: async () => {
    const { sessionId, isInitializing } = get()
    if (sessionId || isInitializing) return
    set({ isInitializing: true, error: null })
    try {
      const sessions = await listSessions()
      sessions.sort((a, b) => b.time.updated - a.time.updated)
      if (sessions.length > 0) {
        set({ sessions, sessionId: sessions[0]!.id, isInitializing: false })
      } else {
        const session = await createSession()
        set({ sessions: [session], sessionId: session.id, isInitializing: false })
      }
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : String(error),
        isInitializing: false,
      })
    }
  },

  refreshSessions: async () => {
    try {
      const sessions = await listSessions()
      sessions.sort((a, b) => b.time.updated - a.time.updated)
      set({ sessions })
    } catch {
      /* 刷新失败静默 */
    }
  },

  selectSession: (id) => {
    set({ sessionId: id, isIdle: false })
  },

  createNewSession: async () => {
    try {
      const session = await createSession()
      set((state) => ({
        sessions: [session, ...state.sessions],
        sessionId: session.id,
        isIdle: false,
      }))
      return session.id
    } catch (error) {
      set({ error: error instanceof Error ? error.message : String(error) })
      return null
    }
  },

  removeSession: async (id) => {
    await deleteSession(id)
    const { sessions, sessionId } = get()
    const rest = sessions.filter((s) => s.id !== id)
    let nextId = sessionId
    if (sessionId === id) {
      nextId = rest.length > 0 ? rest[0]!.id : null
      if (!nextId) {
        const created = await createSession()
        rest.unshift(created)
        nextId = created.id
      }
    }
    set({ sessions: rest, sessionId: nextId })
  },

  resetWorkspace: () => {
    set({ sessionId: null, sessions: [], isInitializing: false, error: null, isIdle: false })
  },

  setIdle: (idle) => {
    set({ isIdle: idle })
  },
}))
