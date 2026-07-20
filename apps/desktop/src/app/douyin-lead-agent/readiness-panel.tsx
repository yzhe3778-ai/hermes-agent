import type { DouyinLeadConfig, DouyinLeadHealth, ReadinessCheck, ReadinessState } from '@hermes/shared'

import { Badge, type BadgeProps } from '@/components/ui/badge'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

interface ReadinessPanelProps {
  config: DouyinLeadConfig | null
  health: DouyinLeadHealth | null
  loading: boolean
}

interface ReadinessItem {
  check: ReadinessCheck
  icon: string
  label: string
  value: string
}

function badgeVariant(state: ReadinessState): BadgeProps['variant'] {
  if (state === 'blocked') {
    return 'destructive'
  }

  return state === 'ready' ? 'default' : 'warn'
}

function valueFor(check: ReadinessCheck, values: { blocked: string; degraded: string; ready: string }): string {
  return values[check.state]
}

function operatorBrowserValue(check: ReadinessCheck): string {
  if (check.code === 'OPERATOR_BROWSER_UNAVAILABLE') {
    return '未连接'
  }

  if (check.code === 'OPERATOR_BROWSER_LOGIN_REQUIRED') {
    return '未登录'
  }

  return valueFor(check, { blocked: '不可用', degraded: '需检查', ready: '已登录' })
}

function ReadinessCard({ check, icon, label, value }: ReadinessItem) {
  return (
    <article className="grid min-w-0 gap-3 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
      <div className="flex min-w-0 items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-(--ui-control-active-background) text-(--ui-text-secondary)">
            <Codicon name={icon} size="0.95rem" />
          </span>
          <h3 className="truncate text-sm font-medium text-(--ui-text-primary)">{label}</h3>
        </div>
        <Badge variant={badgeVariant(check.state)}>{value}</Badge>
      </div>
      <p className="text-xs leading-5 text-(--ui-text-secondary)">{check.message}</p>
    </article>
  )
}

function FoundationStatus({ check, label }: { check: ReadinessCheck; label: string }) {
  return (
    <div className="flex min-w-0 items-center justify-between gap-2">
      <span className="truncate text-xs text-(--ui-text-secondary)">{label}</span>
      <Badge variant={badgeVariant(check.state)}>{check.state === 'ready' ? '正常' : '需检查'}</Badge>
    </div>
  )
}

export function ReadinessPanel({ config, health, loading }: ReadinessPanelProps) {
  if (loading && !health) {
    return (
      <section aria-label="运行就绪状态" className="grid gap-3">
        <div className="flex items-center justify-between">
          <Skeleton className="h-5 w-28" />
          <Skeleton className="h-5 w-14" />
        </div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton className="h-28 rounded-xl" key={index} />
          ))}
        </div>
      </section>
    )
  }

  if (!health) {
    return null
  }

  const { checks } = health

  const items: ReadinessItem[] = [
    {
      check: checks.collector,
      icon: 'server-process',
      label: 'MediaCrawler',
      value:
        checks.collector.code === 'COLLECTOR_UNAVAILABLE'
          ? '未连接'
          : valueFor(checks.collector, { blocked: '不可用', degraded: '需检查', ready: '已连接' })
    },
    {
      check: checks.operatorBrowser,
      icon: 'globe',
      label: '抖音登录态',
      value: operatorBrowserValue(checks.operatorBrowser)
    },
    {
      check: checks.knowledgeBase,
      icon: 'book',
      label: '回复知识库',
      value: valueFor(checks.knowledgeBase, { blocked: '不可用', degraded: '待补充', ready: '已就绪' })
    },
    {
      check: checks.license,
      icon: 'law',
      label: '使用范围',
      value: config?.commercialUseAuthorized
        ? '商业授权'
        : checks.license.code === 'POC_ONLY'
          ? '仅 POC'
          : valueFor(checks.license, { blocked: '不可用', degraded: '需核验', ready: '已授权' })
    }
  ]

  return (
    <section aria-label="运行就绪状态" className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-(--ui-text-primary)">运行就绪状态</h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">先确认采集、登录、知识和授权，再开始任何任务。</p>
        </div>
        <Badge
          className={cn(loading && 'opacity-60')}
          variant={health.overall === 'blocked' ? 'destructive' : health.overall === 'ready' ? 'default' : 'warn'}
        >
          {loading
            ? '检查中'
            : health.overall === 'ready'
              ? '全部就绪'
              : health.overall === 'blocked'
                ? '存在阻断'
                : '部分待配置'}
        </Badge>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {items.map(item => (
          <ReadinessCard {...item} key={item.label} />
        ))}
      </div>

      <div className="grid gap-2 rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-quaternary) px-3 py-2.5 sm:grid-cols-3 sm:gap-5">
        <FoundationStatus check={checks.database} label="业务数据库" />
        <FoundationStatus check={checks.runner} label="本地任务执行器" />
        <FoundationStatus check={checks.agentProfile} label="Agent Profile" />
      </div>
    </section>
  )
}
