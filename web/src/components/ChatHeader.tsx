import { Loader2, PanelRight } from 'lucide-react'
import { ModelSelect } from './ModelSelect'
import { cn } from '../lib/utils'

interface ChatHeaderProps {
  title: string
  isLoading: boolean
  dockOpen: boolean
  onToggleDock: () => void
}

export function ChatHeader({ title, isLoading, dockOpen, onToggleDock }: ChatHeaderProps) {
  return (
    <header className="flex items-center gap-3 h-11 px-4 border-b border-border bg-surface flex-none">
      <h1 className="text-sm font-semibold truncate">{title}</h1>
      <div className="ml-auto flex items-center gap-2">
        {isLoading && <Loader2 className="h-4 w-4 animate-spin text-accent" />}
        <ModelSelect />
        <button
          type="button"
          title="切换右侧面板"
          onClick={onToggleDock}
          className={cn(
            'h-8 w-8 flex items-center justify-center rounded-md border border-border transition-colors',
            dockOpen ? 'bg-selection text-foreground' : 'text-muted hover:bg-surface-raised',
          )}
        >
          <PanelRight className="h-4 w-4" />
        </button>
      </div>
    </header>
  )
}

