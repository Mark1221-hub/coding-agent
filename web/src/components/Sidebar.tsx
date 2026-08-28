import { useMemo, useState } from 'react'
import { ChevronsUpDown, FolderOpen, MessageSquare, Plus, Search, Trash2 } from 'lucide-react'
import { useSessionStore } from '../stores/sessionStore'
import { cn } from '../lib/utils'
import { WorkspaceSwitcher } from './WorkspaceSwitcher'

interface SidebarProps {
  activeId: string | null
  onSelect: (id: string) => void
  onCreate: () => void
  onDelete: (id: string) => void
  workspaceName: string
}

export function Sidebar({ activeId, onSelect, onCreate, onDelete, workspaceName }: SidebarProps) {
  const sessions = useSessionStore((s) => s.sessions)
  const [query, setQuery] = useState('')
  const [switcherOpen, setSwitcherOpen] = useState(false)
  const filtered = useMemo(
    () =>
      sessions.filter((s) => s.title.toLowerCase().includes(query.trim().toLowerCase())),
    [sessions, query],
  )

  return (
    <aside className="w-64 flex-none flex flex-col bg-sidebar border-r border-border min-h-0">
      <button
        type="button"
        onClick={() => setSwitcherOpen(true)}
        className="px-3 h-11 flex items-center gap-2 border-b border-border hover:bg-surface-raised transition-colors"
        title="切换工作区"
      >
        <FolderOpen className="h-4 w-4 text-muted flex-none" />
        <span className="text-sm font-medium truncate" title={workspaceName}>
          {workspaceName}
        </span>
        <ChevronsUpDown className="h-3.5 w-3.5 text-muted ml-auto flex-none" />
      </button>

      <div className="p-3 space-y-2">
        <button
          type="button"
          onClick={onCreate}
          className="w-full h-8 flex items-center justify-center gap-1.5 rounded-md bg-surface-raised border border-border text-sm text-foreground hover:bg-surface-overlay transition-colors"
        >
          <Plus className="h-4 w-4" />
          新会话
        </button>
        <div className="relative">
          <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted pointer-events-none" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索会话…"
            className="w-full h-8 pl-7 pr-2 rounded-md bg-surface-raised border border-border text-sm outline-none focus:border-accent"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-2 pb-2 space-y-0.5">
        {filtered.map((s) => (
          <div
            key={s.id}
            className={cn(
              'group flex items-center gap-2 px-2 h-9 rounded-md cursor-pointer text-sm border border-transparent transition-colors',
              s.id === activeId
                ? 'bg-selection text-foreground border-border'
                : 'text-muted hover:bg-surface-raised hover:text-foreground',
            )}
            onClick={() => onSelect(s.id)}
          >
            <MessageSquare className="h-3.5 w-3.5 flex-none" />
            <span className="flex-1 truncate">{s.title}</span>
            <button
              type="button"
              title="删除会话"
              className="opacity-0 group-hover:opacity-100 text-muted hover:text-danger transition-opacity"
              onClick={(e) => {
                e.stopPropagation()
                onDelete(s.id)
              }}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
        {filtered.length === 0 && (
          <p className="px-2 py-3 text-xs text-muted">暂无会话，点击“新会话”开始</p>
        )}
      </div>
      <WorkspaceSwitcher open={switcherOpen} onClose={() => setSwitcherOpen(false)} />
    </aside>
  )
}
