import type { BenchmarkAccount, BenchmarkAccountDetail, DouyinLeadClient } from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { douyinLeadErrorState } from '../client'
import { useRouteStringParam } from '../../hooks/use-route-string-param'

export type BenchmarkAccountsClient = Pick<
  DouyinLeadClient,
  'createBenchmarkAccount' | 'getBenchmarkAccount' | 'listBenchmarkAccounts' | 'startBenchmarkResearch'
>

interface BenchmarkAccountsPageProps {
  className?: string
  client: BenchmarkAccountsClient
}

function metricLabel(value: null | number | undefined): string {
  return value === null || value === undefined ? '未知' : String(value)
}

function statusLabel(status: string): string {
  switch (status) {
    case 'ready':
      return '待研究'
    case 'queued':
      return '排队中'
    case 'running':
      return '研究中'
    case 'completed':
      return '已完成'
    case 'partial':
      return '部分数据'
    case 'failed':
      return '失败'
    case 'unsupported':
      return '能力不可用'
    default:
      return status
  }
}

function numericCoverage(coverage: Record<string, unknown>, key: string): number | null {
  const value = coverage[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function formatDataTime(value: null | string | undefined): string {
  if (!value) return '未知'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString('zh-CN', { hour12: false })
}

export function BenchmarkAccountsPage({ className, client }: BenchmarkAccountsPageProps) {
  const queryClient = useQueryClient()
  const [selectedAccountId, setSelectedAccountId] = useRouteStringParam('account')
  const [profileUrl, setProfileUrl] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)

  const accountsQuery = useQuery({
    queryFn: () => client.listBenchmarkAccounts({ limit: 50 }),
    queryKey: ['douyin-lead', 'benchmark-accounts']
  })

  const accounts = accountsQuery.data?.items ?? []
  const activeAccountId =
    selectedAccountId && accounts.some(account => account.id === selectedAccountId)
      ? selectedAccountId
      : accounts[0]?.id || null

  useEffect(() => {
    if (activeAccountId && activeAccountId !== selectedAccountId) {
      setSelectedAccountId(activeAccountId)
    }
  }, [activeAccountId, selectedAccountId, setSelectedAccountId])

  const detailQuery = useQuery({
    enabled: Boolean(activeAccountId),
    queryFn: () => client.getBenchmarkAccount(activeAccountId as string),
    queryKey: ['douyin-lead', 'benchmark-account', activeAccountId]
  })

  const createMutation = useMutation({
    mutationFn: () =>
      client.createBenchmarkAccount({
        displayName: displayName.trim() || undefined,
        profileUrl: profileUrl.trim()
      }),
    onError: error => setActionError(douyinLeadErrorState(error, '添加对标账号失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async account => {
      setProfileUrl('')
      setDisplayName('')
      setSelectedAccountId(account.id)
      await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'benchmark-accounts'] })
    }
  })

  const researchMutation = useMutation({
    mutationFn: (accountId: string) => client.startBenchmarkResearch(accountId),
    onError: error => setActionError(douyinLeadErrorState(error, '启动公开研究失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async detail => {
      setSelectedAccountId(detail.account.id)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'benchmark-accounts'] }),
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'benchmark-account', detail.account.id] })
      ])
    }
  })

  const detail: BenchmarkAccountDetail | null = detailQuery.data ?? null
  const snapshot = detail?.latestSnapshot ?? null
  const summary = detail?.summaryDraft ?? null
  const coverage = snapshot?.coverage ?? {}
  const worksLimit = numericCoverage(coverage, 'worksLimit')
  const commentsPerWork = numericCoverage(coverage, 'commentsPerWork')
  const commentCapacity =
    numericCoverage(coverage, 'commentCapacity') ??
    (snapshot && commentsPerWork !== null ? snapshot.worksCollected * commentsPerWork : null)
  const completenessRate = numericCoverage(coverage, 'completenessRate')
  const missingFieldCount = numericCoverage(coverage, 'missingFieldCount')

  return (
    <main className={cn('min-h-0 flex-1 overflow-y-auto', className)}>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-5 sm:px-6 sm:py-6">
        <div>
          <h2 className="text-lg font-semibold">对标账号</h2>
          <p className="mt-1 text-sm text-(--ui-text-secondary)">
            一次深度研究一个公开账号。页面打开不会启动采集或发送回复；缺数据保持未知，不伪造结论。
          </p>
        </div>

        {actionError ? (
          <Alert variant="destructive">
            <Codicon name="error" />
            <AlertTitle>操作未完成</AlertTitle>
            <AlertDescription>
              <p>{actionError}</p>
            </AlertDescription>
          </Alert>
        ) : null}

        <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
          <h3 className="text-sm font-semibold">添加公开账号</h3>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">
            只接受公开 HTTPS 主页，例如 https://www.douyin.com/user/&lt;id&gt;。不保存手机号、私信或 Cookie。
          </p>
          <div className="mt-3 grid gap-3 md:grid-cols-[minmax(0,1.4fr)_minmax(0,0.8fr)_auto]">
            <Input
              aria-label="公开主页链接"
              onChange={event => setProfileUrl(event.target.value)}
              placeholder="https://www.douyin.com/user/..."
              value={profileUrl}
            />
            <Input
              aria-label="公开昵称（可选）"
              onChange={event => setDisplayName(event.target.value)}
              placeholder="公开昵称（可选）"
              value={displayName}
            />
            <Button disabled={!profileUrl.trim() || createMutation.isPending} onClick={() => createMutation.mutate()}>
              {createMutation.isPending ? '添加中…' : '添加账号'}
            </Button>
          </div>
        </section>

        <div className="grid gap-4 xl:grid-cols-[minmax(16rem,0.8fr)_minmax(0,1.4fr)]">
          <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <h3 className="text-sm font-semibold">账号列表</h3>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">首版不支持跨账号排名。</p>
            </div>
            {accountsQuery.isPending ? (
              <div className="grid gap-2 p-4">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            ) : accounts.length === 0 ? (
              <div className="grid min-h-40 place-items-center px-4 py-8 text-center text-sm text-(--ui-text-secondary)">
                还没有公开对标账号
              </div>
            ) : (
              <div className="divide-y divide-(--ui-stroke-tertiary)">
                {accounts.map((account: BenchmarkAccount) => {
                  const active = account.id === activeAccountId
                  return (
                    <button
                      className={cn(
                        'flex w-full flex-col items-start gap-2 px-4 py-3 text-left',
                        active && 'bg-(--ui-control-active-background)/40'
                      )}
                      key={account.id}
                      onClick={() => setSelectedAccountId(account.id)}
                      type="button"
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <p className="text-sm font-medium text-(--ui-text-primary)">
                          {account.displayName || account.platformAccountId || '未命名公开账号'}
                        </p>
                        <Badge variant={account.researchStatus === 'unsupported' ? 'muted' : 'default'}>
                          {statusLabel(account.researchStatus)}
                        </Badge>
                      </div>
                      <p className="line-clamp-1 text-xs text-(--ui-text-tertiary)">{account.profileUrl}</p>
                    </button>
                  )
                })}
              </div>
            )}
          </section>

          <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3">
              <div>
                <h3 className="text-sm font-semibold">账号深度研究</h3>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">身份卡、主页快照、覆盖范围和可追溯证据。</p>
              </div>
              {activeAccountId ? (
                <Button
                  disabled={researchMutation.isPending}
                  onClick={() => researchMutation.mutate(activeAccountId)}
                  size="xs"
                  variant="secondary"
                >
                  {researchMutation.isPending ? '研究中…' : '开始公开研究'}
                </Button>
              ) : null}
            </div>

            {!activeAccountId ? (
              <div className="grid min-h-56 place-items-center px-4 py-10 text-center text-sm text-(--ui-text-secondary)">
                先添加并选择一个公开账号
              </div>
            ) : detailQuery.isPending ? (
              <div className="grid gap-2 p-4">
                <Skeleton className="h-24 w-full" />
                <Skeleton className="h-32 w-full" />
              </div>
            ) : detailQuery.error || !detail ? (
              <div className="grid min-h-56 place-items-center px-4 py-10 text-center text-sm text-destructive">
                账号详情加载失败
              </div>
            ) : (
              <div className="grid gap-4 p-4">
                <article className="rounded-lg border border-(--ui-stroke-tertiary) p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h4 className="text-base font-semibold">
                        {detail.account.displayName || detail.account.platformAccountId || '公开账号'}
                      </h4>
                      <a
                        className="mt-1 block text-xs text-(--ui-text-tertiary) hover:underline"
                        href={detail.account.profileUrl}
                        rel="noreferrer"
                        target="_blank"
                      >
                        {detail.account.profileUrl}
                      </a>
                    </div>
                    <Badge variant={detail.account.researchStatus === 'unsupported' ? 'muted' : 'default'}>
                      {statusLabel(detail.account.researchStatus)}
                    </Badge>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    {[
                      ['粉丝', snapshot?.followerCount],
                      ['关注', snapshot?.followingCount],
                      ['获赞', snapshot?.totalFavorited],
                      ['作品数', snapshot?.awemeCount]
                    ].map(([label, value]) => (
                      <div className="rounded-md bg-(--ui-surface-secondary) px-3 py-2" key={String(label)}>
                        <p className="text-[0.7rem] text-(--ui-text-tertiary)">{label}</p>
                        <p className="mt-1 text-sm font-semibold">{metricLabel(value as null | number)}</p>
                      </div>
                    ))}
                  </div>
                </article>

                {!detail.capability.supported ? (
                  <Alert variant="warning">
                    <Codicon name="warning" />
                    <AlertTitle>能力不可用</AlertTitle>
                    <AlertDescription>
                      <p>{detail.capability.message}</p>
                    </AlertDescription>
                  </Alert>
                ) : null}

                <div className="grid gap-4 lg:grid-cols-2">
                  <article className="rounded-lg border border-(--ui-stroke-tertiary) p-4">
                    <h4 className="text-sm font-semibold">采集覆盖与数据时间</h4>
                    <dl className="mt-3 grid gap-2 text-sm">
                      <div className="flex justify-between gap-3">
                        <dt className="text-(--ui-text-tertiary)">快照状态</dt>
                        <dd>{snapshot ? statusLabel(snapshot.status) : '尚无快照'}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-(--ui-text-tertiary)">数据时间</dt>
                        <dd>{formatDataTime(snapshot?.dataAsOf)}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-(--ui-text-tertiary)">已采集作品</dt>
                        <dd>
                          {snapshot ? snapshot.worksCollected : 0}
                          {worksLimit === null ? '' : ` / 上限 ${worksLimit}`}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-(--ui-text-tertiary)">已采集评论</dt>
                        <dd>
                          {snapshot ? snapshot.commentsCollected : 0}
                          {commentCapacity === null ? '' : ` / 上限 ${commentCapacity}`}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-(--ui-text-tertiary)">数据完整度</dt>
                        <dd>
                          {completenessRate === null ? '未计算' : `${Math.round(completenessRate * 100)}%`}
                          {missingFieldCount ? ` · 缺 ${missingFieldCount} 项` : ''}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-(--ui-text-tertiary)">能力码</dt>
                        <dd>{detail.capability.code || '无'}</dd>
                      </div>
                    </dl>
                  </article>

                  <article className="rounded-lg border border-(--ui-stroke-tertiary) p-4">
                    <h4 className="text-sm font-semibold">研究摘要草稿</h4>
                    {summary ? (
                      <div className="mt-3 grid gap-2 text-sm">
                        <p className="leading-6 text-(--ui-text-secondary)">
                          {String(summary.narrative || '暂无摘要')}
                        </p>
                        <p className="text-xs text-(--ui-text-tertiary)">
                          置信度 {Math.round(Number(summary.confidence || 0) * 100)}% · 推断需回到公开证据确认
                        </p>
                      </div>
                    ) : (
                      <p className="mt-3 text-sm text-(--ui-text-secondary)">尚未生成研究摘要草稿。</p>
                    )}
                  </article>
                </div>

                <article className="rounded-lg border border-(--ui-stroke-tertiary) p-4">
                  <h4 className="text-sm font-semibold">公开作品与指标</h4>
                  {detail.items.length === 0 ? (
                    <p className="mt-3 text-sm text-(--ui-text-secondary)">
                      当前没有可展示的公开作品快照。能力接入前不会伪造作品列表。
                    </p>
                  ) : (
                    <div className="mt-3 divide-y divide-(--ui-stroke-tertiary)">
                      {detail.items.map(item => (
                        <div className="grid gap-1 py-3" key={item.id}>
                          <a
                            className="text-sm font-medium hover:underline"
                            href={item.url || detail.account.profileUrl}
                            rel="noreferrer"
                            target="_blank"
                          >
                            {item.title || '未命名公开作品'}
                          </a>
                          <p className="text-xs text-(--ui-text-tertiary)">
                            点赞 {metricLabel(item.diggCount)} · 评论 {metricLabel(item.commentCount)} · 分享{' '}
                            {metricLabel(item.shareCount)} · 收藏 {metricLabel(item.collectCount)}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </article>

                <article className="rounded-lg border border-(--ui-stroke-tertiary) p-4">
                  <h4 className="text-sm font-semibold">可追溯代表评论</h4>
                  {(detail.representativeComments || []).length === 0 ? (
                    <p className="mt-3 text-sm text-(--ui-text-secondary)">暂无代表评论证据。</p>
                  ) : (
                    <ul className="mt-3 grid gap-2">
                      {detail.representativeComments.map((comment, index) => (
                        <li className="rounded-md bg-(--ui-surface-secondary) px-3 py-2 text-sm" key={index}>
                          {String(comment.text || comment.commentText || JSON.stringify(comment))}
                        </li>
                      ))}
                    </ul>
                  )}
                </article>
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  )
}
