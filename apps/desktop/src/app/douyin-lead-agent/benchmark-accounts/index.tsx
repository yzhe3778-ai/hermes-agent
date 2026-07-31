import type { BenchmarkAccount, BenchmarkAccountDetail, BenchmarkItemSnapshot, DouyinLeadClient } from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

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
  | 'createBenchmarkAccount'
  | 'deleteBenchmarkAccount'
  | 'getBenchmarkAccount'
  | 'listBenchmarkAccounts'
  | 'setBenchmarkAccountArchived'
  | 'startBenchmarkResearch'
>

interface BenchmarkAccountsPageProps {
  className?: string
  client: BenchmarkAccountsClient
}

type AccountTab = 'works' | 'comments' | 'strategy'
type WorkFilter = 'all' | 'downloadable' | 'viral'
type WorkSort = 'latest' | 'play' | 'digg' | 'comment' | 'share'

function formatMetric(value: null | number | undefined): string {
  if (value === null || value === undefined) return '未知'
  return new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 }).format(value)
}

function formatDataTime(value: null | string | undefined): string {
  if (!value) return '未知'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString('zh-CN', { hour12: false })
}

function statusLabel(status: string): string {
  return ({
    completed: '已完成', failed: '失败', partial: '部分数据', queued: '排队中', ready: '待研究', running: '研究中', unsupported: '能力不可用'
  } as Record<string, string>)[status] || status
}

function sortValue(item: BenchmarkItemSnapshot, sort: WorkSort): number {
  if (sort === 'latest') return Date.parse(item.publishedAt || '') || 0
  if (sort === 'play') return item.playCount || -1
  if (sort === 'digg') return item.diggCount || -1
  if (sort === 'comment') return item.commentCount || -1
  return item.shareCount || -1
}

function IconButton({ label, name, onClick, destructive = false }: { destructive?: boolean; label: string; name: string; onClick: () => void }) {
  return (
    <button
      aria-label={label}
      className={cn(
        'grid size-8 place-items-center border border-(--ui-stroke-tertiary) text-(--ui-text-secondary) hover:bg-(--ui-surface-secondary)',
        destructive && 'hover:border-destructive hover:text-destructive'
      )}
      onClick={onClick}
      title={label}
      type="button"
    >
      <Codicon name={name} />
    </button>
  )
}

