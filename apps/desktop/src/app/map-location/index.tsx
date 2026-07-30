import type {
  CreateMapLocationScanInput,
  MapLocationBusinessType,
  MapLocationScan
} from '@hermes/shared'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'

import { SETTINGS_ROUTE } from '../routes'

import { mapLocationClient } from './client'

interface LaunchMapLocationAgentRequest {
  cwd: string
  presentation?: 'current' | 'window'
  profileId: string
  prompt: string
}

interface MapLocationViewProps {
  cwd?: string
  onLaunchAgent?: (request: LaunchMapLocationAgentRequest) => Promise<boolean>
}

interface FormState {
  address: string
  businessType: MapLocationBusinessType
  city: string
  equipmentCost: string
  fitOutCost: string
  grossMarginRate: string
  monthlyOtherFixedCost: string
  monthlyRent: string
  monthlyStaffCost: string
  openingMarketingCost: string
  unitPrice: string
  workingCapital: string
}

const INITIAL_FORM: FormState = {
  address: '',
  businessType: 'tea_drink',
  city: '',
  equipmentCost: '',
  fitOutCost: '',
  grossMarginRate: '65',
  monthlyOtherFixedCost: '',
  monthlyRent: '',
  monthlyStaffCost: '',
  openingMarketingCost: '',
  unitPrice: '',
  workingCapital: ''
}

const MONEY_FIELDS: ReadonlyArray<{ id: keyof FormState; label: string; placeholder: string }> = [
  { id: 'monthlyRent', label: '月租金（元）', placeholder: '例如 12000' },
  { id: 'fitOutCost', label: '装修投入（元）', placeholder: '例如 120000' },
  { id: 'equipmentCost', label: '设备投入（元）', placeholder: '例如 80000' },
  { id: 'monthlyStaffCost', label: '每月人工（元）', placeholder: '例如 25000' },
  { id: 'monthlyOtherFixedCost', label: '其他月固定成本', placeholder: '例如 8000' },
  { id: 'openingMarketingCost', label: '开业营销（元）', placeholder: '例如 15000' },
  { id: 'workingCapital', label: '流动资金（元）', placeholder: '建议覆盖至少 3 个月' },
  { id: 'unitPrice', label: '预计客单价（元）', placeholder: '例如 22' }
]

const DECISION_LABELS = {
  conditional: '有条件推进',
  needs_evidence: '需补充证据',
  recommend: '建议优先考察'
} as const

function numberOrUndefined(value: string): number | undefined {
  if (!value.trim()) {
    return undefined
  }

  const parsed = Number(value)

  return Number.isFinite(parsed) ? parsed : undefined
}

function currency(value: number): string {
  return new Intl.NumberFormat('zh-CN', {
    currency: 'CNY',
    maximumFractionDigits: 0,
    style: 'currency'
  }).format(value)
}

function NumericField({
  field,
  form,
  setForm
}: {
  field: (typeof MONEY_FIELDS)[number]
  form: FormState
  setForm: React.Dispatch<React.SetStateAction<FormState>>
}) {
  return (
    <label className="grid gap-1.5 text-xs font-medium text-(--ui-text-secondary)" htmlFor={`map-${field.id}`}>
      {field.label}
      <Input
        id={`map-${field.id}`}
        inputMode="decimal"
        min="0"
        onChange={event => setForm(current => ({ ...current, [field.id]: event.target.value }))}
        placeholder={field.placeholder}
        type="number"
        value={form[field.id]}
      />
    </label>
  )
}

