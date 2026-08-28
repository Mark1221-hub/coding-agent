import {
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import { Send, Square } from 'lucide-react'
import { Button } from './ui/button'
import { Textarea } from './ui/textarea'

interface ComposerProps {
  onSubmit: (text: string) => void
  onStop: () => void
  disabled: boolean
  isLoading: boolean
  isInitializing: boolean
}

export function Composer({
  onSubmit,
  onStop,
  disabled,
  isLoading,
  isInitializing,
}: ComposerProps) {
  const [value, setValue] = useState('')

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const text = value.trim()
    if (!text || disabled) return
    setValue('')
    onSubmit(text)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit(e as unknown as FormEvent)
    }
  }

  return (
    <div className="flex-none border-t border-border bg-surface px-4 py-3">
      <form onSubmit={submit} className="flex gap-2 items-end">
        <Textarea
          value={value}
          onChange={(e: ChangeEvent<HTMLTextAreaElement>) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="描述你想要构建的内容…"
          disabled={disabled}
          className="min-h-[60px] resize-none bg-surface-raised border-border text-foreground"
        />
        {isLoading ? (
          <Button type="button" variant="outline" onClick={onStop} className="self-end flex-none">
            <Square className="h-3.5 w-3.5 mr-1" />
            停止
          </Button>
        ) : (
          <Button type="submit" disabled={disabled} className="self-end flex-none">
            <Send className="h-3.5 w-3.5 mr-1" />
            {isInitializing ? '初始化…' : '发送'}
          </Button>
        )}
      </form>
    </div>
  )
}
