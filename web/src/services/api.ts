/**
 * coding-agent 适配层：把 opencode-web UI 的 API 调用翻译到本地 coding-agent 后端。
 */
import type {
  Session,
  ProvidersResponse,
  Message,
  SendMessageRequest,
  AppError,
  Provider,
} from './types'
import { retryRequest, withTimeout } from '../utils/apiHelpers'
import { API_CONFIG } from '../utils/constants'

const API_BASE_URL = API_CONFIG.BASE_URL

let currentRunId: string | null = null

export const stopCurrentRun = async (): Promise<void> => {
  if (!currentRunId) return
  await apiRequest<{ ok: boolean }>(`/api/stop/${currentRunId}`, { method: 'POST' })
}

const createAppError = async (response: Response): Promise<AppError> => {
  let errorData: Record<string, unknown> = {}
  try {
    errorData = await response.json()
  } catch {
    errorData = { message: response.statusText }
  }
  const message =
    typeof errorData.message === 'string' ? errorData.message : `HTTP ${response.status}`
  const error = new Error(message) as AppError
  error.statusCode = response.status
  error.code = typeof errorData.code === 'string' ? errorData.code : undefined
  error.data = errorData
  return error
}

const apiRequest = async <T>(endpoint: string, options: RequestInit = {}): Promise<T> => {
  const url = `${API_BASE_URL}${endpoint}`
  const defaultOptions: RequestInit = {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
  }
  const makeRequest = async (): Promise<T> => {
    const response = await fetch(url, { ...defaultOptions, ...options })
    if (!response.ok) {
      throw await createAppError(response)
    }
    return response.json()
  }
  return retryRequest(() => withTimeout(makeRequest(), API_CONFIG.TIMEOUT))
}

/* ================= 后端会话映射 ================= */

interface BackendSession {
  name: string
  title?: string
  updated: number
  entries: number
}

const toSession = (s: BackendSession): Session => ({
  id: s.name,
  title: s.title || s.name,
  version: '1',
  time: {
    created: s.updated,
    updated: s.updated,
  },
})

/* ================= Session ================= */

export const createSession = async (): Promise<Session> => {
  const id = `session-${Date.now().toString(36)}`
  const data = await apiRequest<BackendSession>('/api/session', {
    method: 'POST',
    body: JSON.stringify({ id, title: '新会话' }),
  })
  return toSession(data)
}

export const listSessions = async (): Promise<Session[]> => {
  const data = await apiRequest<BackendSession[]>('/api/sessions')
  return data.map(toSession)
}

export const deleteSession = async (sessionId: string): Promise<boolean> => {
  const data = await apiRequest<{ ok: boolean }>('/api/session/delete', {
    method: 'POST',
    body: JSON.stringify({ name: sessionId }),
  })
  return data.ok
}

/* ================= Provider / Model ================= */

const deepseekProvider = (): Provider => ({
  id: 'deepseek',
  name: 'DeepSeek',
  env: ['DEEPSEEK_API_KEY'],
  models: {
    'deepseek-chat': {
      id: 'deepseek-chat',
      name: 'DeepSeek Chat',
      release_date: '',
      attachment: false,
      reasoning: false,
      temperature: true,
      tool_call: true,
      cost: { input: 0.27, output: 1.1 },
      limit: { context: 128000, output: 8192 },
    },
    'deepseek-reasoner': {
      id: 'deepseek-reasoner',
      name: 'DeepSeek Reasoner',
      release_date: '',
      attachment: false,
      reasoning: true,
      temperature: false,
      tool_call: false,
      cost: { input: 0.55, output: 2.19 },
      limit: { context: 64000, output: 8192 },
    },
  },
})

export const getProviders = async (): Promise<ProvidersResponse> => {
  return {
    providers: [deepseekProvider()],
    default: { deepseek: 'deepseek-chat' },
  }
}

/* ================= Message ================= */

export interface ToolSnapshot {
  name: string
  ok: boolean
  elapsed?: number
  output?: string
  diff?: string
  args?: Record<string, unknown>
}

export interface HistoryMessage {
  id: string
  type: 'user' | 'assistant' | 'event' | 'error' | 'tool'
  content: string
  tool?: ToolSnapshot
  timestamp: number
}

interface RawSessionEntry {
  ts?: number
  type?: string
  event?: Record<string, unknown>
}