export function BenchmarkAccountsPage({ className, client }: BenchmarkAccountsPageProps) {
  const queryClient = useQueryClient()
  const [selectedAccountId, setSelectedAccountId] = useRouteStringParam('account')
  const [accountQuery, setAccountQuery] = useState('')
  const [detailOpen, setDetailOpen] = useState(false)
  const [displayName, setDisplayName] = useState('')
  const [profileUrl, setProfileUrl] = useState('')
  const [showAdd, setShowAdd] = useState(false)
  const [showArchived, setShowArchived] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [selectedWorkId, setSelectedWorkId] = useState<string | null>(null)
  const [tab, setTab] = useState<AccountTab>('works')
  const [workFilter, setWorkFilter] = useState<WorkFilter>('all')
  const [workQuery, setWorkQuery] = useState('')
  const [workSort, setWorkSort] = useState<WorkSort>('play')
  const [actionError, setActionError] = useState<string | null>(null)

  const accountsQuery = useQuery({
    // Keep archived records in the local result so the collapsed section has an
    // accurate count and restoring an account does not require a second fetch.
    queryFn: () => client.listBenchmarkAccounts({ includeArchived: true, limit: 100 }),
    queryKey: ['douyin-lead', 'benchmark-accounts']
  })
  const accounts = accountsQuery.data?.items ?? []
  const activeAccountId = selectedAccountId && accounts.some(account => account.id === selectedAccountId)
    ? selectedAccountId
    : accounts.find(account => !account.archivedAt)?.id || accounts[0]?.id || null

  useEffect(() => {
    if (activeAccountId && activeAccountId !== selectedAccountId) setSelectedAccountId(activeAccountId)
  }, [activeAccountId, selectedAccountId, setSelectedAccountId])

  const detailQuery = useQuery({
    enabled: Boolean(activeAccountId),
    queryFn: () => client.getBenchmarkAccount(activeAccountId as string),
    queryKey: ['douyin-lead', 'benchmark-account', activeAccountId]
  })

  const invalidateAccounts = async () => {
    await queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'benchmark-accounts'] })
  }
  const createMutation = useMutation({
    mutationFn: () => client.createBenchmarkAccount({ displayName: displayName.trim() || undefined, profileUrl: profileUrl.trim() }),
    onError: error => setActionError(douyinLeadErrorState(error, '添加对标账号失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async account => {
      setDisplayName('')
      setProfileUrl('')
      setShowAdd(false)
      setSelectedAccountId(account.id)
      await invalidateAccounts()
    }
  })
  const researchMutation = useMutation({
    mutationFn: (accountId: string) => client.startBenchmarkResearch(accountId),
    onError: error => setActionError(douyinLeadErrorState(error, '采集公开作品失败。').message),
    onMutate: () => setActionError(null),
    onSuccess: async result => {
      await Promise.all([
        invalidateAccounts(),
        queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'benchmark-account', result.account.id] })
      ])
    }
  })
  const archiveMutation = useMutation({
    mutationFn: ({ accountId, archived }: { accountId: string; archived: boolean }) => client.setBenchmarkAccountArchived(accountId, archived),
    onError: error => setActionError(douyinLeadErrorState(error, '更新归档状态失败。').message),
    onSuccess: async () => {
      setSelectedAccountId(null)
      await invalidateAccounts()
    }
  })
  const deleteMutation = useMutation({
    mutationFn: (accountId: string) => client.deleteBenchmarkAccount(accountId),
    onError: error => setActionError(douyinLeadErrorState(error, '删除对标账号失败。').message),
    onSuccess: async () => {
      setSelectedAccountId(null)
      await invalidateAccounts()
    }
  })

  const detail: BenchmarkAccountDetail | null = detailQuery.data ?? null
  const snapshot = detail?.latestSnapshot ?? null
  const works = detail?.items ?? []
  const filteredAccounts = accounts.filter(account => {
    const searchable = `${account.displayName || ''} ${account.platformAccountId || ''}`.toLocaleLowerCase()
    return !accountQuery.trim() || searchable.includes(accountQuery.trim().toLocaleLowerCase())
  })
  const visibleWorks = useMemo(() => works
    .filter(item => !workQuery.trim() || (item.title || '').toLocaleLowerCase().includes(workQuery.trim().toLocaleLowerCase()))
    .filter(item => workFilter === 'all' || (workFilter === 'viral' ? item.isViral : Boolean(item.downloadUrl)))
    .sort((left, right) => sortValue(right, workSort) - sortValue(left, workSort)), [works, workFilter, workQuery, workSort])
  const selectedWork = works.find(item => item.id === selectedWorkId) || null
  const selectedComments = (detail?.comments ?? []).filter(comment => !selectedWork || comment.platformItemId === selectedWork.platformItemId)
  const total = works.reduce((sum, item) => ({
    collect: sum.collect + (item.collectCount || 0), comment: sum.comment + (item.commentCount || 0), digg: sum.digg + (item.diggCount || 0), play: sum.play + (item.playCount || 0), share: sum.share + (item.shareCount || 0)
  }), { collect: 0, comment: 0, digg: 0, play: 0, share: 0 })
  const medianPlay = useMemo(() => {
    const values = works.map(item => item.playCount).filter((value): value is number => typeof value === 'number').sort((a, b) => a - b)
    return values.length ? values[Math.floor(values.length / 2)] : null
  }, [works])
  const summary = detail?.summaryDraft ?? null
  const archivedAccounts = accounts.filter(account => account.archivedAt)

  return (
    <main className={cn('min-h-0 flex-1 overflow-y-auto bg-(--ui-surface-secondary)', className)}>
      <div className="min-w-[940px]">
        {actionError ? <Alert className="m-4" variant="destructive"><Codicon name="error" /><AlertTitle>操作未完成</AlertTitle><AlertDescription>{actionError}</AlertDescription></Alert> : null}
        <div className={cn('grid min-h-full', sidebarCollapsed ? 'grid-cols-[3.5rem_minmax(0,1fr)]' : 'grid-cols-[18rem_minmax(0,1fr)]')}>
          <aside className="border-r border-(--ui-stroke-tertiary) bg-(--ui-card-background)">
            {sidebarCollapsed ? <div className="grid justify-items-center gap-3 py-3"><IconButton label="展开账号列表" name="chevron-right" onClick={() => setSidebarCollapsed(false)} /><IconButton label="添加账号" name="add" onClick={() => { setSidebarCollapsed(false); setShowAdd(true) }} /></div> : <>
              <div className="border-b border-(--ui-stroke-tertiary) p-4">
                <div className="mb-3 flex items-center justify-between"><div><h2 className="text-sm font-semibold">研究账号</h2><p className="mt-1 text-xs text-(--ui-text-tertiary)">{accounts.filter(account => !account.archivedAt).length} 个公开账号</p></div><div className="flex gap-1"><IconButton label="收起账号列表" name="chevron-left" onClick={() => setSidebarCollapsed(true)} /><IconButton label="添加账号" name="add" onClick={() => setShowAdd(value => !value)} /></div></div>
                {showAdd ? <div className="mb-3 grid gap-2 border border-(--ui-stroke-tertiary) p-2"><Input aria-label="公开主页链接" onChange={event => setProfileUrl(event.target.value)} placeholder="粘贴抖音公开主页链接" value={profileUrl} /><Input aria-label="公开昵称（可选）" onChange={event => setDisplayName(event.target.value)} placeholder="公开昵称（可选）" value={displayName} /><Button disabled={!profileUrl.trim() || createMutation.isPending} onClick={() => createMutation.mutate()} size="sm">{createMutation.isPending ? '添加中…' : '保存账号'}</Button></div> : null}
                <Input aria-label="搜索账号" onChange={event => setAccountQuery(event.target.value)} placeholder="搜索账号名称或抖音号" value={accountQuery} />
              </div>
              <div className="divide-y divide-(--ui-stroke-tertiary)">{accountsQuery.isPending ? <div className="grid gap-2 p-4"><Skeleton className="h-16 w-full" /><Skeleton className="h-16 w-full" /></div> : filteredAccounts.filter(account => !account.archivedAt).map(account => <AccountRow account={account} active={account.id === activeAccountId} key={account.id} onClick={() => setSelectedAccountId(account.id)} />)}</div>
              <button className="flex w-full items-center justify-between border-y border-(--ui-stroke-tertiary) px-4 py-3 text-left text-sm text-(--ui-text-secondary) hover:bg-(--ui-surface-secondary)" onClick={() => setShowArchived(value => !value)} type="button"><span>已归档 {archivedAccounts.length}</span><Codicon name={showArchived ? 'chevron-down' : 'chevron-right'} /></button>
              {showArchived ? <div className="divide-y divide-(--ui-stroke-tertiary)">{archivedAccounts.map(account => <AccountRow account={account} active={account.id === activeAccountId} archived key={account.id} onClick={() => setSelectedAccountId(account.id)} />)}</div> : null}
            </>}
          </aside>
          <section className="min-w-0 bg-(--ui-card-background)">
            {!detail ? <div className="grid min-h-80 place-items-center text-sm text-(--ui-text-secondary)">{detailQuery.isPending ? '正在加载账号数据…' : '选择一个对标账号查看研究结果'}</div> : <>
              <AccountHeader account={detail.account} busy={researchMutation.isPending} onArchive={() => archiveMutation.mutate({ accountId: detail.account.id, archived: !detail.account.archivedAt })} onDelete={() => { if (window.confirm('删除后会清除该账号的全部研究快照，确定继续吗？')) deleteMutation.mutate(detail.account.id) }} onResearch={() => researchMutation.mutate(detail.account.id)} snapshot={snapshot} />
              <nav aria-label="对标账号视图" className="flex h-12 items-end gap-6 border-b border-(--ui-stroke-tertiary) px-5">{([['works', '作品库'], ['comments', '评论洞察'], ['strategy', '账号打法']] as const).map(([value, label]) => <button className={cn('h-12 border-b-2 px-1 text-sm', tab === value ? 'border-primary text-primary' : 'border-transparent text-(--ui-text-secondary)')} key={value} onClick={() => setTab(value)} type="button">{label}</button>)}</nav>
              {tab === 'works' ? <div className="p-5"><MetricStrip medianPlay={medianPlay} snapshot={snapshot} total={total} works={works} /><div className={cn('mt-4 grid gap-0', detailOpen ? 'grid-cols-[minmax(0,1fr)_22rem]' : 'grid-cols-1')}><section className="min-w-0 border border-(--ui-stroke-tertiary)"><WorksToolbar filter={workFilter} onFilter={setWorkFilter} onQuery={setWorkQuery} onSort={setWorkSort} query={workQuery} sort={workSort} /><WorksTable items={visibleWorks} onSelect={item => { setSelectedWorkId(item.id); setDetailOpen(true) }} selectedId={selectedWork?.id || null} /></section>{detailOpen ? <WorkDetail comments={selectedComments} item={selectedWork} onClose={() => setDetailOpen(false)} /> : null}</div></div> : null}
              {tab === 'comments' ? <CommentsView comments={detail.comments ?? []} works={works} /> : null}
              {tab === 'strategy' ? <StrategyView summary={summary} total={total} works={works} /> : null}
            </>}
          </section>
        </div>
      </div>
    </main>
  )
}

