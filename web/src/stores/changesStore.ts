import { create } from 'zustand'

export interface ChangeItem {
  id: string
  tool: string
  ok: boolean
  diff: string
  output?: string
  args?: Record<string, unknown>
  timestamp: number
}

interface ChangesState {
  items: ChangeItem[]
  add: (item: Omit<ChangeItem, 'id' | 'timestamp'>) => void
  hydrate: (items: ChangeItem[]) => void
  clear: () => void
}

export const useChangesStore = create<ChangesState>((set) => ({
  items: [],

  add: (item) => {
    set((state) => ({
      items: [
        ...state.items,
        { ...item, id: `diff-${Date.now()}-${Math.random()}`, timestamp: Date.now() },
      ],
    }))
  },

  hydrate: (items) => {
    set({ items })
  },

  clear: () => {
    set({ items: [] })
  },
}))
