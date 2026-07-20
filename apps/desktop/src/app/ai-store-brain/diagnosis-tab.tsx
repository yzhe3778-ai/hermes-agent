import type { EvidenceRef, ProductDiagnosis, ProductSummary, ProductVersion } from '@hermes/shared'
import { useEffect, useMemo, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

import type { StoreBrainM0Client } from './client'

function formatFen(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '金额暂不可用'
  }

  return new Intl.NumberFormat('zh-CN', { currency: 'CNY', style: 'currency' }).format(value / 100)
}

function severityLabel(value: ProductDiagnosis['severity']): string {
  return {
    critical: '必须处理',
    info: '信息',
    opportunity: '增长机会',
    warning: '需要关注'
  }[value]
}

export interface DiagnosisWorkflowRequest {
  diagnosisIds: string[]
  productId: string
  version?: ProductVersion
}

export function ProductDiagnosisTab({
  client,
  initialProductId,
  onOpenOptimizer,
  onOpenPeers,
  products
}: {
  client: StoreBrainM0Client
  initialProductId?: string
  onOpenOptimizer?: (request: DiagnosisWorkflowRequest) => void
  onOpenPeers?: (productId: string) => void
  products: ProductSummary[]
}) {
  const [busy, setBusy] = useState(false)
  const [diagnoses, setDiagnoses] = useState<ProductDiagnosis[]>([])
  const [evidence, setEvidence] = useState<EvidenceRef | null>(null)
  const [error, setError] = useState<null | string>(null)
  const [query, setQuery] = useState('')
  const [selectedProductId, setSelectedProductId] = useState(initialProductId ?? products[0]?.id ?? '')
  const [versions, setVersions] = useState<ProductVersion[]>([])

  const filteredProducts = useMemo(() => {
    const normalized = query.trim().toLowerCase()

    if (!normalized) {
      return products
    }

    return products.filter(product =>
      `${product.content.title} ${product.platformProductId}`.toLowerCase().includes(normalized)
    )
  }, [products, query])

  const selectedProduct = products.find(product => product.id === selectedProductId) ?? products[0]

  useEffect(() => {
    if (!selectedProduct) {
      setDiagnoses([])

      return
    }

    let cancelled = false
    setError(null)
    void Promise.all([
      client.listDiagnoses(selectedProduct.id, { limit: 100 }),
      client.listProductVersions?.(selectedProduct.id) ?? Promise.resolve([])
    ])
      .then(([page, nextVersions]) => {
        if (!cancelled) {
          setDiagnoses(page.items)
          setVersions(nextVersions)
        }
      })
      .catch(error => {
        if (!cancelled) {
          setError(error instanceof Error ? error.message : '诊断加载失败。')
        }
      })

    return () => {
      cancelled = true
    }
  }, [client, selectedProduct])

  async function regenerate() {
    if (!selectedProduct || busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      const page = await client.regenerateDiagnoses(selectedProduct.id)
      setDiagnoses(page.items)
    } catch (error) {
      setError(error instanceof Error ? error.message : '诊断生成失败。')
    } finally {
      setBusy(false)
    }
  }

  async function openEvidence(item: EvidenceRef) {
    if (busy) {
      return
    }

    setBusy(true)
    setError(null)

    try {
      setEvidence(await client.getEvidence(item.id))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '证据加载失败。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-[32rem] gap-4 lg:grid-cols-[19rem_minmax(0,1fr)]" data-testid="product-diagnosis-tab">
      <aside className="overflow-hidden rounded-xl border bg-background">
        <div className="border-b p-3">
          <Input
            aria-label="搜索商品"
            onChange={event => setQuery(event.target.value)}
            placeholder="搜索商品或 ID"
            value={query}
          />
        </div>
        <div className="max-h-[38rem] overflow-y-auto p-2">
          {filteredProducts.map(product => (
            <button
              className={cn(
                'mb-1 grid w-full gap-1 rounded-lg px-3 py-2.5 text-left hover:bg-muted/60',
                product.id === selectedProduct?.id && 'bg-muted'
              )}
              key={product.id}
              onClick={() => setSelectedProductId(product.id)}
              type="button"
            >
              <span className="truncate text-sm font-medium">{product.content.title}</span>
              <span className="truncate text-xs text-(--ui-text-tertiary)">
                {formatFen(product.content.priceFen)} · 已售 {product.platformDisplayedSales ?? '—'} · 订单{' '}
                {product.metrics.orders ?? '未授权'}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <section className="overflow-hidden rounded-xl border bg-background">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold">{selectedProduct?.content.title ?? '选择一个商品'}</h2>
            <p className="mt-0.5 text-xs text-(--ui-text-tertiary)">诊断只使用当前同步商品与已授权经营指标。</p>
          </div>
          <Button disabled={!selectedProduct || busy} onClick={() => void regenerate()} size="sm" type="button">
            <Codicon name={busy ? 'loading' : 'pulse'} spinning={busy} />
            {diagnoses.length > 0 ? '重新诊断' : '生成诊断'}
          </Button>
        </div>

        {error ? (
          <p className="p-5 text-sm text-destructive">{error}</p>
        ) : diagnoses.length === 0 ? (
          <div className="grid min-h-[24rem] place-items-center p-6 text-center">
            <div>
              <Codicon className="text-2xl text-(--ui-text-tertiary)" name="pulse" />
              <p className="mt-3 text-sm font-medium">尚未生成诊断</p>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">点击“生成诊断”后按证据和机会值排序。</p>
            </div>
          </div>
        ) : (
          <div className="grid gap-3 p-4">
            {diagnoses.map(diagnosis => (
              <article className="rounded-xl border p-4" key={diagnosis.id}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant={diagnosis.severity === 'critical' ? 'destructive' : 'outline'}>
                      {severityLabel(diagnosis.severity)}
                    </Badge>
                    <span className="text-xs text-(--ui-text-tertiary)">{diagnosis.dimension}</span>
                  </div>
                  <strong className="text-sm">机会值 {diagnosis.opportunityScore}</strong>
                </div>
                <p className="mt-3 text-sm leading-6">{diagnosis.rationale}</p>
                <p className="mt-2 text-sm leading-6 text-(--ui-text-secondary)">{diagnosis.recommendation}</p>
                <p className="mt-3 text-xs text-(--ui-text-tertiary)">
                  证据 {diagnosis.evidence.length} 项 · {new Date(diagnosis.createdAt).toLocaleString('zh-CN')}
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {diagnosis.evidence.map(item => (
                    <Button key={item.id} onClick={() => void openEvidence(item)} size="sm" variant="outline">
                      查看证据：{item.label}
                    </Button>
                  ))}
                  {selectedProduct && onOpenPeers && (
                    <Button onClick={() => onOpenPeers(selectedProduct.id)} size="sm" variant="outline">
                      查找可比同行
                    </Button>
                  )}
                  {selectedProduct && onOpenOptimizer && (
                    <Button
                      onClick={() => onOpenOptimizer({ diagnosisIds: [diagnosis.id], productId: selectedProduct.id })}
                      size="sm"
                    >
                      生成优化方案
                    </Button>
                  )}
                </div>
              </article>
            ))}
            {versions.length > 0 && (
              <section className="rounded-xl border border-dashed p-4">
                <h3 className="text-sm font-semibold">商品版本历史</h3>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                  历史版本只作为新草稿的参考值，不会直接覆盖线上商品。
                </p>
                <div className="mt-3 grid gap-2">
                  {versions.map(version => (
                    <div
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-muted/30 p-3"
                      key={version.id}
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{version.content.title}</p>
                        <p className="mt-0.5 text-xs text-(--ui-text-tertiary)">
                          {new Date(version.capturedAt).toLocaleString('zh-CN')} · {formatFen(version.content.priceFen)}
                        </p>
                      </div>
                      {selectedProduct && onOpenOptimizer && (
                        <Button
                          onClick={() => onOpenOptimizer({ diagnosisIds: [], productId: selectedProduct.id, version })}
                          size="sm"
                          variant="outline"
                        >
                          作为新草稿编辑
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </section>

      <Dialog onOpenChange={open => !open && setEvidence(null)} open={evidence !== null}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>诊断证据</DialogTitle>
            <DialogDescription>仅展示已同步的结构化证据引用，不读取 Cookie、Token 或原始 DOM。</DialogDescription>
          </DialogHeader>
          {evidence && (
            <dl className="grid gap-3 rounded-lg border bg-muted/20 p-4 text-sm">
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">证据名称</dt>
                <dd className="mt-1 font-medium">{evidence.label}</dd>
              </div>
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">来源</dt>
                <dd className="mt-1">{evidence.source}</dd>
              </div>
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">采集时间</dt>
                <dd className="mt-1">{new Date(evidence.capturedAt).toLocaleString('zh-CN')}</dd>
              </div>
              <div>
                <dt className="text-xs text-(--ui-text-tertiary)">证据 ID</dt>
                <dd className="mt-1 break-all font-mono text-xs">{evidence.id}</dd>
              </div>
            </dl>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