function AccountRow({ account, active, archived = false, onClick }: { account: BenchmarkAccount; active: boolean; archived?: boolean; onClick: () => void }) {
  return <button className={cn('flex w-full gap-3 px-4 py-3 text-left hover:bg-(--ui-surface-secondary)', active && 'bg-primary/8', archived && 'opacity-65')} onClick={onClick} type="button"><div className="grid size-9 shrink-0 place-items-center rounded-full bg-(--ui-surface-secondary) text-xs font-semibold">{(account.displayName || '抖').slice(0, 1)}</div><div className="min-w-0 flex-1"><div className="flex items-center justify-between gap-2"><p className="truncate text-sm font-medium">{account.displayName || account.platformAccountId || '未命名公开账号'}</p><span className="size-1.5 rounded-full bg-primary" /></div><p className="mt-1 truncate text-xs text-(--ui-text-tertiary)">{account.platformAccountId || account.profileUrl}</p><p className="mt-1 text-[0.7rem] text-(--ui-text-tertiary)">{statusLabel(account.researchStatus)} · {formatDataTime(account.updatedAt)}</p></div></button>
}

function AccountHeader({ account, busy, onArchive, onDelete, onResearch, snapshot }: { account: BenchmarkAccount; busy: boolean; onArchive: () => void; onDelete: () => void; onResearch: () => void; snapshot: BenchmarkAccountDetail['latestSnapshot'] }) {
  const metrics = [['粉丝', snapshot?.followerCount], ['获赞', snapshot?.totalFavorited], ['主页作品数', snapshot?.awemeCount], ['已采集作品', snapshot?.worksCollected]]
  return <header className="grid grid-cols-[minmax(15rem,1.3fr)_minmax(22rem,1fr)_auto] items-center gap-5 border-b border-(--ui-stroke-tertiary) px-5 py-4"><div className="flex min-w-0 items-center gap-3"><div className="grid size-14 shrink-0 place-items-center rounded-full bg-(--ui-surface-secondary) text-xl font-semibold">{(account.displayName || '抖').slice(0, 1)}</div><div className="min-w-0"><div className="flex items-center gap-2"><h3 className="truncate text-lg font-semibold">{account.displayName || account.platformAccountId || '公开账号'}</h3><Badge variant="default">{statusLabel(account.researchStatus)}</Badge></div><a className="mt-1.5 block truncate text-xs text-(--ui-text-tertiary) hover:text-primary hover:underline" href={account.profileUrl} rel="noreferrer" target="_blank">{account.profileUrl}</a><p className="mt-1 text-xs text-(--ui-text-tertiary)">更新于 {formatDataTime(snapshot?.dataAsOf)}</p></div></div><dl className="grid grid-cols-4 divide-x divide-(--ui-stroke-tertiary)">{metrics.map(([label, value]) => <div className="min-w-[4.75rem] px-3 text-center" key={String(label)}><dt className="text-xs text-(--ui-text-tertiary)">{label}</dt><dd className="mt-1 text-lg font-semibold">{formatMetric(value as number | null | undefined)}</dd></div>)}</dl><div className="flex justify-end gap-2"><Button disabled={busy} onClick={onResearch} size="sm"><Codicon name={busy ? 'loading' : 'refresh'} spinning={busy} />{busy ? '采集中…' : '重新采集'}</Button><IconButton label={account.archivedAt ? '恢复账号' : '归档账号'} name={account.archivedAt ? 'unarchive' : 'archive'} onClick={onArchive} /><IconButton destructive label="删除账号" name="trash" onClick={onDelete} /></div></header>
}

