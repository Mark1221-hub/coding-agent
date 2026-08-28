import { create } from 'zustand'
import type { ToolSnapshot } from '../services/api'

export interface ChatMessage {
  id: string
  type: 'user' | 'assistant' | 'event' | 'error' | 'tool'
  content: string
  tool?: ToolSnapshot
  timestamp: number
}

interface MessageState {
  messages: ChatMessage[]
  lastStatusMessage: string
  addUserMessage: (content: string) => void
  addTextMessage: (text: string, messageId: string) => void
  addStatusMessage: (status: string) => void
  addErrorMessage: (content: string) => void
  addToolMessage: (tool: ToolSnapshot) => void
  removeMessage: (id: string) => void
  removeLastEventMessage: () => void
  clearMessages: () => void
  setLastStatusMessage: (status: string) => void
  hydrate: (messages: ChatMessage[]) => void
}

export const useMessageStore = create<MessageState>((set, get) => ({
  messages: [],
  lastStatusMessage: '',

  addUserMessage: (content) => {
    set((state) => ({
      messages: [
        ...state.messages,
        { id: `user-${Date.now()}`, type: 'user', content, timestamp: Date.now() },
      ],
    }))
  },

  addTextMessage: (text, messageId) => {
    set((state) => {
      const last = state.messages[state.messages.length - 1]
      const canMerge = last && last.type === 'assistant' && last.id === messageId
      if (canMerge) {
        const updated = [...state.messages]
        updated[updated.length - 1] = { ...last, content: text, timestamp: Date.now() }
        return { messages: updated }
      }
      return {
        messages: [
          ...state.messages,
          { id: messageId, type: 'assistant', content: text, timestamp: Date.now() },
        ],
      }
    })
  },

  addStatusMessage: (status) => {
    const { lastStatusMessage } = get()
    if (status === lastStatusMessage) return
    set((state) => ({
      messages: [
        ...state.messages,
        {
          id: `event-${Date.now()}-${Math.random()}`,
          type: 'event',
          content: status,
          timestamp: Date.now(),
        },
      ],
      lastStatusMessage: status,
    }))
  },

  addErrorMessage: (content) => {
    set((state) => ({
      messages: [
        ...state.messages,
        {
          id: `error-${Date.now()}-${Math.random()}`,
          type: 'error',
          content,
          timestamp: Date.now(),
        },
      ],
    }))
  },

  addToolMessage: (tool) => {
    set((state) => ({
      messages: [
        ...state.messages,
        {
          id: `tool-${Date.now()}-${Math.random()}`,
          type: 'tool',
          content: tool.name,
          tool,
          timestamp: Date.now(),
        },
      ],
    }))
  },

  removeMessage: (id) => {
    set((state) => ({ messages: state.messages.filter((m) => m.id !== id) }))
  },

  removeLastEventMessage: () => {
    set((state) => {
      const last = state.messages[state.messages.length - 1]
      if (last && last.type === 'event' && last.content.includes('...')) {
        return { messages: state.messages.slice(0, -1) }
      }
      return state
    })
  },

  clearMessages: () => {
    set({ messages: [], lastStatusMessage: '' })
  },

  setLastStatusMessage: (status) => {
    set({ lastStatusMessage: status })
  },

  hydrate: (messages) => {
    set({ messages, lastStatusMessage: '' })
  },
}))