/** 把后端会话 JSONL 记录翻译为 UI 可展示的历史消息。 */
export const getSessionHistory = async (sessionId: string): Promise<HistoryMessage[]> => {
  const entries = await apiRequest<RawSessionEntry[]>(
    `/api/session/${encodeURIComponent(sessionId)}`,
  )
  const messages: HistoryMessage[] = []
  let turn = 0
  for (const entry of entries) {
    if (entry.type !== 'event' || !entry.event) continue
    const ev = entry.event
    const ts = Math.floor((entry.ts || Date.now() / 1000) as number)
    switch (ev.type) {
      case 'user':
        turn += 1
        messages.push({
          id: `u-${turn}`,
          type: 'user',
          content: String(ev.content ?? ''),
          timestamp: ts,
        })
        break
      case 'final':
        messages.push({
          id: `a-${turn}-text`,
          type: 'assistant',
          content: String(ev.content ?? ''),
          timestamp: ts,
        })
        break
      case 'tool':
        messages.push({
          id: `a-${turn}-t${(ev as { seq?: number }).seq ?? messages.length}`,
          type: 'tool',
          content: String(ev.name ?? 'tool'),
          tool: {
            name: String(ev.name ?? 'tool'),
            ok: !!ev.ok,
            elapsed: Number(ev.elapsed || 0),
            output: ev.output ? String(ev.output) : undefined,
            diff: ev.diff ? String(ev.diff) : undefined,
            args: (ev.arguments || {}) as Record<string, unknown>,
          },
          timestamp: ts,
        })
        break
      case 'error':
        messages.push({
          id: `e-${messages.length}`,
          type: 'error',
          content: String(ev.message || '发生错误'),
          timestamp: ts,
        })
        break
      case 'stop':
        messages.push({
          id: `s-${messages.length}`,
          type: 'event',
          content: String(ev.reason || '已停止'),
          timestamp: ts,
        })
        break
    }
  }
  return messages
}

export const sendMessage = async (
  sessionId: string,
  request: SendMessageRequest,
): Promise<Message> => {
  const task = (request.parts || [])
    .map((p) => (p.type === 'text' ? p.text : ''))
    .filter(Boolean)
    .join('\n')
  if (!task.trim()) {
    throw new Error('任务内容为空')
  }
  const { run_id } = await apiRequest<{ run_id: string }>('/api/chat', {
    method: 'POST',
    body: JSON.stringify({ task, session: sessionId }),
  })
  currentRunId = run_id
  const now = Math.floor(Date.now() / 1000)
  return {
    id: `a-pending-${now}`,
    role: 'assistant',
    parts: [],
    metadata: {
      time: { created: now },
      sessionID: sessionId,
      tool: {},
    },
  }
}

/* ================= App ================= */

export interface FsItem {
  name: string
  type: 'file' | 'directory'
  path: string
  absolute: string
}

export const fsList = async (path = '/'): Promise<FsItem[]> => {
  return apiRequest<FsItem[]>(`/api/fs/list?path=${encodeURIComponent(path)}`)
}

export const fsRead = async (path: string): Promise<string> => {
  const data = await apiRequest<{ content: string }>(
    `/api/fs/read?path=${encodeURIComponent(path)}`,
  )
  return data.content
}

export interface WorkspaceItem {
  path: string
  name: string
  lastOpened: number
}

export interface WorkspacesResponse {
  current: string
  history: WorkspaceItem[]
}

export const getWorkspaces = async (): Promise<WorkspacesResponse> => {
  return apiRequest<WorkspacesResponse>('/api/workspaces')
}

export const openWorkspace = async (path: string): Promise<{ ok: boolean }> => {
  return apiRequest<{ ok: boolean }>('/api/workspace', {
    method: 'POST',
    body: JSON.stringify({ path }),
  })
}

export const removeWorkspace = async (path: string): Promise<{ ok: boolean }> => {
  return apiRequest<{ ok: boolean }>('/api/workspace/remove', {
    method: 'POST',
    body: JSON.stringify({ path }),
  })
}

export interface BrowseItem {
  name: string
  type: 'file' | 'directory'
  path: string
}

export interface BrowseResponse {
  path: string
  parent: string | null
  items: BrowseItem[]
}

export const browseDir = async (path = ''): Promise<BrowseResponse> => {
  const q = path ? `?path=${encodeURIComponent(path)}` : ''
  return apiRequest<BrowseResponse>(`/api/fs/browse${q}`)
}

export interface QuickLocations {
  home: string
  desktop: string | null
  documents: string | null
  downloads: string | null
  drives: string[]
}

export const getQuickLocations = async (): Promise<QuickLocations> => {
  return apiRequest<QuickLocations>('/api/fs/quick')
}

export const getAppInfo = async (): Promise<Record<string, unknown>> =>
  ({} as Record<string, unknown>)

export const initializeApp = async (): Promise<boolean> => true

export const getConfig = async (): Promise<Record<string, unknown>> =>
  ({} as Record<string, unknown>)

export const api = {
  createSession,
  listSessions,
  deleteSession,
  getProviders,
  sendMessage,
  getAppInfo,
  initializeApp,
  getConfig,
}

export default api
