import type { PeerComparison, PeerPriceKind, PeerPriceUnit, PeerSample, ProductSummary } from '@hermes/shared'
import { useEffect, useMemo, useState } from 'react'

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
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

import type { StoreBrainM0Client } from './client'

interface PeerFormState {
  city: string
  distanceMeters: string
  priceKind: PeerPriceKind
  priceMaxYuan: string
  priceMinYuan: string
  priceUnit: PeerPriceUnit
  priceYuan: string
  sourceLabel: string
  sourcePublishedDate: string
  sourceUrl: string
  storeName: string
  summary: string
  tags: string
  title: string
}

const EMPTY_FORM: PeerFormState = {
  city: '',
  distanceMeters: '',
  priceKind: 'unknown',
  priceMaxYuan: '',
  priceMinYuan: '',
  priceUnit: 'unknown',
  priceYuan: '',
  sourceLabel: '公开商品页',
  sourcePublishedDate: '',
  sourceUrl: '',
  storeName: '',
  summary: '',
  tags: '',
  title: ''
}

function formatFen(value: null | number): string {
  if (value === null) {
    return '价格未提供'
  }

  return new Intl.NumberFormat('zh-CN', { currency: 'CNY', style: 'currency' }).format(value / 100)
}

function formatPeerPrice(sample: PeerSample): string {
  const unit =
    sample.priceUnit === 'per_person'
      ? '/人'
      : sample.priceUnit === 'per_hour'
        ? '/小时'
        : sample.priceUnit === 'unknown'
          ? '（单位未说明）'
          : ''

  if (sample.priceKind === 'exact') {
    return `${formatFen(sample.priceFen)}${unit}`
  }

  if (sample.priceKind === 'starting_from') {
    return sample.priceMinFen === null ? '起售价未提供' : `${formatFen(sample.priceMinFen)}起${unit}`
  }

  if (sample.priceKind === 'range') {
    return sample.priceMinFen === null || sample.priceMaxFen === null
      ? '价格区间未提供'
      : `${formatFen(sample.priceMinFen)}—${formatFen(sample.priceMaxFen)}${unit}`
  }

  return '价格未提供'
}

function yuanToFen(value: string): number {
  return Math.round(Number(value) * 100)
}

