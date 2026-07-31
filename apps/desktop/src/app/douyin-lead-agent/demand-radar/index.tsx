import type { CreateResearchProjectInput, DemandRadar, DemandRadarTopic, DouyinLeadClient } from '@hermes/shared'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'

import { useRouteStringParam } from '../../hooks/use-route-string-param'
import { douyinLeadErrorState } from '../client'

export type DemandRadarClient = Pick<DouyinLeadClient, 'createResearchProject' | 'getDemandRadar' | 'regenerateDemandBrief'>

const EXCLUSION_LABELS: Record<string, string> = {
  analysis_not_completed: '分析尚未完成',
  coverage_incomplete: '覆盖率不足',
  partial_analysis: '部分分析',
  taxonomy_version_mismatch: '分类版本不同'
}

const STAGES = ['认知问题', '方案比较', '预算询价', '购买时机', '成交意图', '明确需求', '待判断']

function percent(value: number): string {
  return String(Math.round(value * 100)) + '%'
}

function dateLabel(value: null | string): string {
  return value ? new Date(value).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' }) : '未知'
}

function changeLabel(value: null | number): string {
  if (value === null) return '尚无对比'
  if (value === 0) return '持平'
  return (value > 0 ? '+' : '') + (value * 100).toFixed(1) + 'pp'
}

function qualityLabel(quality: DemandRadar['dataQuality']): string {
  return quality.level === 'stable' ? '样本可用' : '方向性信号'
}

function Metric({ label, value, detail, warning = false }: { label: string; value: string | number; detail: string; warning?: boolean }) {
  return (
    <div className="min-w-0 border-l border-(--ui-stroke-tertiary) px-3 first:border-l-0 first:pl-0">
      <p className="text-[0.68rem] font-medium text-(--ui-text-tertiary)">{label}</p>
      <p className={cn('mt-1 text-xl font-semibold tabular-nums', warning && 'text-amber-600 dark:text-amber-300')}>{value}</p>
      <p className="mt-1 truncate text-[0.68rem] text-(--ui-text-tertiary)">{detail}</p>
    </div>
  )
}

function AiBrief({ brief, onRegenerate, pending }: { brief: DemandRadar['aiBrief']; onRegenerate: () => void; pending: boolean }) {
  const generated = brief?.status === 'generated'

  return (
    <section aria-label="AI 市场简报" className="border-y border-(--ui-stroke-tertiary) bg-(--ui-card-background) px-4 py-4 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          <Codicon className="text-primary" name="sparkle" />
          <div>
            <h3 className="text-sm font-semibold">AI 市场简报</h3>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">只基于当前公开证据生成，结论与推断均可回看。</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant={brief?.modelRef ? 'muted' : 'warn'}>{brief?.modelRef || 'AI 未配置'}</Badge>
          {brief ? <Button disabled={pending} onClick={onRegenerate} size="xs" variant="outline"><Codicon name="refresh" spinning={pending} />重新生成</Button> : null}
        </div>
      </div>
      {generated ? (
        <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(17rem,0.8fr)]">
          <div>
            <p className="text-sm leading-6">{brief.payload.summary}</p>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div className="border-l-2 border-primary pl-3"><p className="text-xs text-(--ui-text-tertiary)">最强需求</p><p className="mt-1 text-sm font-medium">{brief.payload.strongestTopic || '无法判断'}</p></div>
              <div className="border-l-2 border-amber-500 pl-3"><p className="text-xs text-(--ui-text-tertiary)">内容机会</p><p className="mt-1 text-sm leading-5">{brief.payload.contentOpportunity || '无法判断'}</p></div>
            </div>
          </div>
          <div className="border-l border-(--ui-stroke-tertiary) pl-4">
            <p className="text-xs font-medium text-(--ui-text-secondary)">可追溯结论</p>
            <ul className="mt-2 space-y-2">
              {(brief.payload.claims || []).map((claim, index) => <li className="text-xs leading-5 text-(--ui-text-secondary)" key={claim.statement + String(index)}><span className="mr-1 text-primary">[{claim.evidenceIds.length}]</span>{claim.statement}</li>)}
            </ul>
          </div>
        </div>
      ) : <p className="mt-4 text-sm leading-6 text-(--ui-text-secondary)">{brief?.errorMessage || '尚未生成 AI 简报；规则分类、趋势和公开证据仍可使用。'}</p>}
      {brief?.stale ? <p className="mt-3 text-xs text-amber-600 dark:text-amber-300">人工复核已改变主题归类，简报已过期，请重新生成。</p> : null}
    </section>
  )
}