export function MapLocationView({ cwd = '', onLaunchAgent }: MapLocationViewProps) {
  const navigate = useNavigate()
  const [configured, setConfigured] = useState<boolean | null>(null)
  const [form, setForm] = useState<FormState>(INITIAL_FORM)
  const [scan, setScan] = useState<MapLocationScan | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<'agent' | 'scan' | null>(null)

  useEffect(() => {
    let cancelled = false

    void mapLocationClient
      .getHealth()
      .then(health => {
        if (!cancelled) {
          setConfigured(health.configured)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setConfigured(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [])

  const availableCategoryCount = useMemo(
    () => scan?.categories.filter(category => category.status === 'available').length ?? 0,
    [scan]
  )

  async function runScan() {
    if (!form.city.trim() || !form.address.trim()) {
      setError('请填写城市和完整候选地址。')

      return
    }

    const marginPercent = numberOrUndefined(form.grossMarginRate)
    const budgetValues = MONEY_FIELDS.map(field => numberOrUndefined(form[field.id]))
    const hasBudget = budgetValues.some(value => value !== undefined)

    const input: CreateMapLocationScanInput = {
      address: form.address.trim(),
      businessType: form.businessType,
      city: form.city.trim(),
      ...(hasBudget
        ? {
            budget: {
              depositMonths: 2,
              equipmentCost: numberOrUndefined(form.equipmentCost),
              fitOutCost: numberOrUndefined(form.fitOutCost),
              grossMarginRate: marginPercent === undefined ? undefined : marginPercent / 100,
              monthlyOtherFixedCost: numberOrUndefined(form.monthlyOtherFixedCost),
              monthlyRent: numberOrUndefined(form.monthlyRent),
              monthlyStaffCost: numberOrUndefined(form.monthlyStaffCost),
              openingMarketingCost: numberOrUndefined(form.openingMarketingCost),
              operatingDaysPerMonth: 30,
              prepaidRentMonths: 1,
              unitPrice: numberOrUndefined(form.unitPrice),
              workingCapital: numberOrUndefined(form.workingCapital)
            }
          }
        : {})
    }

    setBusy('scan')
    setError(null)

    try {
      setScan(await mapLocationClient.createScan(input))
    } catch (nextError) {
      setScan(null)
      setError(nextError instanceof Error ? nextError.message : '选址扫描失败。')
    } finally {
      setBusy(null)
    }
  }

  async function launchAgent() {
    if (!scan || !onLaunchAgent) {
      return
    }

    setBusy('agent')
    setError(null)

    try {
      const launched = await onLaunchAgent({
        cwd,
        presentation: 'window',
        profileId: 'default',
        prompt: scan.aiPrompt
      })

      if (!launched) {
        throw new Error('Hermes 未能打开选址分析会话。')
      }
    } catch (nextError) {
      setError(nextError instanceof Error ? nextError.message : '无法启动 AI 选址分析。')
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="min-h-0 overflow-y-auto bg-background px-4 py-5 sm:px-6 lg:px-8">
      <div className="mx-auto w-full max-w-[1500px] space-y-5 pb-8">
        <header className="flex flex-col gap-4 border-b border-border/70 pb-5 lg:flex-row lg:items-end lg:justify-between">
          <div className="max-w-3xl">
            <div className="flex items-center gap-2 text-xs font-medium text-primary">
              <Codicon name="location" />
              地图选址决策台
            </div>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-foreground">
              用真实周边证据筛选茶饮与轻餐点位
            </h1>
            <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">
              百度地图负责定位和周边商户取证，确定性规则负责资金与硬闸门，Hermes Agent 负责解释优势、反证和现场核验重点。
            </p>
          </div>
          <Badge className="self-start lg:self-auto" variant={configured ? 'default' : 'warn'}>
            <Codicon name={configured ? 'check' : 'warning'} />
            {configured === null ? '正在检查数据源' : configured ? '百度地图已连接' : '地图数据源未配置'}
          </Badge>
        </header>

        {error && (
          <Alert variant="destructive">
            <AlertTitle>无法完成本次操作</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {!configured && configured !== null && (
          <Alert>
            <AlertTitle>需要百度地图服务端 AK</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
              <span>密钥只由 Hermes 后端读取，不会发送到 Desktop 页面。</span>
              <Button onClick={() => navigate(`${SETTINGS_ROUTE}?tab=mcp`)} size="sm" type="button" variant="outline">
                查看 MCP 设置
              </Button>
            </AlertDescription>
          </Alert>
        )}

        <div className="grid gap-5 xl:grid-cols-[minmax(0,0.9fr)_minmax(32rem,1.1fr)]">
          <div className="space-y-4">
            <section className="rounded-lg border border-border/80 bg-card p-4 shadow-sm sm:p-5">
              <h2 className="text-sm font-semibold text-foreground">1. 候选点与店型</h2>
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <label className="grid gap-1.5 text-xs font-medium text-(--ui-text-secondary)" htmlFor="map-city">
                  城市
                  <Input
                    id="map-city"
                    onChange={event => setForm(current => ({ ...current, city: event.target.value }))}
                    placeholder="例如：成都"
                    value={form.city}
                  />
                </label>
                <label className="grid gap-1.5 text-xs font-medium text-(--ui-text-secondary)" htmlFor="map-business">
                  开店类型
                  <Select
                    onValueChange={value =>
                      setForm(current => ({ ...current, businessType: value as MapLocationBusinessType }))
                    }
                    value={form.businessType}
                  >
                    <SelectTrigger id="map-business">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="tea_drink">茶饮店</SelectItem>
                      <SelectItem value="light_meal">轻餐店</SelectItem>
                    </SelectContent>
                  </Select>
                </label>
                <label
                  className="grid gap-1.5 text-xs font-medium text-(--ui-text-secondary) sm:col-span-2"
                  htmlFor="map-address"
                >
                  完整候选地址
                  <Input
                    id="map-address"
                    onChange={event => setForm(current => ({ ...current, address: event.target.value }))}
                    placeholder="建议包含省、市、区、街道和门牌号"
                    value={form.address}
                  />
                </label>
              </div>
            </section>

            <section className="rounded-lg border border-border/80 bg-card p-4 shadow-sm sm:p-5">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-foreground">2. 资金与经营假设</h2>
                  <p className="mt-1 text-xs text-(--ui-text-tertiary)">可先留空做地图预筛；填写后才能通过资金硬闸门。</p>
                </div>
                <label className="grid gap-1 text-xs font-medium text-(--ui-text-secondary)" htmlFor="map-margin">
                  目标毛利率（%）
                  <Input
                    className="w-28"
                    id="map-margin"
                    max="100"
                    min="1"
                    onChange={event => setForm(current => ({ ...current, grossMarginRate: event.target.value }))}
                    type="number"
                    value={form.grossMarginRate}
                  />
                </label>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {MONEY_FIELDS.map(field => (
                  <NumericField field={field} form={form} key={field.id} setForm={setForm} />
                ))}
              </div>
              <Button
                className="mt-5 w-full"
                disabled={!configured || busy !== null}
                onClick={() => void runScan()}
                type="button"
              >
                <Codicon className={cn(busy === 'scan' && 'animate-spin')} name={busy === 'scan' ? 'loading' : 'search'} />
                {busy === 'scan' ? '正在扫描周边证据' : '开始真实点位扫描'}
              </Button>
            </section>
          </div>

          <div className="space-y-4">
            {!scan ? (
              <section className="flex min-h-[38rem] items-center justify-center rounded-lg border border-dashed border-border/80 bg-muted/15 p-8 text-center">
                <div className="max-w-md">
                  <span className="mx-auto flex size-12 items-center justify-center rounded-xl border bg-background text-primary shadow-sm">
                    <Codicon className="text-xl" name="map" />
                  </span>
                  <h2 className="mt-4 text-base font-semibold text-foreground">等待第一个候选点</h2>
                  <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">
                    扫描会读取真实地址和 1 公里周边 POI。结果会明确区分地图观察、计算结果、代理信号和待现场验证项。
                  </p>
                </div>
              </section>
            ) : (
              <>
                <section className="rounded-lg border border-border/80 bg-card p-4 shadow-sm sm:p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-xs text-(--ui-text-tertiary)">候选地址</p>
                      <h2 className="mt-1 text-base font-semibold text-foreground">
                        {scan.location.city}
                        {scan.location.address}
                      </h2>
                      <p className="mt-1 text-xs text-(--ui-text-secondary)">
                        坐标 {scan.location.latitude.toFixed(6)}, {scan.location.longitude.toFixed(6)} ·
                        地址置信度 {scan.location.confidence} · 理解度 {scan.location.comprehension}
                      </p>
                    </div>
                    <div className="text-right">
                      <div className="text-3xl font-semibold tabular-nums text-foreground">
                        {scan.scorecard.overallScore}
                        <span className="ml-1 text-sm font-normal text-(--ui-text-tertiary)">/100</span>
                      </div>
                      <Badge variant={scan.scorecard.allHardGatesPassed ? 'default' : 'warn'}>
                        {DECISION_LABELS[scan.scorecard.decision]}
                      </Badge>
                    </div>
                  </div>
                  <div className="mt-4 grid gap-2 sm:grid-cols-3">
                    <div className="rounded-md bg-muted/40 p-3">
                      <p className="text-xs text-(--ui-text-tertiary)">证据置信度</p>
                      <p className="mt-1 text-lg font-semibold">{scan.scorecard.confidence}%</p>
                    </div>
                    <div className="rounded-md bg-muted/40 p-3">
                      <p className="text-xs text-(--ui-text-tertiary)">可用周边分类</p>
                      <p className="mt-1 text-lg font-semibold">
                        {availableCategoryCount}/{scan.categories.length}
                      </p>
                    </div>
                    <div className="rounded-md bg-muted/40 p-3">
                      <p className="text-xs text-(--ui-text-tertiary)">地图业态画像</p>
                      <p className="mt-1 text-sm font-semibold">{scan.locationProfile.label}</p>
                    </div>
                  </div>
                  <p className="mt-3 text-xs leading-5 text-(--ui-text-secondary)">
                    {scan.locationProfile.basis} · 数据时间 {new Date(scan.generatedAt).toLocaleString('zh-CN')}
                  </p>
                </section>

                <section className="rounded-lg border border-border/80 bg-card p-4 shadow-sm">
                  <h2 className="text-sm font-semibold text-foreground">周边业态与客流代理信号</h2>
                  <p className="mt-1 text-xs text-(--ui-text-tertiary)">POI 数量用于比较潜力，不代表真实经过人数或实际营业状态。</p>
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    {scan.categories.map(category => (
                      <div className="rounded-md border border-border/70 p-3" key={category.id}>
                        <div className="flex items-center justify-between gap-3">
                          <span className="text-xs font-medium text-foreground">{category.label}</span>
                          <Badge variant={category.status === 'available' ? 'outline' : 'warn'}>
                            {category.count ?? '不可用'}
                          </Badge>
                        </div>
                        <ul className="mt-2 space-y-1 text-xs text-(--ui-text-secondary)">
                          {category.pois.slice(0, 3).map(poi => (
                            <li className="truncate" key={`${category.id}-${poi.uid || poi.name}`}>
                              {poi.name}
                              {poi.address ? ` · ${poi.address}` : ''}
                            </li>
                          ))}
                          {!category.pois.length && <li>本次没有可展示的地点，需现场或其他数据源补证。</li>}
                        </ul>
                      </div>
                    ))}
                  </div>
                </section>

                <section className="rounded-lg border border-border/80 bg-card p-4 shadow-sm">
                  <h2 className="text-sm font-semibold text-foreground">综合评估分项</h2>
                  <div className="mt-3 grid gap-2 sm:grid-cols-2">
                    {scan.scorecard.dimensions.map(dimension => (
                      <div className="flex items-center justify-between rounded-md bg-muted/30 p-3" key={dimension.id}>
                        <div>
                          <p className="text-xs font-medium text-foreground">{dimension.label}</p>
                          <p className="mt-0.5 text-[11px] text-(--ui-text-tertiary)">权重 {dimension.weight}%</p>
                        </div>
                        <span className="text-base font-semibold tabular-nums">
                          {dimension.score === null ? '待补证' : dimension.score}
                        </span>
                      </div>
                    ))}
                  </div>
                </section>

                <section className="rounded-lg border border-border/80 bg-card p-4 shadow-sm">
                  <h2 className="text-sm font-semibold text-foreground">硬闸门与资金压力</h2>
                  <div className="mt-3 space-y-2">
                    {scan.scorecard.hardGates.map(gate => (
                      <div className="flex items-start gap-2 rounded-md bg-muted/30 p-3" key={gate.id}>
                        <Codicon className={gate.passed ? 'text-emerald-500' : 'text-amber-500'} name={gate.passed ? 'pass' : 'warning'} />
                        <div>
                          <p className="text-xs font-medium text-foreground">{gate.label}</p>
                          <p className="mt-0.5 text-xs leading-5 text-(--ui-text-secondary)">{gate.detail}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                  {scan.scorecard.capital && (
                    <>
                      <div className="mt-4 grid gap-2 sm:grid-cols-2">
                        <div className="rounded-md border border-border/70 p-3">
                          <p className="text-xs text-(--ui-text-tertiary)">开店资金估算</p>
                          <p className="mt-1 text-lg font-semibold">
                            {currency(scan.scorecard.capital.openingCapital)}
                          </p>
                        </div>
                        <div className="rounded-md border border-border/70 p-3">
                          <p className="text-xs text-(--ui-text-tertiary)">月保本营收</p>
                          <p className="mt-1 text-lg font-semibold">
                            {currency(scan.scorecard.capital.monthlyBreakEvenRevenue)}
                          </p>
                        </div>
                        <div className="rounded-md border border-border/70 p-3">
                          <p className="text-xs text-(--ui-text-tertiary)">日保本营收 / 订单</p>
                          <p className="mt-1 text-lg font-semibold">
                            {currency(scan.scorecard.capital.dailyBreakEvenRevenue)}
                            {scan.scorecard.capital.dailyBreakEvenOrders !== null
                              ? ` · ${scan.scorecard.capital.dailyBreakEvenOrders} 单`
                              : ''}
                          </p>
                        </div>
                        <div className="rounded-md border border-border/70 p-3">
                          <p className="text-xs text-(--ui-text-tertiary)">现金缓冲</p>
                          <p className="mt-1 text-lg font-semibold">
                            {scan.scorecard.capital.cashBufferMonths} 个月
                          </p>
                        </div>
                      </div>
                      <div className="mt-4 rounded-md border border-border/70 p-3">
                        <p className="text-xs font-medium text-foreground">资金投入结构</p>
                        <div className="mt-3 space-y-2">
                          {scan.scorecard.capital.allocation.map(item => (
                            <div className="grid grid-cols-[5rem_1fr_auto] items-center gap-2 text-xs" key={item.id}>
                              <span className="truncate text-(--ui-text-secondary)">{item.label}</span>
                              <span className="h-1.5 overflow-hidden rounded-full bg-muted">
                                <span
                                  className="block h-full rounded-full bg-primary"
                                  style={{ width: `${Math.min(100, item.percentage)}%` }}
                                />
                              </span>
                              <span className="w-12 text-right font-medium tabular-nums">{item.percentage}%</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    </>
                  )}
                </section>

                <section className="rounded-lg border border-primary/30 bg-primary/5 p-4 shadow-sm">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <h2 className="text-sm font-semibold text-foreground">交给 Hermes AI 做完整选址分析</h2>
                      <p className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">
                        AI 会基于本次证据输出优势、劣势、资金压力和现场复核清单，并遵守“不编造真实人流”的边界。
                      </p>
                    </div>
                    <Button disabled={!onLaunchAgent || busy !== null} onClick={() => void launchAgent()} type="button">
                      <Codicon className={cn(busy === 'agent' && 'animate-spin')} name={busy === 'agent' ? 'loading' : 'sparkle'} />
                      生成 AI 分析
                    </Button>
                  </div>
                  <ol className="mt-4 grid gap-2 text-xs text-(--ui-text-secondary)">
                    {scan.onsiteChecklist.map((item, index) => (
                      <li className="grid grid-cols-[1.25rem_1fr] gap-2" key={item}>
                        <span className="font-semibold text-primary">{index + 1}</span>
                        {item}
                      </li>
                    ))}
                  </ol>
                </section>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
