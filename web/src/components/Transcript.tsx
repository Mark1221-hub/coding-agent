import { useEffect, useRef } from 'react'
import type { CSSProperties, ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import { useMessageStore, type ChatMessage } from '../stores/messageStore'
import { ToolCard } from './ToolCard'

function AssistantMarkdown({ content }: { content: string }) {
  return (
    <ReactMarkdown
      components={{
        code({
          inline,
          className,
          children,
          ...props
        }: {
          inline?: boolean
          className?: string
          children?: ReactNode
        }) {
          const match = /language-(\w+)/.exec(className || '')
          return !inline && match ? (
            <SyntaxHighlighter
              style={oneDark as unknown as Record<string, CSSProperties>}
              language={match[1]}
              PreTag="div"
              {...props}
            >
              {String(children).replace(/\n$/, '')}
            </SyntaxHighlighter>
          ) : (
            <code className={className} {...props}>
              {children}
            </code>
          )
        },
      }}
    >
      {content}
    </ReactMarkdown>
  )
}

function Bubble({ message }: { message: ChatMessage }) {
  switch (message.type) {
    case 'user':
      return (
        <div className="flex justify-end">
          <div className="max-w-[75%] rounded-lg bg-accent/10 border border-accent/20 px-3 py-2 whitespace-pre-wrap text-sm">
            {message.content}
          </div>
        </div>
      )
    case 'assistant':
      return (
        <div className="flex gap-2">
          <span className="flex-none h-6 w-6 rounded-md bg-surface-overlay text-[10px] flex items-center justify-center text-muted mt-0.5">
            AI
          </span>
          <div className="flex-1 min-w-0 prose prose-sm max-w-none">
            <AssistantMarkdown content={message.content} />
          </div>
        </div>
      )
    case 'tool':
      return <ToolCard message={message} />
    case 'event':
      return (
        <div className="flex justify-center">
          <span className="text-xs text-muted bg-surface-raised border border-border rounded-full px-3 py-1">
            {message.content}
          </span>
        </div>
      )
    case 'error':
      return (
        <div className="flex justify-center">
          <span className="text-xs text-danger bg-danger/10 border border-danger/30 rounded-lg px-3 py-1.5">
            {message.content}
          </span>
        </div>
      )
  }
}

export function Transcript() {
  const messages = useMessageStore((s) => s.messages)
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  return (
    <div ref={scrollRef} className="flex-1 overflow-y-auto min-h-0">
      <div className="mx-auto max-w-3xl px-4 py-4 space-y-3">
        {messages.length === 0 && (
          <p className="text-center text-muted text-sm py-16">
            描述你想要构建的内容，agent 会自动规划、调用工具并完成它。
          </p>
        )}
        {messages.map((m) => (
          <Bubble key={m.id} message={m} />
        ))}
      </div>
    </div>
  )
}
