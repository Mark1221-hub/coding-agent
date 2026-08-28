import { useEffect, useState, type ReactNode } from 'react'
import {
  ArrowUp,
  Download,
  FileText,
  Folder,
  FolderOpen,
  HardDrive,
  History,
  Home,
  Monitor,
  Loader2,
  Trash2,
  X,
} from 'lucide-react'
import {
  browseDir,
  getQuickLocations,
  type BrowseItem,
  type QuickLocations,
} from '../services/api'
import { useWorkspaceStore } from '../stores/workspaceStore'
import { cn } from '../lib/utils'

interface WorkspaceSwitcherProps {
  open: boolean
  onClose: () => void
}

export function WorkspaceSwitcher({ open, onClose }: WorkspaceSwitcherProps) {
  const { current, history, open: openWorkspace, remove } = useWorkspaceStore()
  const [pathInput, setPathInput] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [browsePath, setBrowsePath] = useState('')
  const [browseParent, setBrowseParent] = useState<string | null>(null)
  const [browseItems, setBrowseItems] = useState<BrowseItem[]>([])
  const [browseLoading, setBrowseLoading] = useState(false)
  const [quick, setQuick] = useState<QuickLocations | null>(null)

  const loadBrowse = async (path = '') => {
    setBrowseLoading(true)
    setError('')
    try {
      const data = await browseDir(path)
      setBrowsePath(data.path)
      setBrowseParent(data.parent)
      setBrowseItems(data.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBrowseLoading(false)
    }
  }

  useEffect(() => {
    if (open) {
      setError('')
      void loadBrowse()
      void getQuickLocations().then(setQuick).catch(() => {})
    }
  }, [open])

  const doOpen = async (path: string) => {
    if (!path.trim()) return
    setBusy(true)
    setError('')
    const err = await openWorkspace(path.trim())
    setBusy(false)
    if (err) {
      setError(err)
    } else {
      setPathInput('')
      onClose()
    }
  }

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
      onClick={onClose}
    >
      <div
        className="w-[560px] max-h-[72vh] flex flex-col rounded-xl border border-border bg-surface shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center h-11 px-4 border-b border-border flex-none">
          <span className="text-sm font-semibold">选择工作区</span>
          <span className="ml-2 text-xs text-muted truncate" title={current}>
            当前：{current}
          </span>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto h-7 w-7 flex items-center justify-center rounded-md text-muted hover:bg-surface-raised"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* 路径输入 */}
          <div>
            <p className="text-xs text-muted mb-1.5">输入文件夹路径，回车打开</p>
            <div className="flex gap-2">
              <input
                value={pathInput}
                onChange={(e) => setPathInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void doOpen(pathInput)
                }}
                placeholder="例如 D:\projects\demo"
                className="flex-1 h-9 px-3 rounded-md bg-surface-raised border border-border text-sm outline-none focus:border-accent"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => void doOpen(pathInput)}
                className="h-9 px-4 rounded-md bg-accent text-accent-foreground text-sm font-medium hover:bg-accent-hover disabled:opacity-50"
              >
                {busy ? '打开中…' : '打开'}
              </button>
            </div>
          </div>

          {/* 目录浏览 */}
          <div>
            <p className="text-xs text-muted mb-1.5 flex items-center gap-1.5">
              <FolderOpen className="h-3.5 w-3.5" />
              浏览文件夹（点图标直接打开）
              {browseLoading && <Loader2 className="h-3 w-3 animate-spin" />}
            </p>

            {/* 快速访问 */}
            {quick && (
              <div className="mb-2 space-y-1.5">
                <div className="flex gap-1.5">
                  <QuickIcon
                    icon={<Home className="h-4 w-4" />}
                    label="主目录"
                    onClick={() => void loadBrowse(quick.home)}
                  />
                  {quick.desktop && (
                    <QuickIcon
                      icon={<Folder className="h-4 w-4" />}
                      label="桌面"
                      onClick={() => void loadBrowse(quick.desktop!)}
                    />
                  )}
                  {quick.documents && (
                    <QuickIcon
                      icon={<FileText className="h-4 w-4" />}
                      label="文档"
                      onClick={() => void loadBrowse(quick.documents!)}
                    />
                  )}
                  {quick.downloads && (
                    <QuickIcon
                      icon={<Download className="h-4 w-4" />}
                      label="下载"
                      onClick={() => void loadBrowse(quick.downloads!)}
                    />
                  )}
                  <QuickIcon
                    icon={<Monitor className="h-4 w-4" />}
                    label="此电脑"
                    onClick={() => void loadBrowse(quick.drives[0] || quick.home)}
                  />
                </div>
                {quick.drives.length > 1 && (
                  <div className="flex gap-1.5">
                    {quick.drives.map((drive) => (
                      <button
                        key={drive}
                        type="button"
                        title={drive}
                        onClick={() => void loadBrowse(drive)}
                        className="h-7 px-2 flex items-center gap-1 rounded-md border border-border bg-surface-raised text-xs text-muted hover:bg-surface-overlay hover:text-foreground"
                      >
                        <HardDrive className="h-3.5 w-3.5 text-accent" />
                        {drive}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="rounded-md border border-border bg-surface-raised overflow-hidden">
              <div className="flex items-center gap-1.5 px-2.5 h-8 border-b border-border">
                {browseParent && (
                  <button
                    type="button"
                    title="上一级"
                    onClick={() => void loadBrowse(browseParent)}
                    className="h-6 w-6 flex items-center justify-center rounded text-muted hover:bg-surface-overlay"
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </button>
                )}
                <span className="flex-1 truncate font-mono text-[11px] text-muted">
                  {browsePath}
                </span>
                <button
                  type="button"
                  onClick={() => void doOpen(browsePath)}
                  className="text-xs text-accent hover:underline"
                >
                  选择此文件夹
                </button>
              </div>
              <div className="max-h-44 overflow-y-auto p-1">
                {browseItems.length === 0 && (
                  <p className="p-2 text-xs text-muted">空目录</p>
                )}
                {browseItems.map((item) => (
                  <div
                    key={item.path}
                    className={cn(
                      'group flex items-center gap-2 pl-2 pr-1 h-8 rounded text-xs',
                      item.type === 'directory'
                        ? 'text-foreground hover:bg-surface-overlay cursor-pointer'
                        : 'text-muted opacity-60',
                    )}
                    onClick={() => {
                      if (item.type === 'directory') void loadBrowse(item.path)
                    }}
                  >
                    <Folder className="h-4 w-4 text-accent flex-none" />
                    <span className="flex-1 truncate">{item.name}</span>
                    {item.type === 'directory' && (
                      <button
                        type="button"
                        title={`打开 ${item.name} 为工作区`}
                        onClick={(e) => {
                          e.stopPropagation()
                          void doOpen(item.path)
                        }}
                        className="opacity-0 group-hover:opacity-100 h-6 w-6 flex items-center justify-center rounded text-muted hover:text-accent hover:bg-surface-overlay transition-opacity"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* 历史记录 */}
          <div>
            <p className="text-xs text-muted mb-1.5 flex items-center gap-1.5">
              <History className="h-3.5 w-3.5" />
              历史项目
            </p>
            {history.length === 0 && (
              <p className="text-xs text-muted">还没有打开过其它文件夹</p>
            )}
            <div className="space-y-0.5">
              {history.map((w) => (
                <div
                  key={w.path}
                  className="group flex items-center gap-2 px-2 h-9 rounded-md border border-transparent cursor-pointer text-sm hover:bg-surface-raised hover:border-border"
                  onClick={() => void doOpen(w.path)}
                >
                  <Folder className="h-3.5 w-3.5 text-accent flex-none" />
                  <span className="flex-1 min-w-0">
                    <span className="block truncate">{w.name}</span>
                    <span className="block truncate font-mono text-[10px] text-muted">
                      {w.path}
                    </span>
                  </span>
                  <span
                    className={cn(
                      'text-[10px] px-1.5 py-0.5 rounded flex-none',
                      w.path === current
                        ? 'text-accent bg-accent/10'
                        : 'text-muted',
                    )}
                  >
                    {w.path === current ? '当前' : '打开'}
                  </span>
                  <button
                    type="button"
                    title="从历史移除"
                    className="opacity-0 group-hover:opacity-100 text-muted hover:text-danger"
                    onClick={(e) => {
                      e.stopPropagation()
                      void remove(w.path)
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {error && (
            <p className="text-xs text-danger bg-danger/10 border border-danger/30 rounded-md px-3 py-2">
              {error}
            </p>
          )}
        </div>
      </div>
    </div>
  )
}

function QuickIcon({
  icon,
  label,
  onClick,
}: {
  icon: ReactNode
  label: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      title={label}
      onClick={onClick}
      className="h-12 w-16 flex flex-col items-center justify-center gap-1 rounded-md border border-border bg-surface-raised text-muted hover:bg-surface-overlay hover:text-foreground transition-colors"
    >
      <span className="text-accent">{icon}</span>
      <span className="text-[10px] leading-none">{label}</span>
    </button>
  )
}
