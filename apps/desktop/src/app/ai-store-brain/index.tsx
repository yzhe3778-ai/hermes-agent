import {
  canReadStoreBrainData,
  type CookieImportPreview,
  latestCompletedChinaDaysRange,
  type ProductSummary,
  type StoreBrainConnectionStatus,
  type StoreBrainSessionBridge,
  type StoreOverview,
  type StoreSummary
} from '@hermes/shared'
import { useEffect, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'

import { buildPeerDiscoveryPrompt, buildStoreBrainAgentPrompt } from './agent-context'
import { storeBrainClient, type StoreBrainM0Client } from './client'
import { type DiagnosisWorkflowRequest, ProductDiagnosisTab } from './diagnosis-tab'
import { ProductOptimizerTab } from './optimizer-tab'
import { StoreOverviewTab } from './overview-tab'
import { PatrolApprovalTab } from './patrol-tab'
import { PeerBenchmarkTab } from './peer-tab'
import { ensureStoreBrainProfile } from './profile'
import { desktopStoreBrainSessionBridge } from './session'

const STORE_BRAIN_TABS = [
  {
    description: '今天发生了什么、为什么变化、下一步先做什么。',
    icon: 'graph-line',
    id: 'overview',
    label: '经营总览'
  },
  {
    description: '逐个商品定位漏斗问题，按证据和机会值排序。',
    icon: 'pulse',
    id: 'diagnosis',
    label: '商品诊断'
  },
  {
    description: '选择真正可比的同行样本，解释差距但不照搬。',
    icon: 'compare-changes',
    id: 'peers',
    label: '同行对标'
  },
  {
    description: '制作封面、标题、简介、标签、价格与权益草稿。',
    icon: 'sparkle',
    id: 'optimizer',
    label: '优化方案'
  },
  {
    description: '管理定时巡店、审批、执行、实验和审计。',
    icon: 'checklist',
    id: 'patrol',
    label: '巡店与审批'
  }
] as const

export type StoreBrainTabId = (typeof STORE_BRAIN_TABS)[number]['id']

const DISCONNECTED_STATUS: StoreBrainConnectionStatus = {
  account: null,
  capabilities: {
    canReadBusinessMetrics: false,
    canReadProducts: false,
    canWriteBenefits: false,
    canWriteDescription: false,
    canWriteImages: false,
    canWritePrice: false,
    canWriteTags: false,
    canWriteTitle: false
  },
  connectedAt: null,
  lastVerifiedAt: null,
  selectedStore: null,
  state: 'disconnected',
  statusMessage: '尚未连接抖音来客'
}

interface AiStoreBrainViewProps extends React.ComponentProps<'section'> {
  client?: StoreBrainM0Client
  connection?: StoreBrainConnectionStatus
  cwd?: string
  ensureProfile?: () => Promise<{ created: boolean; profileId: string }>
  lastSyncedAt?: null | string
  onConnect?: () => Promise<void> | void
  onImportCookies?: () => Promise<void> | void
  onLaunchAgent?: (request: LaunchStoreBrainAgentRequest) => Promise<boolean>
  onDisconnect?: () => Promise<void> | void
  onSync?: () => Promise<void> | void
  onVerify?: () => Promise<void> | void
  sessionBridge?: StoreBrainSessionBridge
}

export interface LaunchStoreBrainAgentRequest {
  cwd: string
  profileId: string
  prompt: string
}

type ActionKind = 'agent' | 'connect' | 'cookie' | 'disconnect' | 'store' | 'sync' | 'verify'

function connectionLabel(status: StoreBrainConnectionStatus): string {
  if (status.state === 'connected') {
    return status.selectedStore?.name ?? '已连接'
  }

  if (status.state === 'connecting') {
    return '正在连接'
  }

  if (status.state === 'expired') {
    return '登录已失效'
  }

  if (status.state === 'risk_control') {
    return '需要人工验证'
  }

  if (status.state === 'error') {
    return '连接异常'
  }

  return '连接抖音来客'
}

function ActionButton({
  busy,
  children,
  icon,
  kind,
  onAction,
  variant = 'outline'
}: {
  busy: null | ActionKind
  children: React.ReactNode
  icon: string
  kind: ActionKind
  onAction?: () => Promise<void> | void
  variant?: React.ComponentProps<typeof Button>['variant']
}) {
  return (
    <Button
      disabled={busy !== null || !onAction}
      onClick={() => void onAction?.()}
      size="sm"
      type="button"
      variant={variant}
    >
      <Codicon className={cn(busy === kind && 'animate-spin')} name={busy === kind ? 'loading' : icon} />
      {children}
    </Button>
  )
}

function LockedTab({
  description,
  onConnect,
  onImportCookies
}: {
  description: string
  onConnect: () => void
  onImportCookies: () => void
}) {
  return (
    <div className="flex min-h-[28rem] items-center justify-center rounded-xl border border-dashed border-border/80 bg-muted/15 px-6">
      <div className="max-w-lg text-center">
        <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-xl border bg-background text-(--ui-text-secondary) shadow-sm">
          <Codicon className="text-xl" name="lock" />
        </span>
        <h2 className="text-base font-semibold text-foreground">连接抖音来客后启用此工作区</h2>
        <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">{description}</p>
        <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
          登录凭证只保存在 AI 店脑专用浏览器分区，不会发送给 Agent、模型或插件接口。
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          <Button onClick={onConnect} size="sm" type="button">
            <Codicon name="sign-in" />
            登录抖音来客
          </Button>
          <Button onClick={onImportCookies} size="sm" type="button" variant="outline">
            <Codicon name="file-code" />
            使用 Cookie 文件
          </Button>
        </div>
      </div>
    </div>
  )
}

function EmptyConnectedTab({ description }: { description: string }) {
  return (
    <div className="flex min-h-[28rem] items-center justify-center rounded-xl border border-dashed border-border/80 bg-muted/15 px-6">
      <div className="max-w-lg text-center">
        <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-xl border bg-background text-(--ui-text-secondary) shadow-sm">
          <Codicon className="text-xl" name="database" />
        </span>
        <h2 className="text-base font-semibold text-foreground">等待首次同步</h2>
        <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">{description}</p>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">AI 店脑不会用模拟经营数据填充页面。</p>
      </div>
    </div>
  )
}

function LoadingTab() {
  return (
    <div
      aria-live="polite"
      className="flex min-h-[28rem] items-center justify-center rounded-xl border border-dashed border-border/80 bg-muted/15 px-6"
      role="status"
    >
      <div className="max-w-lg text-center">
        <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-xl border bg-background text-(--ui-text-secondary) shadow-sm">
          <Codicon className="animate-spin text-xl" name="loading" />
        </span>
        <h2 className="text-base font-semibold text-foreground">正在读取授权数据</h2>
        <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">
          正在验证专用登录会话、门店范围和最近一次同步结果。
        </p>
      </div>
    </div>
  )
}

function DataLoadErrorTab({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="flex min-h-[28rem] items-center justify-center rounded-xl border border-destructive/30 bg-destructive/5 px-6">
      <div className="max-w-lg text-center">
        <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-xl border bg-background text-destructive shadow-sm">
          <Codicon className="text-xl" name="error" />
        </span>
        <h2 className="text-base font-semibold text-foreground">经营数据加载失败</h2>
        <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">{message}</p>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">页面不会用缓存外的模拟数据补齐本次结果。</p>
        <Button className="mt-5" onClick={onRetry} size="sm" type="button" variant="outline">
          <Codicon name="refresh" />
          重新加载
        </Button>
      </div>
    </div>
  )
}

function PendingStoreTab({ description, onVerify }: { description: string; onVerify: () => void }) {
  return (
    <div className="flex min-h-[28rem] items-center justify-center rounded-xl border border-dashed border-border/80 bg-muted/15 px-6">
      <div className="max-w-lg text-center">
        <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-xl border bg-background text-emerald-600 shadow-sm dark:text-emerald-400">
          <Codicon className="text-xl" name="verified" />
        </span>
        <h2 className="text-base font-semibold text-foreground">登录已验证，等待确认账号与门店</h2>
        <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">{description}</p>
        <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
          完成首次只读同步后才会解锁经营数据，当前不会展示模拟数据。
        </p>
        <Button className="mt-5" onClick={onVerify} size="sm" type="button" variant="outline">
          <Codicon name="verified" />
          重新验证会话
        </Button>
      </div>
    </div>
  )
}

function ReadyTab({
  activeTab,
  client,
  description,
  overview,
  onOpenOptimizer,
  onOpenPeers,
  onPeerDiscovery,
  products,
  sessionBridge,
  workflowContext
}: {
  activeTab: StoreBrainTabId
  client: StoreBrainM0Client
  description: string
  overview: null | StoreOverview
  onOpenOptimizer: (request: DiagnosisWorkflowRequest) => void
  onOpenPeers: (productId: string) => void
  onPeerDiscovery?: (product: ProductSummary) => Promise<void>
  products: ProductSummary[]
  sessionBridge: StoreBrainSessionBridge
  workflowContext: DiagnosisWorkflowRequest | null
}) {
  if (products.length === 0) {
    return <EmptyConnectedTab description={description} />
  }

  if (activeTab === 'overview') {
    return <StoreOverviewTab overview={overview} products={products} />
  }

  if (activeTab === 'diagnosis') {
    return (
      <ProductDiagnosisTab
        client={client}
        initialProductId={workflowContext?.productId}
        onOpenOptimizer={onOpenOptimizer}
        onOpenPeers={onOpenPeers}
        products={products}
      />
    )
  }

  if (activeTab === 'peers') {
    return (
      <PeerBenchmarkTab
        client={client}
        initialProductId={workflowContext?.productId}
        onDiscover={onPeerDiscovery}
        products={products}
      />
    )
  }

  if (activeTab === 'optimizer') {
    return (
      <ProductOptimizerTab
        client={client}
        initialDiagnosisIds={workflowContext?.diagnosisIds}
        initialProductId={workflowContext?.productId}
        initialVersion={workflowContext?.version}
        products={products}
      />
    )
  }

  if (activeTab === 'patrol') {
    return <PatrolApprovalTab client={client} products={products} sessionBridge={sessionBridge} />
  }

  return <EmptyConnectedTab description={description} />
}

export function mergeStoreBrainConnection(
  session: StoreBrainConnectionStatus,
  business: StoreBrainConnectionStatus
): StoreBrainConnectionStatus {
  if (session.state !== 'connected' || business.state !== 'connected') {
    return session
  }

  return {
    ...business,
    connectedAt: session.connectedAt ?? business.connectedAt,
    lastVerifiedAt: session.lastVerifiedAt ?? business.lastVerifiedAt,
    state: 'connected'
  }
}

export function AiStoreBrainView({
  className,
  client = storeBrainClient,
  connection,
  cwd = '',
  ensureProfile = ensureStoreBrainProfile,
  lastSyncedAt: controlledLastSyncedAt = null,
  onConnect,
  onImportCookies,
  onLaunchAgent,
  onDisconnect,
  onSync,
  onVerify,
  sessionBridge = desktopStoreBrainSessionBridge,
  ...props
}: AiStoreBrainViewProps) {
  const [activeTab, setActiveTab] = useState<StoreBrainTabId>('overview')
  const [busy, setBusy] = useState<null | ActionKind>(null)
  const [actionError, setActionError] = useState<null | string>(null)
  const [sessionStatus, setSessionStatus] = useState<StoreBrainConnectionStatus>(connection ?? DISCONNECTED_STATUS)
  const [cookiePreview, setCookiePreview] = useState<CookieImportPreview | null>(null)
  const [dataLoadError, setDataLoadError] = useState<null | string>(null)
  const [initializing, setInitializing] = useState(connection === undefined)
  const [overview, setOverview] = useState<null | StoreOverview>(null)
  const [products, setProducts] = useState<ProductSummary[]>([])
  const [refreshRequest, setRefreshRequest] = useState(0)
  const [stores, setStores] = useState<StoreSummary[]>([])
  const [syncedAt, setSyncedAt] = useState<null | string>(controlledLastSyncedAt)
  const [workflowContext, setWorkflowContext] = useState<DiagnosisWorkflowRequest | null>(null)
  const effectiveConnection = connection ?? sessionStatus
  const dataUnlocked = canReadStoreBrainData(effectiveConnection)
  const activeDefinition = STORE_BRAIN_TABS.find(tab => tab.id === activeTab) ?? STORE_BRAIN_TABS[0]

  useEffect(() => {
    if (connection) {
      setSessionStatus(connection)
      setDataLoadError(null)
      setInitializing(false)

      return
    }

    let cancelled = false

    const refresh = () => {
      void Promise.resolve()
        .then(() => ensureProfile())
        .then(() => Promise.all([sessionBridge.status(), client.getConnection()]))
        .then(async ([session, business]) => {
          if (cancelled) {
            return
          }

          const merged = mergeStoreBrainConnection(session, business)
          setSessionStatus(merged)
          setDataLoadError(null)

          if (canReadStoreBrainData(merged) && merged.selectedStore) {
            const to = new Date()
            const from = new Date(to.getTime() - 7 * 24 * 60 * 60 * 1_000)

            const [availableStores, page, nextOverview] = await Promise.all([
              Promise.resolve(client.listStores())
                .then(value => value ?? [merged.selectedStore!])
                .catch(() => [merged.selectedStore!]),
              client.listProducts({ limit: 100, storeId: merged.selectedStore.id }),
              client.getOverview(merged.selectedStore.id, {
                from: from.toISOString(),
                timezone: 'Asia/Shanghai',
                to: to.toISOString()
              })
            ])

            if (!cancelled) {
              setOverview(nextOverview)
              setProducts(page.items)
              setStores(availableStores)
              setSyncedAt(nextOverview.freshnessAt)
            }
          }
        })
        .catch(error => {
          if (!cancelled) {
            setDataLoadError(error instanceof Error ? error.message : '无法读取 AI 店脑经营数据。')
          }
        })
        .finally(() => {
          if (!cancelled) {
            setInitializing(false)
          }
        })
    }

    refresh()
    const interval = window.setInterval(refresh, sessionStatus.state === 'connecting' ? 2_000 : 10_000)

    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [client, connection, ensureProfile, refreshRequest, sessionBridge, sessionStatus.state])

  async function run(kind: ActionKind, action?: () => Promise<void> | void) {
    if (!action || busy) {
      return
    }

    setBusy(kind)
    setActionError(null)

    try {
      await action()
    } catch (error) {
      setActionError(error instanceof Error ? error.message : '操作失败，请稍后重试。')
    } finally {
      setBusy(null)
    }
  }

  const connect = () => run('connect', onConnect ?? (async () => setSessionStatus(await sessionBridge.openLogin())))

  const importCookies = () =>
    run('cookie', onImportCookies ?? (async () => setCookiePreview(await sessionBridge.selectCookieFile())))

  const verify = () => run('verify', onVerify ?? (async () => setSessionStatus(await sessionBridge.verify())))

  const disconnect = () => {
    const confirmed = window.confirm(
      '断开后只会清除 AI 店脑专用浏览器分区中的抖音来客登录凭证；已同步的本地经营历史、方案和审计记录会保留。确认断开吗？'
    )

    if (!confirmed) {
      return Promise.resolve()
    }

    return run('disconnect', async () => {
      if (onDisconnect) {
        await onDisconnect()
        setSessionStatus(DISCONNECTED_STATUS)
      } else {
        setSessionStatus(await sessionBridge.disconnect())
      }

      setOverview(null)
      setProducts([])
      setStores([])
      setSyncedAt(null)
      setWorkflowContext(null)
    })
  }

  const selectStore = (storeId: string) =>
    run('store', async () => {
      setOverview(null)
      setProducts([])
      setSyncedAt(null)
      setWorkflowContext(null)

      const business = await client.selectStore(storeId)
      const session = await sessionBridge.status()
      const merged = mergeStoreBrainConnection(session, business)
      setSessionStatus(merged)

      if (!merged.selectedStore || !canReadStoreBrainData(merged)) {
        return
      }

      const to = new Date()
      const from = new Date(to.getTime() - 7 * 24 * 60 * 60 * 1_000)

      const [page, nextOverview] = await Promise.all([
        client.listProducts({ limit: 100, storeId: merged.selectedStore.id }),
        client.getOverview(merged.selectedStore.id, {
          from: from.toISOString(),
          timezone: 'Asia/Shanghai',
          to: to.toISOString()
        })
      ])

      setOverview(nextOverview)
      setProducts(page.items)
      setSyncedAt(nextOverview.freshnessAt)
    })

  async function cancelCookiePreview() {
    const importId = cookiePreview?.importId
    setCookiePreview(null)

    if (importId) {
      await sessionBridge.cancelCookieImport(importId).catch(() => false)
    }
  }

  const commitCookiePreview = () =>
    run('cookie', async () => {
      if (!cookiePreview) {
        return
      }

      const status = await sessionBridge.commitCookieImport(cookiePreview.importId)
      setCookiePreview(null)
      setSessionStatus(status)
    })

  const sync = () =>
    run(
      'sync',
      onSync ??
        (async () => {
          await ensureProfile()
          const range = latestCompletedChinaDaysRange()
          const completed = await sessionBridge.syncAuthorizedSnapshot({ range })
          const business = await client.getConnection()
          const session = await sessionBridge.status()
          const merged = mergeStoreBrainConnection(session, business)
          setSessionStatus(merged)
          setSyncedAt(completed.completedAt)

          if (merged.selectedStore) {
            const [availableStores, page, nextOverview] = await Promise.all([
              Promise.resolve(client.listStores())
                .then(value => value ?? [merged.selectedStore!])
                .catch(() => [merged.selectedStore!]),
              client.listProducts({ limit: 100, storeId: merged.selectedStore.id }),
              client.getOverview(merged.selectedStore.id, {
                ...range
              })
            ])

            setOverview(nextOverview)
            setProducts(page.items)
            setStores(availableStores)
          }
        })
    )

  const launchAgent = () =>
    run('agent', async () => {
      if (!onLaunchAgent) {
        return
      }

      const { profileId } = await ensureProfile()
      const prompt = buildStoreBrainAgentPrompt({ tabLabel: activeDefinition.label })
      const launched = await onLaunchAgent({ cwd, profileId, prompt })

      if (!launched) {
        throw new Error('Hermes 未能打开 AI 店脑 Agent 会话。')
      }
    })

  const launchPeerDiscovery = async (product: ProductSummary) => {
    if (!onLaunchAgent) {
      throw new Error('Hermes 当前不能打开 AI 店脑 Agent。')
    }

    const { profileId } = await ensureProfile()

    const prompt = buildPeerDiscoveryPrompt({
      priceFen: product.content.priceFen,
      productId: product.id,
      storeId: product.storeId,
      title: product.content.title
    })

    const launched = await onLaunchAgent({ cwd, profileId, prompt })

    if (!launched) {
      throw new Error('Hermes 未能打开同行发现 Agent 会话。')
    }
  }

  const openPeers = (productId: string) => {
    setWorkflowContext({ diagnosisIds: [], productId })
    setActiveTab('peers')
  }

  const openOptimizer = (request: DiagnosisWorkflowRequest) => {
    setWorkflowContext(request)
    setActiveTab('optimizer')
  }

  return (
    <section
      className={cn('flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-background', className)}
      data-testid="ai-store-brain-view"
      {...props}
    >
      <header className="shrink-0 border-b border-border/70 px-6 pb-4 pt-[calc(var(--titlebar-height)+1rem)]">
        <div className="mx-auto flex w-full max-w-[96rem] items-start justify-between gap-6">
          <div>
            <div className="flex items-center gap-2">
              <span className="flex size-8 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <Codicon className="text-lg" name="lightbulb-autofix" />
              </span>
              <div>
                <h1 className="text-lg font-semibold tracking-tight">AI 店脑</h1>
                <p className="text-xs text-(--ui-text-tertiary)">从后台数据到可审批增长动作</p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2">
            {effectiveConnection.state === 'connected' && stores.length > 0 && (
              <select
                aria-label="当前门店"
                className="h-8 max-w-56 rounded-md border bg-background px-2 text-xs"
                disabled={busy !== null || dataLoadError !== null}
                onChange={event => void selectStore(event.target.value)}
                value={effectiveConnection.selectedStore?.id ?? ''}
              >
                {stores.map(store => (
                  <option key={store.id} value={store.id}>
                    {store.name}
                  </option>
                ))}
              </select>
            )}
            <Badge
              className="h-8 gap-1.5 rounded-md px-2.5"
              variant={
                effectiveConnection.state === 'connected'
                  ? 'default'
                  : effectiveConnection.state === 'error'
                    ? 'destructive'
                    : 'outline'
              }
            >
              <span
                className={cn(
                  'size-1.5 rounded-full',
                  effectiveConnection.state === 'connected' ? 'bg-emerald-500' : 'bg-(--ui-text-tertiary)'
                )}
              />
              {connectionLabel(effectiveConnection)}
            </Badge>
            <span className="px-1 text-xs text-(--ui-text-tertiary)">
              {syncedAt ? `同步于 ${new Date(syncedAt).toLocaleString('zh-CN')}` : '尚未同步'}
            </span>
            {effectiveConnection.state === 'connected' ? (
              <>
                <ActionButton busy={busy} icon="verified" kind="verify" onAction={verify}>
                  验证会话
                </ActionButton>
                <ActionButton busy={busy} icon="debug-disconnect" kind="disconnect" onAction={disconnect}>
                  断开
                </ActionButton>
                <ActionButton busy={busy} icon="sync" kind="sync" onAction={sync}>
                  {dataUnlocked ? '同步数据' : '首次同步'}
                </ActionButton>
              </>
            ) : (
              <ActionButton busy={busy} icon="sign-in" kind="connect" onAction={connect} variant="default">
                登录抖音来客
              </ActionButton>
            )}
            <ActionButton busy={busy} icon="sparkle" kind="agent" onAction={onLaunchAgent ? launchAgent : undefined}>
              打开 AI 店脑 Agent
            </ActionButton>
          </div>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto w-full max-w-[96rem]">
          {actionError && (
            <Alert className="mb-4" variant="destructive">
              <Codicon name="error" />
              <AlertTitle>操作未完成</AlertTitle>
              <AlertDescription>{actionError}</AlertDescription>
            </Alert>
          )}

          {dataLoadError && products.length > 0 && (
            <Alert className="mb-4" data-testid="store-brain-stale-data-warning">
              <Codicon name="warning" />
              <AlertTitle>服务暂时繁忙，正在显示上次成功读取的数据</AlertTitle>
              <AlertDescription>
                {syncedAt ? `数据截止 ${new Date(syncedAt).toLocaleString('zh-CN')}。` : '当前数据时间未知。'}
                恢复连接前请勿将页面内容视为实时数据。
              </AlertDescription>
            </Alert>
          )}

          <Tabs onValueChange={value => setActiveTab(value as StoreBrainTabId)} value={activeTab}>
            <TabsList className="grid h-auto w-full grid-cols-5 gap-1 rounded-xl bg-muted/70 p-1.5">
              {STORE_BRAIN_TABS.map(tab => (
                <TabsTrigger className="h-9" key={tab.id} value={tab.id}>
                  <Codicon name={tab.icon} />
                  {tab.label}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>

          <div className="mt-4" key={activeDefinition.id} role="tabpanel">
            {initializing ? (
              <LoadingTab />
            ) : dataLoadError && products.length === 0 ? (
              <DataLoadErrorTab
                message={dataLoadError}
                onRetry={() => {
                  setDataLoadError(null)
                  setInitializing(true)
                  setRefreshRequest(value => value + 1)
                }}
              />
            ) : dataUnlocked ? (
              <ReadyTab
                activeTab={activeTab}
                client={client}
                description={activeDefinition.description}
                onOpenOptimizer={openOptimizer}
                onOpenPeers={openPeers}
                onPeerDiscovery={onLaunchAgent ? launchPeerDiscovery : undefined}
                overview={overview}
                products={products}
                sessionBridge={sessionBridge}
                workflowContext={workflowContext}
              />
            ) : effectiveConnection.state === 'connected' ? (
              <PendingStoreTab description={activeDefinition.description} onVerify={() => void verify()} />
            ) : (
              <LockedTab
                description={activeDefinition.description}
                onConnect={() => void connect()}
                onImportCookies={() => void importCookies()}
              />
            )}
          </div>
        </div>
      </div>

      <Dialog
        onOpenChange={open => {
          if (!open) {
            void cancelCookiePreview()
          }
        }}
        open={cookiePreview !== null}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>确认导入 Cookie</DialogTitle>
            <DialogDescription>
              文件已在 Electron 主进程本地解析。下面只显示脱敏摘要，Cookie 值不会进入页面、日志或 Agent。
            </DialogDescription>
          </DialogHeader>
          {cookiePreview && (
            <dl className="grid grid-cols-2 gap-3 rounded-lg border bg-muted/20 p-3 text-sm">
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">可导入</dt>
                <dd className="mt-1 font-medium">{cookiePreview.acceptedCount} 条</dd>
              </div>
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">拒绝</dt>
                <dd className="mt-1 font-medium">{cookiePreview.rejectedCount} 条</dd>
              </div>
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">域名范围</dt>
                <dd className="mt-1 font-medium">{cookiePreview.domainCount} 个抖音域名</dd>
              </div>
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">最早到期</dt>
                <dd className="mt-1 font-medium">
                  {cookiePreview.earliestExpiryAt
                    ? new Date(cookiePreview.earliestExpiryAt).toLocaleString('zh-CN')
                    : '会话 Cookie'}
                </dd>
              </div>
            </dl>
          )}
          <Alert variant="warning">
            <Codicon name="shield" />
            <AlertTitle>只导入抖音来客范围</AlertTitle>
            <AlertDescription>
              系统会拒绝非 douyin.com / life.douyin.com 域名，验证失败会自动清除本次导入项。
            </AlertDescription>
          </Alert>
          <DialogFooter>
            <Button disabled={busy !== null} onClick={() => void cancelCookiePreview()} type="button" variant="outline">
              取消
            </Button>
            <Button disabled={busy !== null} onClick={() => void commitCookiePreview()} type="button">
              {busy === 'cookie' && <Codicon className="animate-spin" name="loading" />}
              确认导入并验证
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  )
}
