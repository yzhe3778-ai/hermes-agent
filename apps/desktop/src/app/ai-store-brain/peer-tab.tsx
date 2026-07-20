import type { PeerComparison, PeerSample, ProductSummary } from '@hermes/shared'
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

const EMPTY_FORM = {
  city: '',
  distanceMeters: '',
  priceYuan: '',
  sourceLabel: '公开商品页',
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

export function PeerBenchmarkTab({
  client,
  onDiscover,
  products
}: {
  client: StoreBrainM0Client
  onDiscover?: (product: ProductSummary) => Promise<void>
  products: ProductSummary[]
}) {
  const [busy, setBusy] = useState(false)
  const [comparison, setComparison] = useState<null | PeerComparison>(null)
  const [error, setError] = useState<null | string>(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [formOpen, setFormOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [samples, setSamples] = useState<PeerSample[]>([])
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [discoveryStarted, setDiscoveryStarted] = useState(false)
  const [selectedProductId, setSelectedProductId] = useState(products[0]?.id ?? '')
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

  async function loadSamples(product: ProductSummary) {
    const page = await client.listPeerSamples({ limit: 100, productId: product.id })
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

  async function refreshSamples() {
    if (!selectedProduct || busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      await loadSamples(selectedProduct)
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
      const sample = await client.createPeerSample({
        capturedAt: new Date().toISOString(),
        ...(form.city.trim() ? { city: form.city.trim() } : {}),
        ...(form.distanceMeters ? { distanceMeters: Math.round(Number(form.distanceMeters)) } : {}),
        ...(form.priceYuan ? { priceFen: Math.round(Number(form.priceYuan) * 100) } : {}),
        productId: selectedProduct.id,
        sourceLabel: form.sourceLabel.trim(),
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
        <Button disabled={busy} onClick={() => void refreshSamples()} size="sm" type="button" variant="outline">
          <Codicon name="refresh" />
          刷新样本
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
                {formatFen(sample.priceFen)} · {sample.city ?? '城市未提供'} · {sample.sourceLabel}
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
            <Input
              aria-label="同行价格"
              inputMode="decimal"
              onChange={event => setForm(current => ({ ...current, priceYuan: event.target.value }))}
              placeholder="价格（元）"
              value={form.priceYuan}
            />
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
                !form.storeName.trim() || !form.title.trim() || !form.sourceUrl.trim() || !form.summary.trim() || busy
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
