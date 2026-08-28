import { useState, useEffect, useCallback, useRef } from 'react'
import { useSessionStore } from '../stores/sessionStore'
import { useMessageStore } from '../stores/messageStore'
import { useChangesStore } from '../stores/changesStore'
import { useWorkspaceStore } from '../stores/workspaceStore'
import { useEventStream } from './useEventStream'
import { useMessageHandling } from './useMessageHandling'
import { getSessionHistory, type HistoryMessage } from '../services/api'

export function useChatSession() {
  const [selectedMode, setSelectedMode] = useState<string>('build')

  const {
    sessionId,
    sessions,
    isInitializing,
    error: sessionError,
    initializeSession,
    selectSession,
    createNewSession,
    removeSession,
    refreshSessions,
  } = useSessionStore()
  const { addErrorMessage, hydrate } = useMessageStore()
  const { hydrate: hydrateChanges } = useChangesStore()
  const { hasReceivedFirstEvent, setHasReceivedFirstEvent, isLoading, setIsLoading } =
    useEventStream()
  const { handleMessageSubmit } = useMessageHandling()
  const lastLoaded = useRef<string | null>(null)
  const workspaceCurrent = useWorkspaceStore((s) => s.current)

  // 切换工作区后清空历史加载缓存，确保重新拉取新工作区的会话
  useEffect(() => {
    lastLoaded.current = null
  }, [workspaceCurrent])

  useEffect(() => {
    void initializeSession()
  }, [initializeSession])

  useEffect(() => {
    if (sessionError) addErrorMessage(sessionError)
  }, [sessionError, addErrorMessage])

  // 切换会话时恢复历史（消息 + 变更）
  useEffect(() => {
    if (!sessionId) return
    if (lastLoaded.current === sessionId) return
    lastLoaded.current = sessionId
    let cancelled = false
    void getSessionHistory(sessionId).then((msgs: HistoryMessage[]) => {
      if (cancelled) return
      hydrate(msgs)
      hydrateChanges(
        msgs
          .filter(
            (m): m is HistoryMessage & { tool: NonNullable<HistoryMessage['tool']> } =>
              m.type === 'tool' && !!m.tool?.diff,
          )
          .map((m, i) => ({
            id: `h-${i}`,
            tool: m.tool.name,
            ok: m.tool.ok,
            diff: m.tool.diff!,
            output: m.tool.output,
            args: m.tool.args,
            timestamp: m.timestamp,
          })),
      )
    })
    return () => {
      cancelled = true
    }
  }, [sessionId, hydrate, hydrateChanges])

  const submitMessage = useCallback(
    async (userInput: string, mode?: string) => {
      await handleMessageSubmit(
        userInput,
        mode || selectedMode,
        isLoading,
        setIsLoading,
        hasReceivedFirstEvent,
        setHasReceivedFirstEvent,
      )
    },
    [
      handleMessageSubmit,
      selectedMode,
      isLoading,
      setIsLoading,
      hasReceivedFirstEvent,
      setHasReceivedFirstEvent,
    ],
  )

  return {
    sessionId,
    sessions,
    isInitializing,
    isLoading,
    selectedMode,
    setSelectedMode,
    submitMessage,
    selectSession,
    createNewSession,
    removeSession,
    refreshSessions,
    isDisabled: isLoading || !sessionId || isInitializing,
  }
}