function MetricStrip({ medianPlay, snapshot, total, works }: { medianPlay: null | number; snapshot: BenchmarkAccountDetail['latestSnapshot']; total: { collect: number; comment: number; digg: number; play: number; share: number }; works: BenchmarkItemSnapshot[] }) {
  const values = [['全部作品', works.length], ['总播放量', total.play], ['中位播放量', medianPlay], ['爆款作品', works.filter(item => item.isViral).length], ['可下载作品', works.filter(item => item.downloadUrl).length], ['数据覆盖率', snapshot?.status === 'completed' ? '100%' : '部分']]
  return <div className="grid grid-cols-6 divide-x divide-(--ui-stroke-tertiary) border border-(--ui-stroke-tertiary)">{values.map(([label, value]) => <div className="px-4 py-3" key={String(label)}><p className="text-xs text-(--ui-text-tertiary)">{label}</p><p className={cn('mt-1 text-lg font-semibold', label === '爆款作品' && value !== 0 && 'text-orange-600')}>{typeof value === 'number' ? formatMetric(value) : value}</p></div>)}</div>
}

function WorksToolbar({ filter, onFilter, onQuery, onSort, query, sort }: { filter: WorkFilter; onFilter: (value: WorkFilter) => void; onQuery: (value: string) => void; onSort: (value: WorkSort) => void; query: string; sort: WorkSort }) {
  return <div className="flex h-14 items-center gap-3 border-b border-(--ui-stroke-tertiary) px-3"><Input aria-label="搜索作品标题" className="h-8 w-52" onChange={event => onQuery(event.target.value)} placeholder="搜索作品标题或简介" value={query} /><div className="flex shrink-0 border border-(--ui-stroke-tertiary)">{([['all', '全部'], ['viral', '爆款'], ['downloadable', '有下载']] as const).map(([value, label]) => <button className={cn('h-8 whitespace-nowrap px-3 text-xs', filter === value && 'bg-primary text-primary-foreground')} key={value} onClick={() => onFilter(value)} type="button">{label}</button>)}</div><label className="ml-auto flex shrink-0 items-center gap-2 text-xs text-(--ui-text-secondary)">排序<select className="h-8 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) px-2" onChange={event => onSort(event.target.value as WorkSort)} value={sort}><option value="play">播放量（高到低）</option><option value="digg">点赞（高到低）</option><option value="comment">评论（高到低）</option><option value="share">转发（高到低）</option><option value="latest">最新发布</option></select></label></div>
}