function OpportunityMatrix({ topics, onSelect }: { topics: DemandRadarTopic[]; onSelect: (topic: DemandRadarTopic) => void }) {
  const maxCount = Math.max(1, ...topics.map(topic => topic.latest.supportCount))
  const maxChange = Math.max(0.01, ...topics.map(topic => Math.abs(topic.change.supportRateDelta || 0)))

  return (
    <section className="min-w-0 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
      <h3 className="text-sm font-semibold">需求机会矩阵</h3>
      <p className="mt-1 text-xs text-(--ui-text-tertiary)">横轴为需求规模，纵轴为支持率变化，气泡大小为高意向评论数。</p>
      <div className="relative mt-4 h-52 overflow-hidden border-b border-l border-(--ui-stroke-secondary)">
        <span className="absolute top-2 left-2 text-[0.62rem] text-(--ui-text-tertiary)">增长</span>
        <span className="absolute bottom-2 left-2 text-[0.62rem] text-(--ui-text-tertiary)">回落</span>
        <span className="absolute right-2 bottom-2 text-[0.62rem] text-(--ui-text-tertiary)">需求规模</span>
        {topics.slice(0, 8).map(topic => {
          const left = 8 + (topic.latest.supportCount / maxCount) * 80
          const top = Math.max(14, Math.min(82, 50 - ((topic.change.supportRateDelta || 0) / maxChange) * 32))
          const size = 24 + Math.min(22, topic.highIntentCount * 4)
          return <button aria-label={'查看' + topic.name} className="absolute grid -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border border-primary/45 bg-primary/15 text-[0.62rem] font-medium text-primary hover:bg-primary/25" key={topic.clusterKey} onClick={() => onSelect(topic)} style={{ left: String(left) + '%', top: String(top) + '%', height: size, width: size }}>{topic.name.slice(0, 3)}</button>
        })}
      </div>
    </section>
  )
}

function TrendChart({ topics, mode, onMode }: { topics: DemandRadarTopic[]; mode: 'count' | 'rate'; onMode: (mode: 'count' | 'rate') => void }) {
  const values = topics.flatMap(topic => topic.series.map(point => mode === 'rate' ? point.supportRate : point.supportCount))
  const maxValue = Math.max(1, ...values)

  return (
    <section className="min-w-0 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
      <div className="flex items-start justify-between gap-3"><div><h3 className="text-sm font-semibold">需求趋势</h3><p className="mt-1 text-xs text-(--ui-text-tertiary)">默认用支持率消除批次样本量差异。</p></div><div className="inline-flex bg-(--ui-bg-tertiary) p-0.5"><Button aria-pressed={mode === 'rate'} onClick={() => onMode('rate')} size="xs" variant={mode === 'rate' ? 'secondary' : 'text'}>支持率</Button><Button aria-pressed={mode === 'count'} onClick={() => onMode('count')} size="xs" variant={mode === 'count' ? 'secondary' : 'text'}>评论数</Button></div></div>
      <div className="mt-4 space-y-3">{topics.slice(0, 4).map(topic => <div className="grid grid-cols-[4.5rem_minmax(0,1fr)] items-center gap-2" key={topic.clusterKey}><span className="truncate text-xs font-medium">{topic.name}</span><div className="flex h-7 items-end gap-1 border-b border-(--ui-stroke-tertiary) pb-px">{topic.series.map(point => <span className="min-w-2 flex-1 bg-primary/65" key={point.analysisRunId} style={{ height: String(Math.max(3, ((mode === 'rate' ? point.supportRate : point.supportCount) / maxValue) * 24)) + 'px' }} title={dateLabel(point.dataAsOf)} />)}</div></div>)}</div>
    </section>
  )
}

