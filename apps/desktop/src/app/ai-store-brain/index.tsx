import {
  canReadStoreBrainData,
  type CookieImportPreview,
  type ProductSummary,
  type StoreBrainConnectionStatus,
  type StoreBrainSessionBridge,
  type StoreOverview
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

import { storeBrainClient, type StoreBrainM0Client } from './client'
import { ProductDiagnosisTab } from './diagnosis-tab'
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

type ActionKind = 'agent' | 'connect' | 'cookie' | 'disconnect' | 'sync' | 'verify'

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
  onPeerDiscovery,
  products,
  sessionBridge
}: {
  activeTab: StoreBrainTabId
  client: StoreBrainM0Client
  description: string
  overview: null | StoreOverview
  onPeerDiscovery?: (product: ProductSummary) => Promise<void>
  products: ProductSummary[]
  sessionBridge: StoreBrainSessionBridge
}) {
  if (products.length === 0) {
    return <EmptyConnectedTab description={description} />
  }

  if (activeTab === 'overview') {
    return <StoreOverviewTab overview={overview} products={products} />
  }

  if (activeTab === 'diagnosis') {
    return <ProductDiagnosisTab client={client} products={products} />
  }

  if (activeTab === 'peers') {
    return <PeerBenchmarkTab client={client} onDiscover={onPeerDiscovery} products={products} />
  }

  if (activeTab === 'optimizer') {
    return <ProductOptimizerTab client={client} products={products} />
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
  const [overview, setOverview] = useState<null | StoreOverview>(null)
  const [products, setProducts] = useState<ProductSummary[]>([])
  const [syncedAt, setSyncedAt] = useState<null | string>(controlledLastSyncedAt)
  const effectiveConnection = connection ?? sessionStatus
  const dataUnlocked = canReadStoreBrainData(effectiveConnection)
  const activeDefinition = STORE_BRAIN_TABS.find(tab => tab.id === activeTab) ?? STORE_BRAIN_TABS[0]

  useEffect(() => {
    if (connection) {
      setSessionStatus(connection)

      return
    }

    let cancelled = false

    const refresh = () => {
      void Promise.resolve()
        .then(() => ensureProfile())
        .then(() => Promise.all([sessionBridge.status(), client.getConnection().catch(() => DISCONNECTED_STATUS)]))
        .then(async ([session, business]) => {
          if (cancelled) {
            return
          }

          const merged = mergeStoreBrainConnection(session, business)
          setSessionStatus(merged)

          if (canReadStoreBrainData(merged) && merged.selectedStore) {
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

            if (!cancelled) {
              setOverview(nextOverview)
              setProducts(page.items)
            }
          }
        })
        .catch(() => undefined)
    }

    refresh()
    const interval = window.setInterval(refresh, sessionStatus.state === 'connecting' ? 2_000 : 10_000)

    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [client, connection, ensureProfile, sessionBridge, sessionStatus.state])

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

  const disconnect = () =>
    run('disconnect', onDisconnect ?? (async () => setSessionStatus(await sessionBridge.disconnect())))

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
          const snapshot = await sessionBridge.readSnapshot()
          const to = new Date()
          const from = new Date(to.getTime() - 7 * 24 * 60 * 60 * 1_000)

          const syncRun = await client.startSync({
            range: { from: from.toISOString(), timezone: 'Asia/Shanghai', to: to.toISOString() },
            resources: ['account', 'stores', 'products', 'business_metrics'],
            storeId: snapshot.selectedStoreId
          })

          const completed = await client.ingestReadSnapshot(syncRun.id, snapshot)
          const business = await client.getConnection()
          const session = await sessionBridge.status()
          const merged = mergeStoreBrainConnection(session, business)
          setSessionStatus(merged)
          setSyncedAt(completed.completedAt)

          if (merged.selectedStore) {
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
          }
        })
    )

  const launchAgent = () =>
    run('agent', async () => {
      if (!onLaunchAgent) {
        return
      }

      const { profileId } = await ensureProfile()
      const prompt = `请先加载 ai-store-brain-analysis skill，再读取 AI 店脑已同步的脱敏业务数据。当前工作区是“${activeDefinition.label}”。先说明数据区间、数据新鲜度、缺失权限和证据 ID，再给出最多 3 个优先动作。不要读取或索要 Cookie、Token、LocalStorage 或原始 DOM；不要执行任何抖音来客写入。`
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
    const prompt = `请先加载 ai-store-brain-analysis skill，并执行其中“公开同行发现”流程。目标商品 ID：${product.id}；标题：${JSON.stringify(product.content.title)}；当前价格：${product.content.priceFen} 分；门店 ID：${product.storeId}。只用 web_search 查找公开 HTTPS 页面，选择 2—5 个可比样本，通过 hermes ai-store-brain peer-import 导入本地样本库。不要进入抖音来客商家后台，不要使用 Cookie/Token/原始 DOM，不要下载同行图片或复制大段原文，不要执行任何平台写入。完成后报告来源 URL 和导入数量。`
    const launched = await onLaunchAgent({ cwd, profileId, prompt })

    if (!launched) {
      throw new Error('Hermes 未能打开同行发现 Agent 会话。')
    }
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
            {dataUnlocked ? (
              <ReadyTab
                activeTab={activeTab}
                client={client}
                description={activeDefinition.description}
                onPeerDiscovery={onLaunchAgent ? launchPeerDiscovery : undefined}
                overview={overview}
                products={products}
                sessionBridge={sessionBridge}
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