function WorksTable({ items, onSelect, selectedId }: { items: BenchmarkItemSnapshot[]; onSelect: (item: BenchmarkItemSnapshot) => void; selectedId: null | string }) {
  const grid = 'grid-cols-[minmax(22rem,2.5fr)_7rem_repeat(5,minmax(3.8rem,.7fr))_3.5rem]'
  return <div className="min-w-0"><div className={cn('grid gap-2 border-b border-(--ui-stroke-tertiary) px-3 py-2 text-[0.7rem] text-(--ui-text-tertiary)', grid)}><span>作品与简介</span><span>发布时间</span><span>播放</span><span>点赞</span><span>评论</span><span>转发</span><span>收藏</span><span>下载</span></div>{items.length === 0 ? <p className="p-8 text-center text-sm text-(--ui-text-secondary)">没有符合当前筛选条件的作品</p> : items.map(item => <button className={cn('grid w-full items-center gap-2 border-b border-(--ui-stroke-tertiary) px-3 py-2.5 text-left hover:bg-(--ui-surface-secondary)', grid, selectedId === item.id && 'bg-primary/6')} key={item.id} onClick={() => onSelect(item)} type="button"><div className="flex min-w-0 items-center gap-3"><Cover coverUrl={item.coverUrl} /><div className="min-w-0"><div className="flex items-center gap-2"><p className="truncate text-sm font-medium">{item.title || '未命名公开作品'}</p>{item.isViral ? <Badge variant="default">爆款</Badge> : null}</div><p className="mt-1 line-clamp-2 text-xs leading-5 text-(--ui-text-tertiary)">{item.title || '未提供视频简介'}</p></div></div><span className="text-xs leading-5 text-(--ui-text-secondary)">{formatDataTime(item.publishedAt)}</span><span className="text-sm">{formatMetric(item.playCount)}</span><span className="text-sm">{formatMetric(item.diggCount)}</span><span className="text-sm">{formatMetric(item.commentCount)}</span><span className="text-sm">{formatMetric(item.shareCount)}</span><span className="text-sm">{formatMetric(item.collectCount)}</span><span>{item.downloadUrl ? <Codicon name="cloud-download" /> : <span className="text-(--ui-text-tertiary)">-</span>}</span></button>)}</div>
}

