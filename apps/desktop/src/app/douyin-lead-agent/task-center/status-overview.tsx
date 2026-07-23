import type {
  CollectionJob,
  CollectorServiceStatus,
  DouyinLeadConfig,
  DouyinLeadHealth,
  ReadinessCheck
} from '@hermes/shared'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Skeleton } from '@/components/ui/skeleton'

const COLLECTOR_LOGIN_DATE_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric'
})

export function LicenseBanner({ config, loading }: { config: DouyinLeadConfig | null; loading: boolean }) {
  if (loading && !config) {
    return <Skeleton className="h-[4.75rem] rounded-lg" />
  }

  if (config?.commercialUseAuthorized) {
    return (
      <Alert variant="success">
        <Codicon name="verified" />
        <AlertTitle>商业授权已记录</AlertTitle>
        <AlertDescription>
          <p>授权引用：{config.commercialAuthorizationRef || '已在 Hermes 配置中记录'}</p>
        </AlertDescription>
      </Alert>
    )
  }

  const works = config?.pocLimits.works ?? 3
  const comments = config?.pocLimits.commentsPerWork ?? 20

  return (
    <Alert variant="warning">
      <Codicon name="warning" />
      <AlertTitle>当前仅限内部 POC</AlertTitle>
      <AlertDescription>
        <p>
          最多 {works} 个作品，每个作品 {comments} 条评论。未记录 MediaCrawler 商业授权前，不用于商业化批量采集。
        </p>
      </AlertDescription>
    </Alert>
  )
}

function collectorServiceLabel(status: CollectorServiceStatus | null): string {
  if (!status) {
    return '检查中'
  }

  if (status.crawlerState === 'running') {
    return '正在采集'
  }

  if (status.serviceState === 'ready') {
    return status.crawlerState === 'idle' ? '已就绪 / 当前空闲' : '服务已就绪'
  }

  if (status.serviceState === 'running') {
    return '服务运行中'
  }

  if (status.serviceState === 'starting') {
    return '正在启动'
  }

  if (status.serviceState === 'stopping') {
    return '正在停止'
  }

  if (status.serviceState === 'error') {
    return '服务异常'
  }

  return '未启动'
}

function collectorLoginLabel(status: CollectorServiceStatus | null): string {
  if (status?.loginState === 'verified_by_run') {
    return '已通过采集验证'
  }

  if (status?.loginState === 'saved') {
    return '登录已保存 / 待任务验证'
  }

  if (status?.loginState === 'awaiting_user') {
    return '等待用户登录'
  }

  if (status?.loginState === 'error') {
    return '登录需检查'
  }

  return '尚未打开'
}

function collectorLoginExpiryLabel(expiresAt: string | null | undefined): string | null {
  if (!expiresAt) {
    return null
  }
  const value = new Date(expiresAt)

  return Number.isNaN(value.getTime()) ? null : COLLECTOR_LOGIN_DATE_FORMATTER.format(value)
}

function operatorBrowserLabel(check: ReadinessCheck | null): string {
  if (check?.state === 'ready') {
    return '已连接'
  }

  if (check?.code === 'OPERATOR_BROWSER_LOGIN_REQUIRED') {
    return '等待扫码登录'
  }

  if (check?.code === 'OPERATOR_BROWSER_NOT_DOUYIN') {
    return '请打开抖音'
  }

  if (check?.code === 'OPERATOR_BROWSER_CHECK_INCOMPLETE') {
    return '正在检查登录'
  }

  return '未连接'
}

function researchModeLabel(jobs: CollectionJob[]): string {
  const modes = new Set(
    jobs.map(job => ('researchMode' in job.query ? job.query.researchMode : undefined) || 'collect_and_analyze')
  )

  if (modes.size === 0) {
    return '默认采集并分析'
  }

  if (modes.size > 1) {
    return '混合模式'
  }

  return modes.has('collect_only') ? '只读采集' : '采集并分析'
}

function analysisStageLabel(jobs: CollectionJob[]): string {
  if (jobs.some(job => job.latestAnalysisRun?.status === 'running' || job.latestAnalysisRun?.status === 'queued')) {
    return 'AI 分析中'
  }

  if (jobs.some(job => job.latestAnalysisRun?.status === 'partial')) {
    return '分析部分完成'
  }

  if (jobs.some(job => job.latestAnalysisRun?.status === 'completed')) {
    return '分析已完成，待复核'
  }

  if (jobs.some(job => job.status === 'completed' && (job.query.researchMode || 'collect_and_analyze') === 'collect_only')) {
    return '已采集，等待开始分析'
  }

  if (jobs.some(job => job.latestAnalysisRun?.status === 'failed')) {
    return '分析失败'
  }

  return '尚无分析批次'
}

function jobsStateLabel(jobs: CollectionJob[]): string {
  if (jobs.some(job => job.status === 'running')) {
    return '正在采集'
  }

  if (jobs.some(job => job.status === 'queued')) {
    return '任务排队中'
  }

  if (jobs.some(job => job.status === 'paused')) {
    return '有任务已暂停'
  }

  if (jobs.some(job => job.status === 'draft')) {
    return '有任务待开始'
  }

  if (jobs.length === 0) {
    return '暂无任务'
  }

  return '当前无运行任务'
}

