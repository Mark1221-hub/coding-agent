import type { AssistantMessagePart, StreamEvent } from './types'
import { logger } from '../lib/logger'

/* ================= 原始事件 → UI StreamEvent 翻译 ================= */

interface RawEvent {
  session?: string
  type?: string
  [key: string]: unknown
}

const sessionCounters = new Map<string, { turn: number; assistantEmitted: boolean; toolSeq: number }>()
let cachedWorkspace = ''
let workspacePromise: Promise<string> | null = null

const getWorkspace = (): Promise<string> => {
  if (cachedWorkspace) return Promise.resolve(cachedWorkspace)
  if (!workspacePromise) {
    workspacePromise = fetch('/api/config')
      .then((r) => r.json())
      .then((data: { workspace?: string }) => {
        cachedWorkspace = data.workspace || ''
        return cachedWorkspace
      })
      .catch(() => '')
  }
  return workspacePromise
}

const assistantMetadata = (
  sessionID: string,
  created: number,
  cwd: string,
  completed?: number,
) => ({
  time: { created, completed },
  sessionID,
  tool: {} as Record<string, never>,
  assistant: {
    system: [] as string[],
    modelID: '',
    providerID: '',
    path: { cwd, root: cwd },
    cost: 0,
    tokens: { input: 0, output: 0, reasoning: 0, cache: { read: 0, write: 0 } },
  },
})

const translateRaw = (raw: RawEvent): StreamEvent[] => {
  const sessionID = String(raw.session || 'default')
  const counter = sessionCounters.get(sessionID) || { turn: 0, assistantEmitted: false, toolSeq: 0 }
  sessionCounters.set(sessionID, counter)
  const ts = Math.floor((Number(raw.ts) || Date.now()) / 1000)
  const events: StreamEvent[] = []
  const assistantId = () => `a-${counter.turn}`

  const ensureAssistant = (): string => {
    const id = assistantId()
    if (!counter.assistantEmitted) {
      counter.assistantEmitted = true
      events.push({
        type: 'message.updated',
        properties: {
          info: {
            id,
            role: 'assistant',
            parts: [],
            metadata: assistantMetadata(sessionID, ts, cachedWorkspace),
          },
        },
      })
    }
    return id
  }

  const partEvent = (messageID: string, part: AssistantMessagePart) => {
    events.push({
      type: 'message.part.updated',
      properties: {
        part: { ...part, sessionID, messageID } as AssistantMessagePart,
        sessionID,
        messageID,
      },
    })
  }

  switch (raw.type) {
    case 'user':
      counter.turn += 1
      counter.assistantEmitted = false
      counter.toolSeq = 0
      break
    case 'llm':
      ensureAssistant()
      break
    case 'tool': {
      const id = ensureAssistant()
      counter.toolSeq += 1
      const ok = !!raw.ok
      const args = (raw.arguments || {}) as Record<string, unknown>
      const output = raw.output ? String(raw.output) : undefined
      const state = ok
        ? { status: 'completed' as const, args, result: output }
        : { status: 'error' as const, args, error: output || '执行失败' }
      partEvent(id, {
        id: `t-${counter.turn}-${counter.toolSeq}`,
        type: 'tool',
        tool: String(raw.name || 'tool'),
        state,
      })
      if (raw.diff) {
        events.push({
          type: 'tool.diff',
          properties: {
            sessionID,
            tool: String(raw.name || 'tool'),
            ok,
            args,
            output,
            diff: String(raw.diff),
          },
        })
      }
      break
    }
    case 'final': {
      const id = ensureAssistant()
      partEvent(id, {
        id: `${id}-text`,
        sessionID,
        messageID: id,
        type: 'text',
        text: String(raw.content || ''),
      })
      events.push({
        type: 'message.updated',
        properties: {
          info: {
            id,
            role: 'assistant',
            parts: [],
            metadata: assistantMetadata(sessionID, ts, cachedWorkspace, ts),
          },
        },
      })
      break
    }
    case 'error':
      events.push({
        type: 'session.error',
        properties: {
          error: { name: 'UnknownError', data: { message: String(raw.message || '发生错误') } },
        },
      })
      break
    case 'done':
      events.push({ type: 'session.idle', properties: { sessionID } })
      break
  }
  return events
}

/* ================= EventStream 服务 ================= */

// Event listener type
type EventListener<T = unknown> = (data: T) => void

// EventStream service for handling Server-Sent Events
export class EventStreamService {
  private eventSource: EventSource | null = null
  private listeners: Map<string, EventListener[]> = new Map()
  private reconnectAttempts = 0
  private maxReconnectAttempts = 5
  private reconnectDelay = 1000
  private baseUrl: string