function Cover({ coverUrl, large = false }: { coverUrl: null | string; large?: boolean }) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [coverUrl])
  return <div className={cn('relative shrink-0 overflow-hidden bg-(--ui-surface-secondary)', large ? 'aspect-video w-full' : 'h-16 w-28')}>{coverUrl && !failed ? <img alt="视频封面" className="size-full object-cover" loading="lazy" onError={() => setFailed(true)} referrerPolicy="no-referrer" src={coverUrl} /> : <div className="grid size-full place-items-center text-xs text-(--ui-text-tertiary)">封面暂不可用</div>}<span className="absolute bottom-1 right-1 bg-black/70 px-1 text-[0.65rem] text-white">视频</span></div>
}

function WorkDetail({ comments, item, onClose }: { comments: Array<Record<string, unknown>>; item: BenchmarkItemSnapshot | null; onClose: () => void }) {
  if (!item) return <aside className="border border-l-0 border-(--ui-stroke-tertiary) p-4 text-sm text-(--ui-text-secondary)">选择一条作品查看详情</aside>
  const metrics = [['播放', item.playCount], ['点赞', item.diggCount], ['评论', item.commentCount], ['转发', item.shareCount], ['收藏', item.collectCount]]
  return <aside className="border border-l-0 border-(--ui-stroke-tertiary) p-4"><div className="mb-3 flex items-center justify-between"><h4 className="text-sm font-semibold">作品详情</h4><IconButton label="关闭详情" name="close" onClick={onClose} /></div><Cover coverUrl={item.coverUrl} large /><h5 className="mt-3 text-sm font-semibold leading-6">{item.title || '未命名公开作品'}</h5><p className="mt-2 text-xs leading-5 text-(--ui-text-secondary)">{item.title || '暂无视频简介'}</p><div className="mt-3 grid grid-cols-3 gap-y-3 border-y border-(--ui-stroke-tertiary) py-3">{metrics.map(([label, value]) => <div key={String(label)}><p className="text-[0.65rem] text-(--ui-text-tertiary)">{label}</p><p className="text-sm font-medium">{formatMetric(value as number | null)}</p></div>)}</div><dl className="mt-3 grid gap-2 text-xs"><div className="flex justify-between gap-3"><dt className="text-(--ui-text-tertiary)">发布时间</dt><dd>{formatDataTime(item.publishedAt)}</dd></div><div className="flex justify-between gap-3"><dt className="text-(--ui-text-tertiary)">数据来源</dt><dd>{item.source || '未知'}</dd></div><div className="flex justify-between gap-3"><dt className="text-(--ui-text-tertiary)">下载状态</dt><dd>{item.downloadUrl ? <a className="text-primary hover:underline" href={item.downloadUrl} rel="noreferrer" target="_blank">可下载</a> : '无公开下载链接'}</dd></div></dl>{item.url ? <a className="mt-3 block text-xs text-primary hover:underline" href={item.url} rel="noreferrer" target="_blank">打开抖音作品 <Codicon name="link-external" /></a> : null}<div className="mt-5 border-t border-(--ui-stroke-tertiary) pt-3"><h5 className="text-sm font-semibold">热门评论</h5>{comments.slice(0, 8).map((comment, index) => <div className="border-b border-(--ui-stroke-tertiary) py-3 text-xs" key={index}><p className="text-(--ui-text-secondary)">{String(comment.text || '无文本内容')}</p><p className="mt-1 text-(--ui-text-tertiary)">{String(comment.authorLabel || '匿名公开用户')} · {formatDataTime(String(comment.publishedAt || ''))}</p></div>)}</div></aside>
}

