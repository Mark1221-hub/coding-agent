import { useEffect, useState, type ReactNode } from 'react'
import {
  ChevronRight,
  File,
  Files,
  Folder,
  FolderOpen,
  GitCompareArrows,
  X,
} from 'lucide-react'
import { fsList, fsRead, type FsItem } from '../services/api'
import { useChangesStore } from '../stores/changesStore'
import { DiffBlock } from './ToolCard'
import { cn } from '../lib/utils'

interface TreeNode extends FsItem {
  children?: TreeNode[]
  expanded?: boolean
  loaded?: boolean
}

const toNode = (item: FsItem): TreeNode => ({ ...item })

function FilesPanel({ workspace }: { workspace: string }) {
  const [root, setRoot] = useState<TreeNode[] | null>(null)
  const [preview, setPreview] = useState<{ name: string; content: string } | null>(null)

  useEffect(() => {
    fsList('/')
      .then((items) => setRoot(items.map(toNode)))
      .catch(() => setRoot([]))
  }, [workspace])

  const toggle = async (node: TreeNode) => {
    if (node.type === 'directory') {
      if (!node.loaded) {
        try {
          node.children = (await fsList(node.path)).map(toNode)
        } catch {
          node.children = []
        }
        node.loaded = true
      }
      node.expanded = !node.expanded
      setRoot(root ? [...root] : [])
    } else {
      try {
        setPreview({ name: node.name, content: await fsRead(node.path) })
      } catch (err) {
        setPreview({ name: node.name, content: String(err) })
      }
    }
  }

  const renderNode = (node: TreeNode, level: number): ReactNode => (
    <div key={node.path}>
      <div
        className={cn(
          'flex items-center gap-1.5 h-7 rounded px-1.5 cursor-pointer text-xs hover:bg-surface-raised',
          node.type === 'file' ? 'text-muted hover:text-foreground' : 'text-foreground',
        )}
        style={{ paddingLeft: `${level * 12 + 6}px` }}
        onClick={() => void toggle(node)}
      >
        {node.type === 'directory' ? (
          <>
            <ChevronRight
              className={cn(
                'h-3 w-3 text-muted transition-transform flex-none',
                node.expanded && 'rotate-90',
              )}
            />
            {node.expanded ? (
              <FolderOpen className="h-3.5 w-3.5 text-accent flex-none" />
            ) : (
              <Folder className="h-3.5 w-3.5 text-accent flex-none" />
            )}
          </>
        ) : (
          <File className="h-3.5 w-3.5 text-muted flex-none ml-4" />
        )}
        <span className="truncate">{node.name}</span>
      </div>
      {node.type === 'directory' &&
        node.expanded &&
        node.children?.map((c) => renderNode(c, level + 1))}
    </div>
  )

  return (
    <div className="flex h-full">
      <div className="flex-1 min-w-0 overflow-y-auto p-1.5">
        {!root && <p className="p-3 text-xs text-muted">加载中…</p>}
        {root && root.length === 0 && <p className="p-3 text-xs text-muted">目录为空</p>}
        {root?.map((n) => renderNode(n, 0))}
      </div>
      {preview && (
        <div className="w-1/2 border-l border-border flex flex-col min-w-0">
          <div className="px-2 py-1.5 text-xs font-medium border-b border-border truncate flex-none">
            {preview.name}
          </div>
          <pre className="flex-1 overflow-auto p-2 text-[11px] font-mono whitespace-pre-wrap">
            {preview.content}
          </pre>
        </div>
      )}
    </div>
  )
}

function ChangesPanel() {
  const items = useChangesStore((s) => s.items)
  if (items.length === 0) {
    return <p className="p-4 text-xs text-muted">暂无变更。agent 编辑文件后，diff 会显示在这里。</p>
  }
  return (
    <div className="space-y-2 p-2">
      {items.map((item) => (
        <div key={item.id} className="rounded-md border border-border bg-surface-raised">
          <div className="px-2 py-1.5 flex items-center gap-2 text-xs border-b border-border">
            <span className={item.ok ? 'text-success' : 'text-danger'}>
              {item.ok ? '✓' : '✗'}
            </span>
            <span className="font-mono">{item.tool}</span>
          </div>
          <div className="p-2">
            <DiffBlock diff={item.diff} />
          </div>
        </div>
      ))}
    </div>
  )
}

interface DockProps {
  open: boolean
  onClose: () => void
  workspace: string
}

export function Dock({ open, onClose, workspace }: DockProps) {
  const [tab, setTab] = useState<'files' | 'changes'>('changes')
  if (!open) return null
  return (
    <aside className="w-80 flex-none flex flex-col border-l border-border bg-surface min-h-0">
      <div className="flex items-center h-10 border-b border-border px-1.5 gap-1 flex-none">
        <button
          type="button"
          onClick={() => setTab('files')}
          className={cn(
            'flex items-center gap-1.5 h-7 px-2.5 rounded-md text-xs transition-colors',
            tab === 'files' ? 'bg-selection text-foreground' : 'text-muted hover:bg-surface-raised',
          )}
        >
          <Files className="h-3.5 w-3.5" />
          文件
        </button>
        <button
          type="button"
          onClick={() => setTab('changes')}
          className={cn(
            'flex items-center gap-1.5 h-7 px-2.5 rounded-md text-xs transition-colors',
            tab === 'changes' ? 'bg-selection text-foreground' : 'text-muted hover:bg-surface-raised',
          )}
        >
          <GitCompareArrows className="h-3.5 w-3.5" />
          变更
        </button>
        <button
          type="button"
          onClick={onClose}
          className="ml-auto h-7 w-7 flex items-center justify-center rounded-md text-muted hover:bg-surface-raised"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="flex-1 overflow-hidden">
        {tab === 'files' ? <FilesPanel workspace={workspace} /> : <ChangesPanel />}
      </div>
    </aside>
  )
}
