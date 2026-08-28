import { useState, type ReactNode } from 'react'
import { CheckCircle2, ChevronRight, Wrench, XCircle } from 'lucide-react'
import type { ChatMessage } from '../stores/messageStore'
import { cn } from '../lib/utils'

function preClass(): string {
  return 'overflow-x-auto rounded-md bg-muted/40 border border-border p-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap'
}

export function DiffBlock({ diff }: { diff: string }) {
  return (
    <pre className={preClass()}>
      {diff.split('\n').map((line, i) => {
        let cls = 'text-foreground'
        if (line.startsWith('+')) cls = 'text-success'
        else if (line.startsWith('-')) cls = 'text-danger'
        else if (line.startsWith('@') || line.startsWith('diff') || line.startsWith('---') || line.startsWith('+++'))
          cls = 'text-accent'
        return (
          <span key={i} className={cls}>
            {line}
            {'\n'}
          </span>
        )
      })}
    </pre>
  )
}

export function ToolCard({ message }: { message: ChatMessage }) {
  const [open, setOpen] = useState(false)
  const tool = message.tool!
  const hasBody = !!tool.args || !!tool.output || !!tool.diff

  return (
    <div className="w-full max-w-[85%] rounded-lg border border-border bg-surface-raised overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="w-full flex items-center gap-2 px-3 h-9 text-left hover:bg-surface-overlay/50 transition-colors"
      >
        <ChevronRight
          className={cn(
            'h-3.5 w-3.5 text-muted transition-transform flex-none',
            open && 'rotate-90',
          )}
        />
        {tool.ok ? (
          <CheckCircle2 className="h-4 w-4 text-success flex-none" />
        ) : (
          <XCircle className="h-4 w-4 text-danger flex-none" />
        )}
        <Wrench className="h-3.5 w-3.5 text-muted flex-none" />
        <span className="font-mono text-sm">{tool.name}</span>
        <span className="ml-auto text-xs text-muted flex-none">
          {tool.ok ? '完成' : '失败'}
          {typeof tool.elapsed === 'number' ? ` · ${tool.elapsed}s` : ''}
        </span>
      </button>

      {open && hasBody && (
        <div className="px-3 pb-3 pt-2 space-y-2 border-t border-border text-xs">
          {tool.args && Object.keys(tool.args).length > 0 && (
            <div>
              <p className="text-muted mb-1 text-[10px] uppercase tracking-wider">参数</p>
              <pre className={preClass()}>{JSON.stringify(tool.args, null, 2)}</pre>
            </div>
          )}
          {tool.output && (
            <div>
              <p className="text-muted mb-1 text-[10px] uppercase tracking-wider">
                {tool.ok ? '结果' : '错误'}
              </p>
              <pre className={preClass()}>{tool.output}</pre>
            </div>
          )}
          {tool.diff && (
            <div>
              <p className="text-muted mb-1 text-[10px] uppercase tracking-wider">变更 diff</p>
              <DiffBlock diff={tool.diff} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <p className="text-muted mb-1 text-[10px] uppercase tracking-wider">{children}</p>
  )
}