function StageDistribution({ topics }: { topics: DemandRadarTopic[] }) {
  const stages = STAGES.map(stage => ({ stage, count: topics.filter(topic => topic.decisionStage === stage).reduce((total, topic) => total + topic.latest.supportCount, 0) })).filter(item => item.count > 0)
  const max = Math.max(1, ...stages.map(item => item.count))

  return <section className="min-w-0 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4"><h3 className="text-sm font-semibold">决策阶段分布</h3><p className="mt-1 text-xs text-(--ui-text-tertiary)">看用户卡在认知、比较、预算还是成交承接环节。</p><div className="mt-5 space-y-2.5">{stages.length ? stages.map(item => <div className="grid grid-cols-[5.5rem_minmax(0,1fr)_2rem] items-center gap-2 text-xs" key={item.stage}><span>{item.stage}</span><span className="h-2 overflow-hidden bg-(--ui-bg-tertiary)"><span className="block h-full bg-violet-500/70" style={{ width: String((item.count / max) * 100) + '%' }} /></span><span className="text-right tabular-nums">{item.count}</span></div>) : <p className="py-5 text-xs text-(--ui-text-tertiary)">尚无真实需求主题。</p>}</div></section>
}

function ContentDemand({ quality }: { quality: DemandRadar['dataQuality'] }) {
  return <section className="min-w-0 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4"><h3 className="text-sm font-semibold">内容-需求关联</h3><p className="mt-1 text-xs text-(--ui-text-tertiary)">比较作品传播表现与高意向评论率。</p><div className="mt-5 grid min-h-28 place-items-center border border-dashed border-(--ui-stroke-secondary) px-4 text-center"><div><Codicon className="text-(--ui-text-tertiary)" name="graph" /><p className="mt-2 text-xs font-medium">当前关键词采集未取得作品播放与互动指标</p><p className="mt-1 text-[0.68rem] leading-4 text-(--ui-text-tertiary)">已保留 {quality.sourceWorkCount} 条来源作品和评论证据，接入可用作品指标后显示关联点位。</p></div></div></section>
}

