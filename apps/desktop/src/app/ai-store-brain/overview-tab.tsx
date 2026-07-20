import type { ProductSummary, StoreOverview } from '@hermes/shared'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Codicon } from '@/components/ui/codicon'

function formatFen(value: number): string {
  return new Intl.NumberFormat('zh-CN', { currency: 'CNY', style: 'currency' }).format(value / 100)
}

function metricText(value: null | number, kind: 'currency' | 'number'): string {
  if (value === null) {
    return '暂不可用'
  }

  return kind === 'currency' ? formatFen(value) : new Intl.NumberFormat('zh-CN').format(value)
}

function changeText(value: null | number): string {
  if (value === null) {
    return '暂无可比区间'
  }

  return `${value >= 0 ? '+' : ''}${(value * 100).toFixed(1)}% 对比上一周期`
}

function percentText(value: null | number): string {
  return value === null ? '暂不可用' : `${(value * 100).toFixed(1)}%`
}

export function StoreOverviewTab({
  overview,
  products
}: {
  overview: null | StoreOverview
  products: ProductSummary[]
}) {
  const metricsAvailable = overview?.orders.completeness !== 'unavailable'
  const displayedSales = products.reduce((total, product) => total + (product.platformDisplayedSales ?? 0), 0)

  const cards = [
    {
      change: overview?.grossMerchandiseValueFen.changeRate ?? null,
      completeness: overview?.grossMerchandiseValueFen.completeness ?? 'unavailable',
      kind: 'currency' as const,
      label: '营业额',
      value: overview?.grossMerchandiseValueFen.value ?? null
    },
    {
      change: overview?.orders.changeRate ?? null,
      completeness: overview?.orders.completeness ?? 'unavailable',
      kind: 'number' as const,
      label: '订单',
      value: overview?.orders.value ?? null
    },
    {
      change: overview?.unitPriceFen.changeRate ?? null,
      completeness: overview?.unitPriceFen.completeness ?? 'unavailable',
      kind: 'currency' as const,
      label: '客单价',
      value: overview?.unitPriceFen.value ?? null
    },
    {
      change: overview?.visitors.changeRate ?? null,
      completeness: overview?.visitors.completeness ?? 'unavailable',
      kind: 'number' as const,
      label: '访问人数',
      value: overview?.visitors.value ?? null
    },
    {
      change: overview?.conversionRate?.changeRate ?? null,
      completeness: overview?.conversionRate?.completeness ?? 'unavailable',
      kind: 'percent' as const,
      label: '访问转化率',
      value: overview?.conversionRate?.value ?? null
    },
    {
      change: overview?.verifiedAmountFen?.changeRate ?? null,
      completeness: overview?.verifiedAmountFen?.completeness ?? 'unavailable',
      kind: 'currency' as const,
      label: '核销金额',
      value: overview?.verifiedAmountFen?.value ?? null
    },
    {
      change: overview?.verifiedOrders?.changeRate ?? null,
      completeness: overview?.verifiedOrders?.completeness ?? 'unavailable',
      kind: 'number' as const,
      label: '核销券数',
      value: overview?.verifiedOrders?.value ?? null
    },
    {
      change: overview?.refundAmountFen?.changeRate ?? null,
      completeness: overview?.refundAmountFen?.completeness ?? 'unavailable',
      kind: 'currency' as const,
      label: '退款金额',
      value: overview?.refundAmountFen?.value ?? null
    }
  ]

  return (
    <div className="grid gap-4" data-testid="store-overview-tab">
      {!metricsAvailable && (
        <Alert variant="warning">
          <Codicon name="info" />
          <AlertTitle>商品已同步，经营指标暂不可用</AlertTitle>
          <AlertDescription>
            可能是生意经尚未授权或平台本次读取失败，可重新同步。平台展示已售仅作展示值，不参与经营指标计算。
          </AlertDescription>
        </Alert>
      )}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map(card => (
          <article className="rounded-xl border bg-background p-4" key={card.label}>
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs text-(--ui-text-tertiary)">{card.label}</p>
              <Badge variant={card.completeness === 'complete' ? 'default' : 'outline'}>
                {card.completeness === 'complete' ? '完整' : card.completeness === 'partial' ? '部分' : '暂不可用'}
              </Badge>
            </div>
            <p className="mt-2 text-2xl font-semibold">
              {card.kind === 'percent' ? percentText(card.value) : metricText(card.value, card.kind)}
            </p>
            <p className="mt-1 text-xs text-(--ui-text-tertiary)">{changeText(card.change)}</p>
          </article>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <section className="overflow-hidden rounded-xl border bg-background">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">商品经营快照</h2>
            <p className="mt-0.5 text-xs text-(--ui-text-tertiary)">所有数值都来自最近一次授权同步。</p>
          </div>
          <div className="divide-y">
            {products.slice(0, 8).map(product => (
              <div className="grid grid-cols-[minmax(0,1fr)_7rem_7rem] gap-3 px-4 py-3" key={product.id}>
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{product.content.title}</p>
                  <p className="mt-0.5 truncate text-xs text-(--ui-text-tertiary)">
                    {formatFen(product.content.priceFen)} · 数据于{' '}
                    {new Date(product.freshnessAt).toLocaleDateString('zh-CN')}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-(--ui-text-tertiary)">营业额</p>
                  <p className="mt-0.5 text-sm font-medium">
                    {metricText(product.metrics.grossMerchandiseValueFen, 'currency')}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-(--ui-text-tertiary)">订单</p>
                  <p className="mt-0.5 text-sm font-medium">{metricText(product.metrics.orders, 'number')}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <aside className="rounded-xl border bg-background p-4">
          <p className="text-xs text-(--ui-text-tertiary)">同步范围</p>
          <p className="mt-2 text-2xl font-semibold">{products.length}</p>
          <p className="text-xs text-(--ui-text-tertiary)">个商品</p>
          <div className="my-4 border-t" />
          <p className="text-xs text-(--ui-text-tertiary)">平台展示已售合计</p>
          <p className="mt-2 text-2xl font-semibold">{displayedSales}</p>
          <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">该值不等同真实订单，不用于计算营业额。</p>
          <div className="my-4 border-t" />
          <p className="text-xs text-(--ui-text-tertiary)">毛利润</p>
          <p className="mt-2 text-sm font-semibold">成本未配置，暂不估算</p>
          <p className="mt-1 text-xs leading-5 text-(--ui-text-tertiary)">
            只有商品成本覆盖完整且来源可验证时，才会展示毛利润，避免用售价猜成本。
          </p>
        </aside>
      </div>
    </div>
  )
}