function CommentsView({ comments, works }: { comments: Array<Record<string, unknown>>; works: BenchmarkItemSnapshot[] }) {
  const titles = new Map(works.map(item => [item.platformItemId, item.title]))
  return <section className="p-5"><div className="mb-4 flex items-center justify-between"><div><h4 className="text-base font-semibold">评论洞察</h4><p className="mt-1 text-xs text-(--ui-text-tertiary)">已采集 {comments.length} 条评论，保留作者、时间与关联作品。</p></div><Badge variant="default">{comments.length} 条</Badge></div><div className="divide-y border border-(--ui-stroke-tertiary)">{comments.map((comment, index) => <article className="grid grid-cols-[10rem_minmax(0,1fr)_12rem] gap-4 px-4 py-3" key={index}><div><p className="text-sm font-medium">{String(comment.authorLabel || '匿名公开用户')}</p><p className="mt-1 text-xs text-(--ui-text-tertiary)">{formatDataTime(String(comment.publishedAt || ''))}</p></div><p className="text-sm leading-6">{String(comment.text || '无文本内容')}</p><p className="text-xs text-(--ui-text-tertiary)">{titles.get(String(comment.platformItemId || '')) || '关联作品'}</p></article>)}</div></section>
}

function StrategyView({ summary, total, works }: { summary: null | Record<string, unknown>; total: { collect: number; comment: number; digg: number; play: number; share: number }; works: BenchmarkItemSnapshot[] }) {
  const evidence = Array.isArray(summary?.viralEvidence) ? summary.viralEvidence : []
  const topics = Array.isArray(summary?.topicReference) ? summary.topicReference : []
  return <section className="grid gap-5 p-5 lg:grid-cols-[minmax(0,1.4fr)_20rem]"><div><h4 className="text-base font-semibold">账号打法分析</h4><p className="mt-3 max-w-3xl text-sm leading-7 text-(--ui-text-secondary)">{String(summary?.contentStrategy || '基于公开作品标题、发布时间、互动指标和评论证据生成的研究草稿。')}</p><div className="mt-5 grid grid-cols-3 gap-3">{[['总播放', total.play], ['互动总量', total.digg + total.comment + total.share + total.collect], ['爆款作品', works.filter(item => item.isViral).length]].map(([label, value]) => <div className="border border-(--ui-stroke-tertiary) p-3" key={String(label)}><p className="text-xs text-(--ui-text-tertiary)">{label}</p><p className="mt-1 text-lg font-semibold">{formatMetric(value as number)}</p></div>)}</div><h5 className="mt-6 text-sm font-semibold">爆款证据</h5><ul className="mt-3 grid gap-2">{evidence.length ? evidence.map((item, index) => <li className="border-l-2 border-orange-500 bg-(--ui-surface-secondary) px-3 py-2 text-sm" key={index}>{String(item)}</li>) : <li className="text-sm text-(--ui-text-secondary)">暂无可用爆款证据。</li>}</ul></div><aside className="border border-(--ui-stroke-tertiary) p-4"><h5 className="text-sm font-semibold">选题参考</h5><ul className="mt-3 grid gap-2 text-sm">{topics.length ? topics.map((item, index) => <li key={index}>{index + 1}. {String(item)}</li>) : <li className="text-(--ui-text-secondary)">暂无可用选题参考。</li>}</ul><p className="mt-6 text-xs leading-5 text-(--ui-text-tertiary)">结论来自公开数据，不推断私有账号数据；请在发布前人工复核证据。</p></aside></section>
}
