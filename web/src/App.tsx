import { useEffect, useMemo, useState } from 'react'
import { useChatSession } from './hooks/useChatSession'
import { useWorkspaceStore } from './stores/workspaceStore'
import { Sidebar } from './components/Sidebar'
import { ChatHeader } from './components/ChatHeader'
import { Transcript } from './components/Transcript'
import { Composer } from './components/Composer'
import { Dock } from './components/Dock'
import { stopCurrentRun } from './services/api'

function App() {
  const {
    sessionId,
    sessions,
    isInitializing,
    isLoading,
    submitMessage,
    selectSession,
    createNewSession,
    removeSession,
    isDisabled,
  } = useChatSession()
  const [dockOpen, setDockOpen] = useState(true)
  const workspaceCurrent = useWorkspaceStore((s) => s.current)

  useEffect(() => {
    void useWorkspaceStore.getState().load()
  }, [])

  const workspaceName = useMemo(() => {
    const ws = workspaceCurrent || ''
    return ws.split(/[\\/]/).filter(Boolean).pop() || '选择工作区'
  }, [workspaceCurrent])

  const activeTitle = useMemo(
    () => sessions.find((s) => s.id === sessionId)?.title || 'coding-agent',
    [sessions, sessionId],
  )

  return (
    <div className="h-full flex bg-surface text-foreground overflow-hidden">
      <Sidebar
        activeId={sessionId}
        onSelect={selectSession}
        onCreate={() => void createNewSession()}
        onDelete={(id) => void removeSession(id)}
        workspaceName={workspaceName}
      />
      <main className="flex-1 flex flex-col min-w-0 min-h-0 bg-surface">
        <ChatHeader
          title={activeTitle}
          isLoading={isLoading}
          dockOpen={dockOpen}
          onToggleDock={() => setDockOpen((v) => !v)}
        />
        <Transcript />
        <Composer
          onSubmit={(t) => void submitMessage(t)}
          onStop={() => void stopCurrentRun()}
          disabled={isDisabled}
          isLoading={isLoading}
          isInitializing={isInitializing}
        />
      </main>
      <Dock open={dockOpen} onClose={() => setDockOpen(false)} workspace={workspaceCurrent} />
    </div>
  )
}

export default App
