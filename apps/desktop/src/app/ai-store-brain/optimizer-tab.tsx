import type {
  FieldChange,
  GeneratedAssetOutputContent,
  GeneratedAssetTask,
  OptimizationField,
  OptimizationPlan,
  OwnedAsset,
  ProductSummary,
  ProductVersion
} from '@hermes/shared'
import { useEffect, useMemo, useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'

import type { StoreBrainM0Client } from './client'

const FIELD_OPTIONS: { id: OptimizationField; label: string }[] = [
  { id: 'title', label: '标题' },
  { id: 'description', label: '简介' },
  { id: 'tags', label: '标签' },
  { id: 'price', label: '价格' },
  { id: 'benefits', label: '权益' },
  { id: 'cover', label: '封面' }
]

interface DraftForm {
  benefits: string
  costYuan: string
  description: string
  expectedDirection: 'decrease' | 'increase' | 'maintain'
  experimentDays: string
  minMarginRate: string
  priceYuan: string
  riskNote: string
  rollbackPoint: string
  stopCondition: string
  tags: string
  targetMetric: 'gmv' | 'orders' | 'conversion_rate' | 'unit_price'
  title: string
}

function productForm(product: ProductSummary, version?: ProductVersion): DraftForm {
  const content = version?.content ?? product.content

  return {
    benefits: content.benefits.join('\n'),
    costYuan: '',
    description: content.description,
    expectedDirection: 'increase',
    experimentDays: '7',
    minMarginRate: '30',
    priceYuan: String(content.priceFen / 100),
    riskNote: '先验证单一变量，异常时进入回滚审批',
    rollbackPoint: '恢复执行前已验证线上快照',
    stopCondition: '转化或订单连续两天下降且毛利恶化时停止',
    tags: content.tags.join('，'),
    targetMetric: 'conversion_rate',
    title: content.title
  }
}

function statusLabel(plan: OptimizationPlan): string {
  const labels: Record<OptimizationPlan['status'], string> = {
    approved: '已批准',
    draft: '草稿',
    executed: '已执行',
    executing: '执行中',
    needs_revision: '需要修改',
    partially_failed: '部分失败',
    pending_approval: '等待审批',
    ready_for_approval: '可提交审批',
    rejected: '已驳回',
    superseded: '已失效',
    validating: '校验中'
  }

  return labels[plan.status]
}

export function ProductOptimizerTab({
  client,
  initialDiagnosisIds = [],
  initialProductId,
  initialVersion,
  products
}: {
  client: StoreBrainM0Client
  initialDiagnosisIds?: string[]
  initialProductId?: string
  initialVersion?: ProductVersion
  products: ProductSummary[]
}) {
  const [assetTask, setAssetTask] = useState<GeneratedAssetTask | null>(null)
  const [assetOutput, setAssetOutput] = useState<GeneratedAssetOutputContent | null>(null)
  const [approvalId, setApprovalId] = useState<null | string>(null)

  const [busy, setBusy] = useState<null | 'asset' | 'create' | 'owned' | 'refresh' | 'save' | 'submit' | 'validate'>(
    null
  )

  const [generationConfirmed, setGenerationConfirmed] = useState(false)
  const [coverSelected, setCoverSelected] = useState(false)
  const [error, setError] = useState<null | string>(null)
  const [fields, setFields] = useState<OptimizationField[]>(['title', 'description', 'tags', 'price'])
  const [plan, setPlan] = useState<OptimizationPlan | null>(null)
  const [prompt, setPrompt] = useState('')
  const [selectedProductId, setSelectedProductId] = useState(initialProductId ?? products[0]?.id ?? '')
  const selectedProduct = products.find(product => product.id === selectedProductId) ?? products[0]
  const [form, setForm] = useState<DraftForm>(() => productForm(selectedProduct ?? products[0], initialVersion))
  const [ownedAssets, setOwnedAssets] = useState<OwnedAsset[]>([])
  const [referenceAssetIds, setReferenceAssetIds] = useState<string[]>([])
  const generatedCover = assetTask?.outputs[0] ?? null
  const generatedCoverId = generatedCover?.id ?? null
  const fieldSet = useMemo(() => new Set(fields), [fields])

  useEffect(() => {
    if (!selectedProduct) {
      return
    }

    setForm(productForm(selectedProduct, initialVersion?.productId === selectedProduct.id ? initialVersion : undefined))
    setPlan(null)
    setAssetTask(null)
    setAssetOutput(null)
    setApprovalId(null)
    setGenerationConfirmed(false)
    setCoverSelected(false)
    setPrompt(
      `${selectedProduct.content.title}，抖音团购商品封面，真实茶室环境，保留商品主体，商业摄影光线，不生成可读文字、Logo、水印或虚构权益`
    )
  }, [initialVersion, selectedProduct])

  useEffect(() => {
    let cancelled = false
    void client
      .listOwnedAssets({ limit: 50 })
      .then(page => {
        if (!cancelled) {
          setOwnedAssets(page.items)
        }
      })
      .catch(caught => {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : '本店素材库加载失败。')
        }
      })

    return () => {
      cancelled = true
    }
  }, [client])

  useEffect(() => {
    let cancelled = false
    setAssetOutput(null)

    if (assetTask?.status === 'succeeded' && generatedCoverId) {
      void client
        .getAssetOutput(assetTask.id, generatedCoverId)
        .then(output => {
          if (!cancelled) {
            setAssetOutput(output)
          }
        })
        .catch(caught => {
          if (!cancelled) {
            setError(caught instanceof Error ? caught.message : '生成图片加载失败。')
          }
        })
    }

    return () => {
      cancelled = true
    }
  }, [assetTask?.id, assetTask?.status, client, generatedCoverId])

  function toggleField(field: OptimizationField) {
    setFields(current => (current.includes(field) ? current.filter(item => item !== field) : [...current, field]))
  }

  async function run<T>(kind: Exclude<typeof busy, null>, action: () => Promise<T>, complete: (value: T) => void) {
    if (busy) {
      return
    }

    setBusy(kind)
    setError(null)

    try {
      complete(await action())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '操作失败，请稍后重试。')
    } finally {
      setBusy(null)
    }
  }

  function createPlan() {
    if (!selectedProduct || fields.length === 0) {
      return
    }

    void run(
      'create',
      () =>
        client.createOptimizationPlan({
          ...(form.costYuan ? { costFen: Math.round(Number(form.costYuan) * 100) } : {}),
          diagnosisIds: initialDiagnosisIds,
          fields,
          minMarginRate: Number(form.minMarginRate) / 100,
          productId: selectedProduct.id,
          strategy: {
            expectedDirection: form.expectedDirection,
            riskNote: form.riskNote.trim(),
            rollbackPoint: form.rollbackPoint.trim(),
            stopCondition: form.stopCondition.trim(),
            suggestedExperimentDays: Number(form.experimentDays),
            targetMetric: form.targetMetric
          }
        }),
      setPlan
    )
  }

  function buildChanges(): FieldChange[] {
    const values: Record<OptimizationField, unknown> = {
      benefits: form.benefits
        .split('\n')
        .map(value => value.trim())
        .filter(Boolean),
      cover: coverSelected ? generatedCoverId : null,
      description: form.description.trim(),
      price: Math.round(Number(form.priceYuan) * 100),
      tags: form.tags
        .split(/[,，]/)
        .map(value => value.trim())
        .filter(Boolean),
      title: form.title.trim()
    }

    return fields.map(field => ({
      field,
      proposedValue: values[field],
      rationale:
        field === 'price'
          ? '结合可核实成本和最低毛利率调整'
          : field === 'cover'
            ? '使用已确认的本店生成素材提升识别度'
            : '根据本店诊断和已选择的字段形成可审核草稿',
      sourceEvidenceIds: []
    }))
  }

  function savePlan() {
    if (!plan) {
      return
    }

    void run(
      'save',
      () =>
        client.updateOptimizationPlan(plan.id, {
          changes: buildChanges(),
          costFen: form.costYuan ? Math.round(Number(form.costYuan) * 100) : null,
          expectedUpdatedAt: plan.updatedAt,
          minMarginRate: Number(form.minMarginRate) / 100,
          strategy: {
            expectedDirection: form.expectedDirection,
            riskNote: form.riskNote.trim(),
            rollbackPoint: form.rollbackPoint.trim(),
            stopCondition: form.stopCondition.trim(),
            suggestedExperimentDays: Number(form.experimentDays),
            targetMetric: form.targetMetric
          }
        }),
      setPlan
    )
  }

  function validatePlan() {
    if (!plan) {
      return
    }

    void run('validate', () => client.validateOptimizationPlan(plan.id), setPlan)
  }

  function submitForApproval() {
    if (!plan || plan.status !== 'ready_for_approval') {
      return
    }

    void run(
      'submit',
      () => client.requestApproval(plan.id),
      approval => {
        setApprovalId(approval.id)
        setPlan(current => (current ? { ...current, status: 'pending_approval' } : current))
      }
    )
  }

  function generateCover() {
    if (!plan || !generationConfirmed || !prompt.trim()) {
      return
    }

    void run(
      'asset',
      () =>
        client.createAssetTask({
          aspectRatio: '1:1',
          count: 1,
          confirmed: generationConfirmed,
          modelRef: 'gemini-3.1-flash-lite-image',
          planId: plan.id,
          prompt: prompt.trim(),
          referenceAssetIds
        }),
      value => {
        setAssetTask(value)
        setAssetOutput(null)
        setCoverSelected(false)
      }
    )
  }

  function refreshAsset() {
    if (!assetTask) {
      return
    }

    void run('refresh', () => client.getAssetTask(assetTask.id), setAssetTask)
  }

  async function importOwnedAsset() {
    if (busy) {
      return
    }

    setBusy('owned')
    setError(null)

    try {
      const paths = await window.hermesDesktop.selectPaths({
        filters: [{ extensions: ['png', 'jpg', 'jpeg', 'webp'], name: '商品图片' }],
        multiple: false,
        title: '选择确认属于本店的商品素材'
      })

      const filePath = paths[0]

      if (!filePath) {
        return
      }

      const dataUrl = await window.hermesDesktop.readFileDataUrl(filePath)
      const matched = dataUrl.match(/^data:(image\/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=]+)$/)

      if (!matched) {
        throw new Error('所选素材不是受支持的 PNG、JPEG 或 WebP。')
      }

      const imported = await client.importOwnedAsset({
        contentBase64: matched[2],
        mimeType: matched[1] as OwnedAsset['mimeType'],
        originalName: filePath.split(/[\\/]/).pop() || 'owned-image'
      })

      setOwnedAssets(current => [imported, ...current.filter(item => item.id !== imported.id)])
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '本店素材导入失败。')
    } finally {
      setBusy(null)
    }
  }

  async function reviewOwnedAsset(asset: OwnedAsset, decision: 'approve' | 'reject') {
    if (busy) {
      return
    }

    setBusy('owned')
    setError(null)

    try {
      const reviewed = await client.reviewOwnedAsset(asset.id, decision)
      setOwnedAssets(current => current.map(item => (item.id === asset.id ? reviewed : item)))

      if (decision === 'reject') {
        setReferenceAssetIds(current => current.filter(id => id !== asset.id))
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '本店素材审核失败。')
    } finally {
      setBusy(null)
    }
  }

  function toggleReferenceAsset(assetId: string) {
    setReferenceAssetIds(current => {
      if (current.includes(assetId)) {
        return current.filter(id => id !== assetId)
      }

      if (current.length >= 4) {
        setError('一次最多选择 4 张本店参考图。')

        return current
      }

      return [...current, assetId]
    })
  }

  function downloadGeneratedCover() {
    if (!assetOutput) {
      return
    }

    const extension =
      assetOutput.mimeType === 'image/png' ? 'png' : assetOutput.mimeType === 'image/webp' ? 'webp' : 'jpg'

    const anchor = document.createElement('a')

    anchor.href = assetOutput.dataUrl
    anchor.download = `${assetOutput.id}.${extension}`
    anchor.click()
  }

  if (!selectedProduct) {
    return null
  }

  return (
    <div className="grid gap-4" data-testid="product-optimizer-tab">
      <Alert>
        <Codicon name="shield" />
        <AlertTitle>先做草稿和校验，不会直接修改抖音来客</AlertTitle>
        <AlertDescription>
          当前页只生成本地优化方案。价格受成本和最低毛利率保护；封面生图必须再次确认外部 API 调用。
        </AlertDescription>
      </Alert>

      <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-background p-3">
        <label className="text-xs text-(--ui-text-tertiary)" htmlFor="optimizer-product-select">
          优化商品
        </label>
        <select
          className="h-8 min-w-64 rounded border bg-background px-2 text-sm"
          id="optimizer-product-select"
          onChange={event => {
            const nextId = event.target.value

            if (plan && !window.confirm('切换商品会放弃当前页面中的优化草稿，是否继续？')) {
              return
            }

            setSelectedProductId(nextId)
          }}
          value={selectedProduct.id}
        >
          {products.map(product => (
            <option key={product.id} value={product.id}>
              {product.content.title}
            </option>
          ))}
        </select>
        {plan && <Badge variant="outline">{statusLabel(plan)}</Badge>}
      </div>

      <div className="grid gap-4 xl:grid-cols-[0.8fr_1.2fr]">
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">线上基线（创建方案后不可变）</h2>
          <dl className="mt-4 grid gap-3 text-sm">
            <div>
              <dt className="text-xs text-(--ui-text-tertiary)">标题</dt>
              <dd className="mt-1">{selectedProduct.content.title}</dd>
            </div>
            <div>
              <dt className="text-xs text-(--ui-text-tertiary)">简介</dt>
              <dd className="mt-1 whitespace-pre-wrap text-(--ui-text-secondary)">
                {selectedProduct.content.description}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-(--ui-text-tertiary)">标签</dt>
              <dd className="mt-1">{selectedProduct.content.tags.join('、') || '未设置'}</dd>
            </div>
            <div>
              <dt className="text-xs text-(--ui-text-tertiary)">价格</dt>
              <dd className="mt-1">¥{(selectedProduct.content.priceFen / 100).toFixed(2)}</dd>
            </div>
          </dl>
        </section>

        <section className="rounded-xl border bg-background p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">优化草稿</h2>
            {!plan && (
              <Button disabled={fields.length === 0 || busy !== null} onClick={createPlan} size="sm">
                建立优化草稿
              </Button>
            )}
          </div>
          <div className="mt-4 flex flex-wrap gap-3">
            {FIELD_OPTIONS.map(option => (
              <label className="flex items-center gap-1.5 text-xs" key={option.id}>
                <input
                  checked={fieldSet.has(option.id)}
                  disabled={plan !== null}
                  onChange={() => toggleField(option.id)}
                  type="checkbox"
                />
                {option.label}
              </label>
            ))}
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Input
              aria-label="优化标题"
              disabled={!fieldSet.has('title')}
              onChange={event => setForm(value => ({ ...value, title: event.target.value }))}
              value={form.title}
            />
            <Input
              aria-label="优化价格"
              disabled={!fieldSet.has('price')}
              inputMode="decimal"
              onChange={event => setForm(value => ({ ...value, priceYuan: event.target.value }))}
              placeholder="价格（元）"
              value={form.priceYuan}
            />
            <Input
              aria-label="商品成本"
              inputMode="decimal"
              onChange={event => setForm(value => ({ ...value, costYuan: event.target.value }))}
              placeholder="可核实成本（元）"
              value={form.costYuan}
            />
            <Input
              aria-label="最低毛利率"
              inputMode="decimal"
              onChange={event => setForm(value => ({ ...value, minMarginRate: event.target.value }))}
              placeholder="最低毛利率（%）"
              value={form.minMarginRate}
            />
            <Textarea
              aria-label="优化简介"
              className="sm:col-span-2"
              disabled={!fieldSet.has('description')}
              onChange={event => setForm(value => ({ ...value, description: event.target.value }))}
              value={form.description}
            />
            <Input
              aria-label="优化标签"
              className="sm:col-span-2"
              disabled={!fieldSet.has('tags')}
              onChange={event => setForm(value => ({ ...value, tags: event.target.value }))}
              placeholder="标签用逗号分隔"
              value={form.tags}
            />
            <Textarea
              aria-label="优化权益"
              className="sm:col-span-2"
              disabled={!fieldSet.has('benefits')}
              onChange={event => setForm(value => ({ ...value, benefits: event.target.value }))}
              placeholder="每行一项可核实权益"
              value={form.benefits}
            />
          </div>
          <div className="mt-4 grid gap-3 rounded-lg border bg-muted/20 p-3 sm:grid-cols-2">
            <label className="grid gap-1 text-xs text-(--ui-text-secondary)">
              目标指标
              <select
                aria-label="方案目标指标"
                className="h-9 rounded border bg-background px-2 text-sm"
                onChange={event =>
                  setForm(value => ({ ...value, targetMetric: event.target.value as DraftForm['targetMetric'] }))
                }
                value={form.targetMetric}
              >
                <option value="conversion_rate">转化率</option>
                <option value="gmv">营业额</option>
                <option value="orders">订单量</option>
                <option value="unit_price">客单价</option>
              </select>
            </label>
            <label className="grid gap-1 text-xs text-(--ui-text-secondary)">
              预期方向
              <select
                aria-label="方案预期方向"
                className="h-9 rounded border bg-background px-2 text-sm"
                onChange={event =>
                  setForm(value => ({
                    ...value,
                    expectedDirection: event.target.value as DraftForm['expectedDirection']
                  }))
                }
                value={form.expectedDirection}
              >
                <option value="increase">提升</option>
                <option value="maintain">保持</option>
                <option value="decrease">降低</option>
              </select>
            </label>
            <Input
              aria-label="建议实验天数"
              inputMode="numeric"
              onChange={event => setForm(value => ({ ...value, experimentDays: event.target.value }))}
              placeholder="建议实验天数"
              value={form.experimentDays}
            />
            <Input
              aria-label="停止条件"
              onChange={event => setForm(value => ({ ...value, stopCondition: event.target.value }))}
              value={form.stopCondition}
            />
            <Input
              aria-label="风险说明"
              onChange={event => setForm(value => ({ ...value, riskNote: event.target.value }))}
              value={form.riskNote}
            />
            <Input
              aria-label="回滚点"
              onChange={event => setForm(value => ({ ...value, rollbackPoint: event.target.value }))}
              value={form.rollbackPoint}
            />
          </div>
          {plan && (
            <div className="mt-4 flex flex-wrap gap-2">
              <Button disabled={busy !== null} onClick={savePlan} size="sm" variant="outline">
                <Codicon name="save" />
                保存草稿
              </Button>
              <Button disabled={busy !== null} onClick={validatePlan} size="sm">
                <Codicon name="verified" />
                检查事实与利润
              </Button>
              {plan.status === 'ready_for_approval' && (
                <Button disabled={busy !== null} onClick={submitForApproval} size="sm">
                  <Codicon name="send" />
                  提交审批
                </Button>
              )}
            </div>
          )}
        </section>
      </div>

      {plan && fieldSet.has('cover') && (
        <section className="rounded-xl border bg-background p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold">Yunwu 商品封面候选</h2>
              <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                gemini-3.1-flash-lite-image · 固定 1:1、单张；生成结果仍需人工选择后才能进入方案。
              </p>
            </div>
            {assetTask && <Badge variant="outline">任务：{assetTask.status}</Badge>}
          </div>
          <div className="mt-4 rounded-lg border p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-xs font-semibold">本店素材库</h3>
                <p className="mt-1 text-xs text-(--ui-text-tertiary)">
                  导入后先确认归属；只有审核通过的本店素材才能发送给 Yunwu，最多 4 张。
                </p>
              </div>
              <Button disabled={busy !== null} onClick={() => void importOwnedAsset()} size="sm" variant="outline">
                <Codicon name="cloud-upload" />
                导入本店素材
              </Button>
            </div>
            <div className="mt-3 grid gap-2">
              {ownedAssets.map(asset => (
                <div
                  className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-muted/30 px-3 py-2 text-xs"
                  key={asset.id}
                >
                  <div>
                    <p className="font-medium">{asset.originalName}</p>
                    <p className="mt-0.5 text-(--ui-text-tertiary)">
                      {(asset.byteSize / 1024).toFixed(0)} KB · {asset.reviewStatus}
                    </p>
                  </div>
                  {asset.reviewStatus === 'pending' && (
                    <div className="flex gap-2">
                      <Button
                        disabled={busy !== null}
                        onClick={() => void reviewOwnedAsset(asset, 'approve')}
                        size="sm"
                        variant="outline"
                      >
                        确认归属
                      </Button>
                      <Button
                        disabled={busy !== null}
                        onClick={() => void reviewOwnedAsset(asset, 'reject')}
                        size="sm"
                        variant="outline"
                      >
                        拒绝
                      </Button>
                    </div>
                  )}
                  {asset.reviewStatus === 'approved' && (
                    <label className="flex items-center gap-2">
                      <input
                        aria-label={`选用参考素材 ${asset.originalName}`}
                        checked={referenceAssetIds.includes(asset.id)}
                        onChange={() => toggleReferenceAsset(asset.id)}
                        type="checkbox"
                      />
                      用于本次生图
                    </label>
                  )}
                  {asset.reviewStatus === 'rejected' && <Badge variant="outline">已拒绝</Badge>}
                </div>
              ))}
              {ownedAssets.length === 0 && (
                <p className="text-xs text-(--ui-text-tertiary)">还没有本店素材；不选择参考图时使用文生图。</p>
              )}
            </div>
          </div>
          <Textarea
            aria-label="Yunwu 生图提示词"
            className="mt-4"
            onChange={event => setPrompt(event.target.value)}
            value={prompt}
          />
          <label className="mt-3 flex items-start gap-2 text-sm">
            <input
              checked={generationConfirmed}
              onChange={event => setGenerationConfirmed(event.target.checked)}
              type="checkbox"
            />
            我确认本次将向 Yunwu 发送提示词和所选本店图片，并调用 gemini-3.1-flash-lite-image。
          </label>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              disabled={!generationConfirmed || !prompt.trim() || busy !== null}
              onClick={generateCover}
              size="sm"
            >
              <Codicon name="sparkle" />
              确认并生成 1 张
            </Button>
            {assetTask && ['submitted', 'running'].includes(assetTask.status) && (
              <Button disabled={busy !== null} onClick={refreshAsset} size="sm" variant="outline">
                <Codicon name="refresh" />
                刷新生图结果
              </Button>
            )}
          </div>
          <p className="mt-2 text-xs text-(--ui-text-tertiary)">
            {referenceAssetIds.length > 0
              ? `已选 ${referenceAssetIds.length} 张本店参考图，将使用 Yunwu 图生图。`
              : '未选参考图，将使用 Yunwu 文生图兜底。'}
          </p>
          {assetOutput && generatedCover && (
            <div className="mt-4 grid gap-3 rounded-lg border p-3 sm:grid-cols-[minmax(0,320px)_1fr]">
              <img
                alt="Yunwu 生成的商品封面候选"
                className="aspect-square w-full rounded-lg border object-cover"
                src={assetOutput.dataUrl}
              />
              <div className="grid content-start gap-2 text-xs text-(--ui-text-secondary)">
                <p className="font-medium text-foreground">已安全保存生成结果</p>
                <p>
                  {generatedCover.width ?? '未知'} × {generatedCover.height ?? '未知'} ·{' '}
                  {(generatedCover.byteSize / 1024 / 1024).toFixed(2)} MB
                </p>
                <p>Provider：Yunwu · {assetTask?.modelRef}</p>
                <Button onClick={downloadGeneratedCover} size="sm" type="button" variant="outline">
                  <Codicon name="cloud-download" />
                  下载候选图
                </Button>
              </div>
            </div>
          )}
          {generatedCoverId && (
            <label className="mt-3 flex items-center gap-2 text-xs text-emerald-600">
              <input
                checked={coverSelected}
                onChange={event => setCoverSelected(event.target.checked)}
                type="checkbox"
              />
              人工选用此素材进入方案：{generatedCoverId}
            </label>
          )}
        </section>
      )}

      {plan && plan.validation.length > 0 && (
        <section className="rounded-xl border bg-background p-5">
          <h2 className="text-sm font-semibold">校验结果</h2>
          <ul className="mt-3 grid gap-2">
            {plan.validation.map((finding, index) => (
              <li
                className="rounded-lg bg-muted/40 px-3 py-2 text-sm"
                key={`${finding.code}-${finding.field}-${index}`}
              >
                <Badge className="mr-2" variant={finding.severity === 'error' ? 'destructive' : 'outline'}>
                  {finding.severity}
                </Badge>
                {finding.message}
              </li>
            ))}
          </ul>
        </section>
      )}

      {approvalId && (
        <p className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 text-sm text-emerald-700">
          已进入审批队列：{approvalId}
        </p>
      )}

      {error && <p className="rounded-lg border border-destructive/40 p-3 text-sm text-destructive">{error}</p>}
    </div>
  )
}