function TopicDrawer({ topic, onOpenChange }: { topic: DemandRadarTopic | null; onOpenChange: (open: boolean) => void }) {
  return <Sheet onOpenChange={onOpenChange} open={topic !== null}><SheetContent className="w-full sm:max-w-xl" side="right"><SheetHeader className="border-b border-(--ui-stroke-tertiary) pr-10"><SheetTitle>{topic?.name || '需求详情'}</SheetTitle><SheetDescription>{topic?.summary}</SheetDescription></SheetHeader>{topic ? <Tabs className="min-h-0 flex-1 px-4 pb-4" defaultValue="overview"><TabsList className="w-full justify-start overflow-x-auto"><TabsTrigger value="overview">主题概览</TabsTrigger><TabsTrigger value="evidence">原始证据</TabsTrigger><TabsTrigger value="content">内容机会</TabsTrigger><TabsTrigger value="method">数据口径</TabsTrigger></TabsList><TabsContent className="mt-4 space-y-4" value="overview"><div className="grid grid-cols-2 gap-3 text-xs"><Metric detail="当前完整批次" label="需求评论" value={topic.latest.supportCount + ' 条'} /><Metric detail="需求评论中的占比" label="支持率" value={percent(topic.latest.supportRate)} /><Metric detail="意图分数不低于 60" label="高意向" value={topic.highIntentCount + ' 条'} /><Metric detail="时间或联系信号" label="紧迫度" value={percent(topic.urgencyRate)} /></div><p className="border-l-2 border-primary pl-3 text-sm">典型来源：{topic.representativeEvidence[0]?.contentItem.title || '公开作品'}</p></TabsContent><TabsContent className="mt-4 space-y-3" value="evidence">{topic.representativeEvidence.map(evidence => <article className="border border-(--ui-stroke-tertiary) p-3" key={evidence.id}><div className="flex gap-3"><div className="grid h-12 w-20 shrink-0 place-items-center bg-(--ui-bg-tertiary) text-[0.62rem] text-(--ui-text-tertiary)">封面暂不可用</div><div className="min-w-0"><a className="block truncate text-xs font-medium text-primary hover:underline" href={evidence.contentItem.url} rel="noreferrer" target="_blank">{evidence.contentItem.title || '查看公开作品'}</a><p className="mt-1 text-[0.68rem] text-(--ui-text-tertiary)">{evidence.authorLabel || '公开用户'} · {dateLabel(evidence.publishedAt)}</p></div></div><p className="mt-3 text-sm leading-6">{evidence.text}</p></article>)}</TabsContent><TabsContent className="mt-4" value="content"><div className="border-l-2 border-amber-500 pl-3"><p className="text-xs text-(--ui-text-tertiary)">建议方向</p><p className="mt-2 text-sm leading-6">{topic.contentOpportunity}</p></div></TabsContent><TabsContent className="mt-4 space-y-2 text-xs leading-5 text-(--ui-text-secondary)" value="method"><p>支持率为主题需求评论数除以已分析评论数，主题来自规则分类和人工复核。</p><p>本主题覆盖 {topic.sourceWorkCount} 条来源作品，数据截至 {dateLabel(topic.latestAt)}。</p><p>封面和传播指标仅在来源实际返回时展示，缺失字段保持未知。</p></TabsContent></Tabs> : null}</SheetContent></Sheet>
}

function ProjectForm({ onCancel, onCreate, pending }: { onCancel: () => void; onCreate: (input: CreateResearchProjectInput) => void; pending: boolean }) {
  const [name, setName] = useState('')
  const [keywords, setKeywords] = useState('')
  const [audience, setAudience] = useState('')
  const [error, setError] = useState('')
  const create = () => {
    const parsed = keywords.split(/[\n,，]/).map(item => item.trim()).filter(Boolean)
    if (!name.trim() || !parsed.length) { setError('请填写项目名称和至少一个关键词。'); return }
    onCreate({ name: name.trim(), keywords: parsed, targetAudience: audience.trim(), worksLimit: 3, commentsPerWork: 20 })
  }
  return <section className="border border-primary/35 bg-primary/3 p-4"><div className="flex items-center justify-between"><div><h3 className="text-sm font-semibold">新建研究项目</h3><p className="mt-1 text-xs text-(--ui-text-tertiary)">默认锁定关键词、作品数和评论采样口径。</p></div><Button aria-label="关闭新建研究项目" onClick={onCancel} size="icon-xs" variant="ghost"><Codicon name="close" /></Button></div><div className="mt-4 grid gap-3 md:grid-cols-3"><Input aria-label="项目名称" onChange={event => setName(event.target.value)} placeholder="例如：木门装修需求" value={name} /><Input aria-label="研究关键词" onChange={event => setKeywords(event.target.value)} placeholder="木门装修，室内门" value={keywords} /><Input aria-label="目标人群" onChange={event => setAudience(event.target.value)} placeholder="正在装修的家庭" value={audience} /></div>{error ? <p className="mt-2 text-xs text-destructive">{error}</p> : null}<div className="mt-3 flex justify-end gap-2"><Button onClick={onCancel} size="xs" variant="text">取消</Button><Button disabled={pending} onClick={create} size="xs"><Codicon name="add" />创建并使用</Button></div></section>
}

