import { create } from 'zustand'
import {
  getWorkspaces,
  openWorkspace,
  removeWorkspace,
  type WorkspaceItem,
} from '../services/api'
import { useSessionStore } from './sessionStore'

interface WorkspaceState {
  current: string
  history: WorkspaceItem[]
  load: () => Promise<void>
  open: (path: string) => Promise<string | null>
  remove: (path: string) => Promise<void>
}

export const useWorkspaceStore = create<WorkspaceState>((set, get) => ({
  current: '',
  history: [],

  load: async () => {
    try {
      const data = await getWorkspaces()
      set({ current: data.current, history: data.history })
    } catch {
      /* 静默 */
    }
  },

  open: async (path) => {
    try {
      await openWorkspace(path)
      await get().load()
      useSessionStore.getState().resetWorkspace()
      void useSessionStore.getState().initializeSession()
      return null
    } catch (error) {
      return error instanceof Error ? error.message : String(error)
    }
  },

  remove: async (path) => {
    try {
      await removeWorkspace(path)
      await get().load()
    } catch {
      /* 静默 */
    }
  },
}))

