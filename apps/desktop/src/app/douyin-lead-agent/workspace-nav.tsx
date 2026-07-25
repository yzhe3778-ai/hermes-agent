import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export const DOUYIN_WORKSPACE_VIEWS = ['tasks', 'comments', 'benchmarks', 'radar', 'replies', 'reports', 'lead-gen'] as const

export type DouyinWorkspaceView = (typeof DOUYIN_WORKSPACE_VIEWS)[number]

export const DOUYIN_WORKSPACE_PAGES: ReadonlyArray<{
  id: DouyinWorkspaceView
  label: string
}> = [
  { id: 'tasks', label: '任务中心' },
  { id: 'comments', label: '评论洞察' },
  { id: 'benchmarks', label: '对标账号' },
  { id: 'radar', label: '需求雷达' },
  { id: 'replies', label: '回复审核' },
  { id: 'reports', label: '报告导出' },
  { id: 'lead-gen', label: '获客流程' }
]

interface WorkspaceNavProps {
  activeView: DouyinWorkspaceView
  onViewChange: (view: DouyinWorkspaceView) => void
}

export function WorkspaceNav({ activeView, onViewChange }: WorkspaceNavProps) {
  return (
    <nav aria-label="抖音需求研究工作台" className="overflow-x-auto border-t border-(--ui-stroke-tertiary)">
      <div className="flex min-w-max gap-1 px-4 py-2 sm:px-6">
        {DOUYIN_WORKSPACE_PAGES.map(page => {
          const active = page.id === activeView

          return (
            <Button
              aria-current={active ? 'page' : undefined}
              className={cn(active && 'bg-(--ui-control-active-background) text-(--ui-text-primary)')}
              key={page.id}
              onClick={() => onViewChange(page.id)}
              size="sm"
              variant="text"
            >
              {page.label}
            </Button>
          )
        })}
      </div>
    </nav>
  )
}