export function DemandRadarPage({ className, client }: { className?: string; client: DemandRadarClient }) {
  const [comparisonKey, setComparisonKey] = useRouteStringParam('cohort')
  const [researchProjectId, setResearchProjectId] = useRouteStringParam('researchProject')
  const [includePartial, setIncludePartial] = useState(false)
  const [metricMode, setMetricMode] = useState<'count' | 'rate'>('rate')
  const [sortBy, setSortBy] = useState<'growth' | 'intent' | 'latest' | 'size'>('growth')
  const [selectedTopic, setSelectedTopic] = useState<DemandRadarTopic | null>(null)
  const [showProjectForm, setShowProjectForm] = useState(false)
  const queryClient = useQueryClient()
  const radarQuery = useQuery({
    placeholderData: previous => previous,
    queryFn: () => client.getDemandRadar({ comparisonKey: comparisonKey || undefined, includePartial, limit: 8, researchProjectId: researchProjectId || undefined }),
    queryKey: ['douyin-lead', 'demand-radar-v2', comparisonKey, researchProjectId, includePartial]
  })
  const radar = radarQuery.data
  // Older saved snapshots can be rendered while the backend migrates to V2.
  // They retain their existing trend data, but clearly receive directional quality.
  const overview = radar?.overview ?? {
    dataAsOf: null,
    fastestGrowingTopic: null,
    includedRunCount: radar?.includedRuns.length ?? 0,
    qualifiedCommentCount: 0,
    strongestTopic: null,
    topicCount: radar?.topics.length ?? 0
  }
  const dataQuality = radar?.dataQuality ?? {
    analyzedCount: 0,
    coverage: 0,
    failedCount: 0,
    inputCount: 0,
    issues: ['此快照创建于需求雷达 V2 前，缺少样本质量字段。'],
    level: 'directional' as const,
    sourceWorkCount: 0
  }
  useEffect(() => {
    if (!comparisonKey && !researchProjectId && radar?.comparisonKey) setComparisonKey(radar.comparisonKey)
  }, [comparisonKey, radar?.comparisonKey, researchProjectId, setComparisonKey])
  const createProject = useMutation({
    mutationFn: (input: CreateResearchProjectInput) => client.createResearchProject(input),
    onSuccess: project => {
      setShowProjectForm(false)
      setResearchProjectId(project.id)
      setComparisonKey(null)
      void queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'demand-radar-v2'] })
    }
  })
  const regenerateBrief = useMutation({
    mutationFn: (analysisRunId: string) => client.regenerateDemandBrief(analysisRunId),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['douyin-lead', 'demand-radar-v2'] })
  })
  const sortedTopics = useMemo(() => [...(radar?.topics || [])].sort((left, right) => {
    if (sortBy === 'growth') return (right.change.supportRateDelta || -2) - (left.change.supportRateDelta || -2)
    if (sortBy === 'intent') return right.highIntentCount - left.highIntentCount
    if (sortBy === 'latest') return right.latestAt.localeCompare(left.latestAt)
    return right.latest.supportCount - left.latest.supportCount
  }), [radar?.topics, sortBy])
  const error = radarQuery.error || createProject.error ? douyinLeadErrorState(radarQuery.error || createProject.error, '需求雷达加载失败。') : null
  const refreshBrief = () => {
    if (radar?.aiBrief) regenerateBrief.mutate(radar.aiBrief.analysisRunId)
  }
  const scopeValue = researchProjectId ? 'project:' + researchProjectId : 'comparison:' + (radar?.comparisonKey || comparisonKey || '')
  const taskHref = '?view=tasks' + (researchProjectId ? '&researchProject=' + encodeURIComponent(researchProjectId) : '')

  return (
    <main className={cn('min-h-0 flex-1 overflow-y-auto', className)}>
      <div className="mx-auto flex w-full max-w-[92rem] flex-col gap-5 px-4 py-5 sm:px-6 sm:py-6">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div><p className="text-xs font-medium text-primary">MARKET RESEARCH</p><h2 className="mt-1 text-xl font-semibold">需求雷达</h2><p className="mt-1 text-sm text-(--ui-text-secondary)">把公开评论转成可验证的市场需求、内容机会与复核线索。</p></div>
          <div className="flex gap-2"><Button onClick={() => setShowProjectForm(value => !value)} size="sm" variant="outline"><Codicon name="add" />新建项目</Button><Button asChild size="sm"><a href={taskHref}><Codicon name="refresh" />更新研究</a></Button></div>
        </header>
        {showProjectForm ? <ProjectForm onCancel={() => setShowProjectForm(false)} onCreate={input => createProject.mutate(input)} pending={createProject.isPending} /> : null}
        <section className="flex flex-wrap items-end gap-x-5 gap-y-3 border-y border-(--ui-stroke-tertiary) py-3">
          <label className="grid gap-1 text-[0.68rem] font-medium text-(--ui-text-tertiary)"><span>研究范围</span><select aria-label="选择研究范围" className="h-8 min-w-56 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) px-2 text-sm" onChange={event => { const value = event.target.value; if (value.startsWith('project:')) { setResearchProjectId(value.slice(8)); setComparisonKey(null) } else { setComparisonKey(value.slice(11)); setResearchProjectId(null) } }} value={scopeValue}><optgroup label="研究项目">{(radar?.researchProjects || []).map(project => <option key={project.id} value={'project:' + project.id}>{project.name} · {project.keywords.join('、')}</option>)}</optgroup><optgroup label="旧版比较组">{(radar?.availableComparisons || []).map(item => <option key={item.comparisonKey} value={'comparison:' + item.comparisonKey}>{item.label} · {item.eligibleRunCount} 批</option>)}</optgroup></select></label>
          {radar?.researchProject ? <p className="max-w-md truncate text-xs text-(--ui-text-secondary)">{radar.researchProject.targetAudience || '未设目标人群'} · {radar.researchProject.worksLimit} 作品 / {radar.researchProject.commentsPerWork} 评论</p> : null}
          <label className="flex items-center gap-2 text-xs text-(--ui-text-secondary)"><Checkbox checked={includePartial} onCheckedChange={checked => setIncludePartial(checked === true)} />显示部分批次</label>
          {overview.dataAsOf ? <p className="text-xs text-(--ui-text-tertiary)">数据截至 {new Date(overview.dataAsOf).toLocaleString('zh-CN')}</p> : null}
        </section>
        {error ? <Alert variant="destructive"><Codicon name="error" /><AlertTitle>需求雷达不可用</AlertTitle><AlertDescription>{error.message}</AlertDescription></Alert> : null}
        {radarQuery.isPending ? <div className="grid gap-4"><Skeleton className="h-36 w-full" /><Skeleton className="h-80 w-full" /></div> : null}
        {!radarQuery.isPending && (!radar || radar.includedRuns.length === 0) ? <section className="grid min-h-64 place-items-center border border-dashed border-(--ui-stroke-secondary) px-5 text-center"><div><p className="text-sm font-medium">还没有可比较的完整分析批次</p><p className="mt-2 max-w-xl text-xs leading-5 text-(--ui-text-tertiary)">先在任务中心完成同一研究口径的采集。页面只读取已有公开证据，不会自行启动采集。</p></div></section> : null}
        {radar && radar.includedRuns.length > 0 ? <><section className="grid gap-3 border-y border-(--ui-stroke-tertiary) py-4 sm:grid-cols-2 lg:grid-cols-5"><Metric detail="当前完整批次" label="有效需求评论" value={overview.qualifiedCommentCount} /><Metric detail={overview.strongestTopic || '暂无最强主题'} label="识别主题" value={overview.topicCount} /><Metric detail="按支持率变化" label="增长最快" value={overview.fastestGrowingTopic || '暂无'} /><Metric detail={String(radar.includedRuns.length) + ' 个完整批次'} label="来源作品" value={dataQuality.sourceWorkCount} /><Metric detail={'覆盖 ' + percent(dataQuality.coverage)} label="数据质量" value={qualityLabel(dataQuality)} warning={dataQuality.level === 'directional'} /></section>
          {dataQuality.issues.length ? <Alert><Codicon name="info" /><AlertTitle>{qualityLabel(dataQuality)}</AlertTitle><AlertDescription>{dataQuality.issues.join(' ')}</AlertDescription></Alert> : null}
          <AiBrief brief={radar.aiBrief} onRegenerate={refreshBrief} pending={regenerateBrief.isPending} />
          <section className="grid gap-4 xl:grid-cols-2"><OpportunityMatrix onSelect={setSelectedTopic} topics={sortedTopics} /><TrendChart mode={metricMode} onMode={setMetricMode} topics={sortedTopics} /><StageDistribution topics={sortedTopics} /><ContentDemand quality={dataQuality} /></section>
          <section className="border border-(--ui-stroke-tertiary) bg-(--ui-card-background)"><div className="flex flex-wrap items-center justify-between gap-3 border-b border-(--ui-stroke-tertiary) px-4 py-3"><div><h3 className="text-sm font-semibold">需求机会</h3><p className="mt-1 text-xs text-(--ui-text-tertiary)">按主题查看规模、变化、决策阶段与可复用内容动作。</p></div><label className="flex items-center gap-2 text-xs text-(--ui-text-secondary)">排序<select aria-label="需求机会排序" className="h-8 border border-(--ui-stroke-tertiary) bg-(--ui-card-background) px-2" onChange={event => setSortBy(event.target.value as typeof sortBy)} value={sortBy}><option value="growth">支持率变化</option><option value="size">需求评论数</option><option value="intent">高意向评论</option><option value="latest">最新出现</option></select></label></div><div className="overflow-x-auto"><table className="w-full min-w-[50rem] border-collapse text-left"><thead className="bg-(--ui-bg-tertiary) text-[0.68rem] font-medium text-(--ui-text-tertiary)"><tr><th className="px-4 py-2.5">主题</th><th className="px-3 py-2.5">规模 / 变化</th><th className="px-3 py-2.5">决策阶段</th><th className="px-3 py-2.5">来源</th><th className="px-3 py-2.5">推荐动作</th></tr></thead><tbody>{sortedTopics.map(topic => <tr className="border-t border-(--ui-stroke-tertiary) hover:bg-(--chrome-action-hover)" key={topic.clusterKey}><td className="px-4 py-3"><button className="text-left text-sm font-medium hover:text-primary" onClick={() => setSelectedTopic(topic)}>{topic.name}</button><p className="mt-1 max-w-64 truncate text-[0.68rem] text-(--ui-text-tertiary)">{topic.summary}</p></td><td className="px-3 py-3 text-xs"><p>{topic.latest.supportCount} 条 · {percent(topic.latest.supportRate)}</p><p className="mt-1 text-(--ui-text-tertiary)">{changeLabel(topic.change.supportRateDelta)} · 高意向 {topic.highIntentCount}</p></td><td className="px-3 py-3 text-xs"><Badge variant="muted">{topic.decisionStage}</Badge><p className="mt-1 text-(--ui-text-tertiary)">紧迫 {percent(topic.urgencyRate)}</p></td><td className="px-3 py-3 text-xs"><p>{topic.sourceWorkCount} 条作品</p><p className="mt-1 text-(--ui-text-tertiary)">{topic.sourceKinds.join('、')}</p></td><td className="max-w-80 px-3 py-3 text-xs leading-5 text-(--ui-text-secondary)">{topic.contentOpportunity}</td></tr>)}</tbody></table></div></section>
          {radar.excludedRuns.length ? <p className="text-xs text-(--ui-text-tertiary)">{radar.excludedRuns.length} 个批次未进入默认趋势：{radar.excludedRuns.map(run => EXCLUSION_LABELS[run.reason]).join('、')}。</p> : null}
        </> : null}
        <TopicDrawer onOpenChange={open => { if (!open) setSelectedTopic(null) }} topic={selectedTopic} />
      </div>
    </main>
  )
}