  constructor(baseUrl: string = '') {
    this.baseUrl = baseUrl || (import.meta.env.VITE_API_BASE_URL || '')
    
    // Expose debug object globally in development
    if (import.meta.env.DEV) {
      (window as any).__eventStreamDebug = this
    }
  }

  // Connect to the event stream
  connect(): void {
    if (this.eventSource) {
      this.disconnect()
    }

    const url = `${this.baseUrl}/api/stream`
    this.eventSource = new EventSource(url)

    this.eventSource.onopen = () => {
      // console.log('✅ EventSource connected to:', url)
      // console.log('📡 Connection state:', this.eventSource?.readyState)
      // console.log('🎯 Active listeners:', Array.from(this.listeners.keys()))
      this.reconnectAttempts = 0
    }

    this.eventSource.onmessage = (event) => {
      try {
        const raw: RawEvent = JSON.parse(event.data)
        void getWorkspace().then(() => {
          translateRaw(raw).forEach((data) => {
            logger.debug('📨 Received event:', data.type, data.properties)
            this.handleEvent(data)
          })
        })
      } catch (error) {
        logger.error('Failed to parse event data:', error)
      }
    }

    this.eventSource.onerror = (error) => {
      logger.error('EventSource error:', error)
      this.handleReconnect()
    }
  }

  // Disconnect from the event stream
  disconnect(): void {
    if (this.eventSource) {
      this.eventSource.close()
      this.eventSource = null
    }
    this.listeners.clear()
    this.reconnectAttempts = 0
  }

  // Subscribe to specific event types
  subscribe<T = unknown>(eventType: string, callback: EventListener<T>): () => void {
    if (!this.listeners.has(eventType)) {
      this.listeners.set(eventType, [])
    }
    
    this.listeners.get(eventType)!.push(callback as EventListener)
    // console.log(`🔔 Subscribed to '${eventType}' (${this.listeners.get(eventType)!.length} listeners)`)

    // Return unsubscribe function
    return () => {
      const callbacks = this.listeners.get(eventType)
      if (callbacks) {
        const index = callbacks.indexOf(callback as EventListener)
        if (index > -1) {
          callbacks.splice(index, 1)
          // console.log(`🔕 Unsubscribed from '${eventType}' (${callbacks.length} listeners remaining)`)
        }
      }
    }
  }

  // Handle incoming events
  private handleEvent(event: StreamEvent): void {
    const callbacks = this.listeners.get(event.type)
    if (callbacks) {
      callbacks.forEach(callback => {
        try {
          callback(event.properties)
        } catch (error) {
          logger.error(`Error in event callback for ${event.type}:`, error)
        }
      })
    }
  }

  // Handle reconnection logic
  private handleReconnect(): void {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      logger.error('Max reconnection attempts reached')
      return
    }

    this.reconnectAttempts++
    const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1)

    logger.info(`Attempting to reconnect in ${delay}ms (attempt ${this.reconnectAttempts})`)
    
    setTimeout(() => {
      this.connect()
    }, delay)
  }

  // Get connection state
  get isConnected(): boolean {
    return this.eventSource?.readyState === EventSource.OPEN
  }

  get connectionState(): number {
    return this.eventSource?.readyState ?? EventSource.CLOSED
  }

  // Debug methods
  getDebugInfo() {
    return {
      isConnected: this.isConnected,
      connectionState: this.connectionState,
      url: this.eventSource?.url,
      listeners: Object.fromEntries(
        Array.from(this.listeners.entries()).map(([key, callbacks]) => [
          key, 
          callbacks.length
        ])
      ),
      reconnectAttempts: this.reconnectAttempts
    }
  }
}

// Functional API for event streaming
export const createEventStream = (baseUrl?: string): EventStreamService => {
  return new EventStreamService(baseUrl)
}

// Hook-friendly event stream utilities
export const subscribeToMessageUpdates = (
  eventStream: EventStreamService,
  callback: EventListener
) => {
  return eventStream.subscribe('message.updated', callback)
}

export const subscribeToMessagePartUpdates = (
  eventStream: EventStreamService,
  callback: EventListener
) => {
  return eventStream.subscribe('message.part.updated', callback)
}

export const subscribeToSessionErrors = (
  eventStream: EventStreamService,
  callback: EventListener
) => {
  return eventStream.subscribe('session.error', callback)
}

export const subscribeToSessionIdle = (
  eventStream: EventStreamService,
  callback: EventListener
) => {
  return eventStream.subscribe('session.idle', callback)
}

// Default export
export default EventStreamService