export function TaskStatusSummary({ health, jobs }: { health: DouyinLeadHealth | null; jobs: CollectionJob[] }) {
  const items = [
    ['采集服务状态', collectorServiceLabel(health?.collectorService ?? null)],
    ['采集账号登录状态', collectorLoginLabel(health?.collectorService ?? null)],
    ['操作浏览器状态', operatorBrowserLabel(health?.checks.operatorBrowser ?? null)],
    ['采集任务状态', jobsStateLabel(jobs)],
    ['研究模式', researchModeLabel(jobs)],
    ['分析阶段', analysisStageLabel(jobs)]
  ]

  return (
    <section aria-label="任务中心真实状态" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {items.map(([label, value]) => (
        <article
          className="grid gap-2 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4"
          key={label}
        >
          <p className="text-xs text-(--ui-text-tertiary)">{label}</p>
          <p className="text-sm font-semibold text-(--ui-text-primary)">{value}</p>
        </article>
      ))}
      <p className="text-xs leading-5 text-(--ui-text-tertiary) sm:col-span-2 xl:col-span-3">
        采集完成不等于线索/分析完成。分析批次覆盖率与最新人工复核状态需要在评论洞察中查看。
      </p>
    </section>
  )
}

export function IdentityOverview({
  collectorBusy,
  collectorConfigured,
  collectorStatus,
  health,
  loginBusy,
  onOpenCollectorLogin,
  onOpenOperatorBrowser,
  onStartCollector,
  operatorBusy
}: {
  collectorBusy: boolean
  collectorConfigured: boolean
  collectorStatus: CollectorServiceStatus | null
  health: DouyinLeadHealth | null
  loginBusy: boolean
  onOpenCollectorLogin: () => void
  onOpenOperatorBrowser: () => void
  onStartCollector: () => void
  operatorBusy: boolean
}) {
  const loginExpiresOn = collectorLoginExpiryLabel(collectorStatus?.loginExpiresAt)
  const collectorNeedsStart = !collectorStatus || ['stopped', 'error'].includes(collectorStatus.serviceState)
  const operatorCheck = health?.checks.operatorBrowser ?? null
  const operatorReady = operatorCheck?.state === 'ready'

  return (
    <section aria-label="两套隔离浏览器身份" className="grid gap-3 lg:grid-cols-2">
      <article className="grid gap-4 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">批量线索采集</h2>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">
              MediaCrawler 专用采集浏览器只读取公开作品和评论，不与操作浏览器共享登录态。
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Badge variant={collectorStatus?.serviceState === 'error' ? 'destructive' : 'warn'}>
              {collectorServiceLabel(collectorStatus)}
            </Badge>
            {collectorStatus?.ownership === 'external' && <Badge variant="muted">外部运行</Badge>}
            {collectorStatus?.ownership === 'owned' && <Badge variant="muted">Hermes 管理</Badge>}
          </div>
        </div>
        <div className="grid gap-1 rounded-lg bg-(--ui-bg-quaternary) px-3 py-2.5 text-xs text-(--ui-text-secondary)">
          <div className="flex items-center justify-between gap-3">
            <span>采集账号</span>
            <span>{collectorLoginLabel(collectorStatus)}</span>
          </div>
          {collectorStatus?.loginMessage && (
            <p className="border-t border-(--ui-stroke-tertiary) pt-2 leading-5">
              {collectorStatus.loginMessage}
              {loginExpiresOn ? ` 当前凭据有效期参考：${loginExpiresOn}。` : ''}
            </p>
          )}
        </div>
        {collectorStatus?.loginBrowserOpen && (
          <div
            className="grid gap-1 rounded-lg border border-primary/30 bg-[color-mix(in_srgb,var(--dt-card)_96%,var(--dt-primary)_4%)] px-3 py-2.5 text-xs leading-5 text-(--ui-text-secondary)"
            role="status"
          >
            <strong className="text-(--ui-text-primary)">下一步：完全退出 Google Chrome for Testing</strong>
            <span>只关闭标签页不够；登录态会保留。完全退出浏览器后，再点击“开始采集”。</span>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {collectorNeedsStart && (
            <Button
              disabled={!collectorConfigured || collectorBusy}
              onClick={onStartCollector}
              size="sm"
              variant="secondary"
            >
              <Codicon name={collectorBusy ? 'loading' : 'debug-start'} spinning={collectorBusy} />
              启动采集服务
            </Button>
          )}
          <Button
            disabled={!collectorConfigured || loginBusy || collectorStatus?.crawlerState === 'running'}
            onClick={onOpenCollectorLogin}
            size="sm"
          >
            <Codicon name={loginBusy ? 'loading' : 'device-camera'} spinning={loginBusy} />
            {collectorStatus?.loginState === 'not_opened' || collectorStatus?.loginState === 'error'
              ? '扫码登录并保存'
              : '检查或更换登录'}
          </Button>
          <p className="basis-full text-xs leading-5 text-(--ui-text-tertiary)">
            本页不依赖“企业获客”的 Docker 服务；MediaCrawler 仅在你显式启动服务或任务后运行。
          </p>
        </div>
      </article>

      <article className="grid gap-4 rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold">实时互动与回复</h2>
            <p className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">
              Hermes 内置操作浏览器只用于实时查看、直播监听和经审批的单次回复。
            </p>
          </div>
          <Badge variant={operatorReady ? 'default' : 'warn'}>{operatorBrowserLabel(operatorCheck)}</Badge>
        </div>
        <div className="grid gap-1 rounded-lg bg-(--ui-bg-quaternary) px-3 py-2.5 text-xs text-(--ui-text-secondary)">
          <div className="flex items-center justify-between gap-3">
            <span>浏览器身份</span>
            <span>Hermes 独立持久化 partition</span>
          </div>
          <div className="flex items-center justify-between gap-3">
            <span>外部操作</span>
            <span>目标绑定、短时审批、只发送一次</span>
          </div>
        </div>
        <Button className="justify-self-start" disabled={operatorBusy} onClick={onOpenOperatorBrowser} size="sm">
          <Codicon name={operatorBusy ? 'loading' : 'browser'} spinning={operatorBusy} />
          {operatorReady ? '查看操作浏览器' : '打开操作浏览器'}
        </Button>
      </article>
    </section>
  )
}
