import type { DouyinWorkspaceView } from './workspace-nav'

const DEFERRED_PAGES: Record<Exclude<DouyinWorkspaceView, 'tasks' | 'comments' | 'reports'>, { description: string; title: string }> = {
  benchmarks: {
    description: '公开账号快照、作品证据和研究摘要尚未接入；本页当前不会启动采集或生成账号结论。',
    title: '对标账号'
  },
  radar: {
    description: '可比较批次、支持数、支持率和趋势解释尚未接入；当前不展示推测性趋势。',
    title: '需求雷达'
  },
  replies: {
    description: '后续只会在现有审批、目标绑定、幂等和只核验安全协议上接入审核界面。',
    title: '回复审核'
  },
}

export function DeferredWorkspacePage({ view }: { view: Exclude<DouyinWorkspaceView, 'tasks' | 'comments' | 'reports'> }) {
  const page = DEFERRED_PAGES[view]

  return (
    <main className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto grid min-h-full w-full max-w-5xl place-items-center px-5 py-10 sm:px-8">
        <section className="w-full max-w-2xl rounded-xl border border-dashed border-(--ui-stroke-secondary) bg-(--ui-card-background) px-6 py-10 text-center">
          <p className="text-xs font-medium tracking-wide text-(--ui-text-tertiary)">后续实施入口</p>
          <h2 className="mt-2 text-xl font-semibold text-(--ui-text-primary)">{page.title}</h2>
          <p className="mt-4 text-sm font-medium text-(--ui-text-secondary)">该模块将在后续单元接入真实数据</p>
          <p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-(--ui-text-tertiary)">{page.description}</p>
        </section>
      </div>
    </main>
  )
}
