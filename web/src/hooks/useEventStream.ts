import { useEffect, useMemo, useState } from 'react'
import { createEventStream } from '../services/eventStream'
import type {
  MessagePartUpdatedProperties,
  SessionErrorProperties,
  ToolDiffProperties,
} from '../services/types'
import { useSessionStore } from '../stores/sessionStore'
import { useMessageStore } from '../stores/messageStore'
import { useChangesStore } from '../stores/changesStore'

export function useEventStream() {
  const [hasReceivedFirstEvent, setHasReceivedFirstEvent] = useState(false)
  const [isLoading, setIsLoading] = useState(false)

  const eventStream = useMemo(() => createEventStream(), [])
  const { sessionId, setIdle } = useSessionStore()
  const {
    addStatusMessage,
    addTextMessage,
    addErrorMessage,
    addToolMessage,
    removeLastEventMessage,
    setLastStatusMessage,
  } = useMessageStore()
  const { add: addChange } = useChangesStore()

  useEffect(() => {
    eventStream.connect()

    const offPart = eventStream.subscribe(
      'message.part.updated',
      (data: MessagePartUpdatedProperties) => {
        setHasReceivedFirstEvent(true)
        const part = data.part as {
          type?: string
          text?: string
          tool?: string
          state?: {
            status?: string
            args?: Record<string, unknown>
            result?: string
            error?: string
          }
        }
        if (part.type === 'text' && part.text?.trim()) {
          addTextMessage(part.text, data.messageID)
        } else if (part.type === 'tool' && part.state) {
          const ok = part.state.status === 'completed'
          addToolMessage({
            name: part.tool || 'tool',
            ok,
            args: part.state.args,
            output: ok ? part.state.result : part.state.error,
          })
          addStatusMessage(ok ? `✓ ${part.tool} completed` : `✗ ${part.tool} failed`)
        }
      },
    )

    const offDiff = eventStream.subscribe('tool.diff', (data: ToolDiffProperties) => {
      addChange({
        tool: data.tool,
        ok: data.ok,
        diff: data.diff || '',
        output: data.output,
        args: data.args,
      })
    })

    const offError = eventStream.subscribe('session.error', (data: SessionErrorProperties) => {
      addErrorMessage(data.error.data.message)
    })

    const offIdle = eventStream.subscribe('session.idle', (data: { sessionID: string }) => {
      if (data.sessionID === sessionId) {
        setIdle(true)
        setIsLoading(false)
        removeLastEventMessage()
        setLastStatusMessage('')
      }
    })

    return () => {
      offPart()
      offDiff()
      offError()
      offIdle()
      eventStream.disconnect()
    }
  }, [
    eventStream,
    sessionId,
    setIdle,
    addTextMessage,
    addStatusMessage,
    addErrorMessage,
    addToolMessage,
    addChange,
    removeLastEventMessage,
    setLastStatusMessage,
  ])

  return {
    hasReceivedFirstEvent,
    setHasReceivedFirstEvent,
    isLoading,
    setIsLoading,
  }
}