export function PeerBenchmarkTab({
  client,
  initialProductId,
  onDiscover,
  products
}: {
  client: StoreBrainM0Client
  initialProductId?: string
  onDiscover?: (product: ProductSummary) => Promise<void>
  products: ProductSummary[]
}) {
  const [busy, setBusy] = useState(false)
  const [comparison, setComparison] = useState<null | PeerComparison>(null)
  const [error, setError] = useState<null | string>(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formOpen, setFormOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [city, setCity] = useState('')
  const [maxDistanceMeters, setMaxDistanceMeters] = useState('')
  const [maxPriceYuan, setMaxPriceYuan] = useState('')
  const [minPriceYuan, setMinPriceYuan] = useState('')
  const [samples, setSamples] = useState<PeerSample[]>([])
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [discoveryStarted, setDiscoveryStarted] = useState(false)
  const [selectedProductId, setSelectedProductId] = useState(initialProductId ?? products[0]?.id ?? '')
  const selectedProduct = products.find(product => product.id === selectedProductId) ?? products[0]

  const filteredSamples = useMemo(() => {
    const normalized = query.trim().toLowerCase()

    if (!normalized) {
      return samples
    }

    return samples.filter(sample =>
      `${sample.storeName} ${sample.title} ${sample.summary}`.toLowerCase().includes(normalized)
    )
  }, [query, samples])

  async function loadSamples(product: ProductSummary, applyFilters = false) {
    const page = await client.listPeerSamples({
      ...(applyFilters && city.trim() ? { city: city.trim() } : {}),
      ...(applyFilters && maxDistanceMeters ? { maxDistanceMeters: Math.round(Number(maxDistanceMeters)) } : {}),
      ...(applyFilters && maxPriceYuan ? { maxPriceFen: yuanToFen(maxPriceYuan) } : {}),
      ...(applyFilters && minPriceYuan ? { minPriceFen: yuanToFen(minPriceYuan) } : {}),
      ...(applyFilters && query.trim() ? { query: query.trim() } : {}),
      limit: 100,
      productId: product.id
    })

    setSamples(page.items)
  }

  useEffect(() => {
    if (!selectedProduct) {
      setSamples([])

      return
    }

    let cancelled = false
    setComparison(null)
    setSelectedIds([])
    void client
      .listPeerSamples({ limit: 100, productId: selectedProduct.id })
      .then(page => {
        if (!cancelled) {
          setSamples(page.items)
        }
      })
      .catch(error => {
        if (!cancelled) {
          setError(error instanceof Error ? error.message : '同行样本加载失败。')
        }
      })

    return () => {
      cancelled = true
    }
  }, [client, selectedProduct])

  async function refreshSamples(applyFilters: boolean) {
    if (!selectedProduct || busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      await loadSamples(selectedProduct, applyFilters)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '同行样本刷新失败。')
    } finally {
      setBusy(false)
    }
  }

  async function discoverPeers() {
    if (!selectedProduct || !onDiscover || busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      await onDiscover(selectedProduct)
      setDiscoveryStarted(true)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '同行发现 Agent 未能启动。')
    } finally {
      setBusy(false)
    }
  }

  function toggleSample(sampleId: string) {
    setSelectedIds(current =>
      current.includes(sampleId) ? current.filter(id => id !== sampleId) : [...current, sampleId].slice(-5)
    )
  }

  async function addSample() {
    if (!selectedProduct || busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      const price =
        form.priceKind === 'exact'
          ? { priceFen: yuanToFen(form.priceYuan), priceKind: form.priceKind }
          : form.priceKind === 'starting_from'
            ? { priceKind: form.priceKind, priceMinFen: yuanToFen(form.priceMinYuan) }
            : form.priceKind === 'range'
              ? {
                  priceKind: form.priceKind,
                  priceMaxFen: yuanToFen(form.priceMaxYuan),
                  priceMinFen: yuanToFen(form.priceMinYuan)
                }
              : { priceKind: form.priceKind }

      const sample = await client.createPeerSample({
        capturedAt: new Date().toISOString(),
        ...(form.city.trim() ? { city: form.city.trim() } : {}),
        ...(form.distanceMeters ? { distanceMeters: Math.round(Number(form.distanceMeters)) } : {}),
        ...price,
        priceUnit: form.priceUnit,
        productId: selectedProduct.id,
        sourceLabel: form.sourceLabel.trim(),
        ...(form.sourcePublishedDate
          ? { sourcePublishedAt: new Date(`${form.sourcePublishedDate}T00:00:00+08:00`).toISOString() }
          : {}),
        sourceUrl: form.sourceUrl.trim(),
        storeName: form.storeName.trim(),
        summary: form.summary.trim(),
        tags: form.tags
          .split(/[,，]/)
          .map(tag => tag.trim())
          .filter(Boolean)
          .slice(0, 20),
        title: form.title.trim()
      })

      setSamples(current => [sample, ...current.filter(item => item.id !== sample.id)])
      setForm(EMPTY_FORM)
      setFormOpen(false)
    } catch (error) {
      setError(error instanceof Error ? error.message : '同行样本保存失败。')
    } finally {
      setBusy(false)
    }
  }

  async function generateComparison() {
    if (!selectedProduct || selectedIds.length < 2 || selectedIds.length > 5 || busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      const group = await client.savePeerGroup({
        name: `${selectedProduct.content.title} · 同行样本组`,
        productId: selectedProduct.id,
        sampleIds: selectedIds
      })

      setComparison(await client.generatePeerComparison(group.id))
    } catch (error) {
      setError(error instanceof Error ? error.message : '同行对标生成失败。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-4" data-testid="peer-benchmark-tab">
      <Alert>
        <Codicon name="law" />
        <AlertTitle>只比较公开结构，不复制同行内容</AlertTitle>
        <AlertDescription>
          样本必须来自公开 HTTPS 页面。AI 店脑只比较价格带、标题结构和标签共识，不保存同行原图或大段原文。
        </AlertDescription>
      </Alert>

      <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-background p-3">
        <label className="text-xs text-(--ui-text-tertiary)" htmlFor="peer-product-select">
          对标商品
        </label>
        <select
          className="h-8 min-w-56 rounded border bg-background px-2 text-sm"
          id="peer-product-select"
          onChange={event => setSelectedProductId(event.target.value)}
          value={selectedProduct?.id ?? ''}
        >
          {products.map(product => (
            <option key={product.id} value={product.id}>
              {product.content.title}
            </option>
          ))}
        </select>
        <Input
          aria-label="筛选同行样本"
          className="min-w-48 flex-1"
          onChange={event => setQuery(event.target.value)}
          placeholder="筛选门店、标题或摘要"
          value={query}
        />
        <Input
          aria-label="同行城市"
          className="w-28"
          onChange={event => setCity(event.target.value)}
          placeholder="城市"
          value={city}
        />
        <Input
          aria-label="最大距离（米）"
          className="w-32"
          inputMode="numeric"
          min="0"
          onChange={event => setMaxDistanceMeters(event.target.value)}
          placeholder="距离上限/米"
          type="number"
          value={maxDistanceMeters}
        />
        <Input
          aria-label="最低价格（元）"
          className="w-28"
          inputMode="decimal"
          min="0"
          onChange={event => setMinPriceYuan(event.target.value)}
          placeholder="最低价"
          type="number"
          value={minPriceYuan}
        />
        <Input
          aria-label="最高价格（元）"
          className="w-28"
          inputMode="decimal"
          min="0"
          onChange={event => setMaxPriceYuan(event.target.value)}
          placeholder="最高价"
          type="number"
          value={maxPriceYuan}
        />
        <Button onClick={() => setFormOpen(true)} size="sm" type="button" variant="outline">
          <Codicon name="add" />
          添加公开样本
        </Button>
        <Button
          disabled={!onDiscover || busy}
          onClick={() => void discoverPeers()}
          size="sm"
          type="button"
          variant="outline"
        >
          <Codicon name="sparkle" />
          AI 搜索公开同行
        </Button>
        <Button disabled={busy} onClick={() => void refreshSamples(false)} size="sm" type="button" variant="outline">
          <Codicon name="refresh" />
          刷新样本
        </Button>
        <Button disabled={busy} onClick={() => void refreshSamples(true)} size="sm" type="button" variant="outline">
          <Codicon name="filter" />
          应用筛选
        </Button>
        <Button
          disabled={selectedIds.length < 2 || busy}
          onClick={() => void generateComparison()}
          size="sm"
          type="button"
        >
          <Codicon name={busy ? 'loading' : 'compare-changes'} spinning={busy} />
          一键对标（已选 {selectedIds.length}/5）
        </Button>
      </div>

      {error && <p className="rounded-lg border border-destructive/40 p-3 text-sm text-destructive">{error}</p>}
      {discoveryStarted && (
        <p className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 text-sm text-emerald-700 dark:text-emerald-300">
          AI 店脑 Agent 已开始查找 2—5 个公开 HTTPS
          同行样本。完成后点击“刷新样本”；不会抓取商家后台、同行原图或绕过登录。
        </p>
      )}

      <div className="grid gap-3 lg:grid-cols-2 xl:grid-cols-3">
        {filteredSamples.map(sample => {
          const selected = selectedIds.includes(sample.id)

          return (
            <button
              aria-pressed={selected}
              className={cn(
                'grid gap-3 rounded-xl border bg-background p-4 text-left transition-colors hover:bg-muted/30',
                selected && 'border-primary ring-2 ring-primary/15'
              )}
              key={sample.id}
              onClick={() => toggleSample(sample.id)}
              type="button"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{sample.storeName}</p>
                  <p className="mt-1 truncate text-xs text-(--ui-text-tertiary)">{sample.title}</p>
                </div>
                <Badge variant={sample.qualityScore >= 80 ? 'default' : 'outline'}>质量 {sample.qualityScore}</Badge>
              </div>
              <p className="line-clamp-3 text-xs leading-5 text-(--ui-text-secondary)">{sample.summary}</p>
              <div className="flex flex-wrap gap-1">
                {sample.tags.map(tag => (
                  <Badge key={tag} variant="outline">
                    {tag}
                  </Badge>
                ))}
              </div>
              <p className="text-xs text-(--ui-text-tertiary)">
                {formatPeerPrice(sample)} · {sample.city ?? '城市未提供'} · {sample.sourceLabel}
              </p>
              <p className="text-xs text-(--ui-text-tertiary)">
                来源日期：
                {sample.sourcePublishedAt
                  ? new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium' }).format(new Date(sample.sourcePublishedAt))
                  : '未提供'}
              </p>
            </button>
          )
        })}
      </div>

      {samples.length === 0 && (
        <div className="grid min-h-48 place-items-center rounded-xl border border-dashed p-6 text-center">
          <div>
            <Codicon className="text-2xl text-(--ui-text-tertiary)" name="search" />
            <p className="mt-3 text-sm font-medium">还没有可比同行样本</p>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">添加至少 2 个公开样本后即可一键生成结构化对标。</p>
          </div>
        </div>
      )}

      {comparison && (
        <section className="rounded-xl border bg-background p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">对标结论</h2>
            <Badge>{comparison.sampleCount} 个样本</Badge>
          </div>
          <p className="mt-3 text-sm text-(--ui-text-secondary)">
            同行价格中位数：{formatFen(comparison.medianPeerPriceFen)}
          </p>
          <ol className="mt-4 grid gap-2">
            {comparison.gapSummary.map((summary, index) => (
              <li className="rounded-lg bg-muted/40 px-3 py-2 text-sm leading-6" key={summary}>
                {index + 1}. {summary}
              </li>
            ))}
          </ol>
        </section>
      )}

      <Dialog onOpenChange={setFormOpen} open={formOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>添加公开同行样本</DialogTitle>
            <DialogDescription>只填写公开页面中可验证的信息，不粘贴大段原文，不上传同行图片。</DialogDescription>
          </DialogHeader>
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              aria-label="同行门店名称"
              onChange={event => setForm(current => ({ ...current, storeName: event.target.value }))}
              placeholder="门店名称"
              value={form.storeName}
            />
            <Input
              aria-label="同行商品标题"
              onChange={event => setForm(current => ({ ...current, title: event.target.value }))}
              placeholder="商品标题"
              value={form.title}
            />
            <Input
              aria-label="公开来源地址"
              className="sm:col-span-2"
              onChange={event => setForm(current => ({ ...current, sourceUrl: event.target.value }))}
              placeholder="https://公开来源地址"
              value={form.sourceUrl}
            />
            <label className="grid gap-1 text-xs text-(--ui-text-tertiary)">
              价格口径
              <select
                aria-label="同行价格口径"
                className="h-9 rounded border bg-background px-2 text-sm text-foreground"
                onChange={event =>
                  setForm(current => ({
                    ...current,
                    priceKind: event.target.value as PeerPriceKind,
                    priceMaxYuan: '',
                    priceMinYuan: '',
                    priceUnit: event.target.value === 'exact' ? 'package' : 'unknown',
                    priceYuan: ''
                  }))
                }
                value={form.priceKind}
              >
                <option value="unknown">页面未给出价格</option>
                <option value="exact">精确套餐价</option>
                <option value="starting_from">起售价</option>
                <option value="range">价格区间</option>
              </select>
            </label>
            {form.priceKind === 'exact' && (
              <Input
                aria-label="同行精确价格"
                inputMode="decimal"
                onChange={event => setForm(current => ({ ...current, priceYuan: event.target.value }))}
                placeholder="精确价格（元）"
                value={form.priceYuan}
              />
            )}
            {form.priceKind === 'starting_from' && (
              <Input
                aria-label="同行起售价"
                inputMode="decimal"
                onChange={event => setForm(current => ({ ...current, priceMinYuan: event.target.value }))}
                placeholder="起售价（元）"
                value={form.priceMinYuan}
              />
            )}
            {form.priceKind === 'range' && (
              <>
                <Input
                  aria-label="同行最低价格"
                  inputMode="decimal"
                  onChange={event => setForm(current => ({ ...current, priceMinYuan: event.target.value }))}
                  placeholder="最低价（元）"
                  value={form.priceMinYuan}
                />
                <Input
                  aria-label="同行最高价格"
                  inputMode="decimal"
                  onChange={event => setForm(current => ({ ...current, priceMaxYuan: event.target.value }))}
                  placeholder="最高价（元）"
                  value={form.priceMaxYuan}
                />
              </>
            )}
            {form.priceKind !== 'unknown' && (
              <label className="grid gap-1 text-xs text-(--ui-text-tertiary)">
                计价单位
                <select
                  aria-label="同行计价单位"
                  className="h-9 rounded border bg-background px-2 text-sm text-foreground"
                  onChange={event =>
                    setForm(current => ({ ...current, priceUnit: event.target.value as PeerPriceUnit }))
                  }
                  value={form.priceUnit}
                >
                  <option value="package">整套</option>
                  <option value="per_person">每人</option>
                  <option value="per_hour">每小时</option>
                  <option value="unknown">页面未说明</option>
                </select>
              </label>
            )}
            <Input
              aria-label="同行城市"
              onChange={event => setForm(current => ({ ...current, city: event.target.value }))}
              placeholder="城市"
              value={form.city}
            />
            <Input
              aria-label="同行距离"
              inputMode="numeric"
              onChange={event => setForm(current => ({ ...current, distanceMeters: event.target.value }))}
              placeholder="距离（米，可选）"
              value={form.distanceMeters}
            />
            <Input
              aria-label="同行标签"
              onChange={event => setForm(current => ({ ...current, tags: event.target.value }))}
              placeholder="标签，用逗号分隔"
              value={form.tags}
            />
            <Input
              aria-label="同行来源发布日期"
              onChange={event => setForm(current => ({ ...current, sourcePublishedDate: event.target.value }))}
              type="date"
              value={form.sourcePublishedDate}
            />
            <Textarea
              aria-label="同行结构摘要"
              className="sm:col-span-2"
              maxLength={500}
              onChange={event => setForm(current => ({ ...current, summary: event.target.value }))}
              placeholder="只写结构化摘要，不复制大段原文"
              value={form.summary}
            />
          </div>
          <DialogFooter>
            <Button onClick={() => setFormOpen(false)} type="button" variant="outline">
              取消
            </Button>
            <Button
              disabled={
                !form.storeName.trim() ||
                !form.title.trim() ||
                !form.sourceUrl.trim() ||
                !form.summary.trim() ||
                (form.priceKind === 'exact' && !form.priceYuan) ||
                (form.priceKind === 'starting_from' && !form.priceMinYuan) ||
                (form.priceKind === 'range' &&
                  (!form.priceMinYuan ||
                    !form.priceMaxYuan ||
                    Number(form.priceMinYuan) > Number(form.priceMaxYuan))) ||
                busy
              }
              onClick={() => void addSample()}
              type="button"
            >
              保存公开样本
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
