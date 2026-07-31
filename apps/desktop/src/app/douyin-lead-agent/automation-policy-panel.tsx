import type { DirectMessageAutomationPolicy } from '@hermes/shared'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { cn } from '@/lib/utils'

interface AutomationPolicyPanelProps {
  className?: string
  onChangeMode: (mode: 'automatic' | 'manual') => Promise<void>
  policy: DirectMessageAutomationPolicy | null
}

export function AutomationPolicyPanel({ className, onChangeMode, policy }: AutomationPolicyPanelProps) {
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const automatic = policy?.mode === 'automatic'
  const setManual = async () => {
    setBusy(true)
    setError(null)
    try {
      await onChangeMode('manual')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法切换到人工审核。')
    } finally {
      setBusy(false)
    }
  }

  const setAutomatic = async () => {
    setBusy(true)
    setError(null)
    try {
      await onChangeMode('automatic')
      setConfirmOpen(false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法开启全自动模式。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={cn('border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4', className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="settings-gear" />
            私信发送模式
          </h2>
          <p className="mt-1 text-xs text-(--ui-text-tertiary)">自动模式仅处理已启用规则命中的直播线索。</p>
        </div>
        <Badge variant={automatic ? 'warn' : 'muted'}>{automatic ? '全自动' : '人工审核'}</Badge>
      </div>

      <div
        aria-label="私信发送模式"
        className="mt-3 inline-flex overflow-hidden border border-(--ui-stroke-tertiary)"
        role="group"
      >
        <Button
          aria-pressed={!automatic}
          disabled={busy || !automatic}
          onClick={() => void setManual()}
          size="sm"
          variant={!automatic ? 'default' : 'ghost'}
        >
          人工审核
        </Button>
        <Button
          aria-pressed={automatic}
          disabled={busy || automatic || !policy?.eligibleForAutomatic}
          onClick={() => setConfirmOpen(true)}
          size="sm"
          variant={automatic ? 'default' : 'ghost'}
        >
          全自动
        </Button>
      </div>

      {policy && (
        <div className="mt-3 grid grid-cols-3 gap-px overflow-hidden border border-(--ui-stroke-tertiary) bg-(--ui-stroke-tertiary) text-center text-xs">
          <div className="bg-(--ui-card-background) px-2 py-2">
            <p className="text-(--ui-text-tertiary)">今日已发送</p>
            <p className="mt-1 font-medium text-(--ui-text-primary)">
              {policy.dailySent}/{policy.dailyCap}
            </p>
          </div>
          <div className="bg-(--ui-card-background) px-2 py-2">
            <p className="text-(--ui-text-tertiary)">可用额度</p>
            <p className="mt-1 font-medium text-(--ui-text-primary)">{policy.remainingDailyCap}</p>
          </div>
          <div className="bg-(--ui-card-background) px-2 py-2">
            <p className="text-(--ui-text-tertiary)">人工验证</p>
            <p className="mt-1 font-medium text-(--ui-text-primary)">
              {policy.verifiedManualSends}/{policy.minimumVerifiedManualSends}
            </p>
          </div>
        </div>
      )}

      {policy?.circuitBreakerOpen && (
        <Alert className="mt-3" variant="destructive">
          <Codicon name="warning" />
          <AlertTitle>已自动切回人工审核</AlertTitle>
          <AlertDescription>{policy.circuitBreakerReason || '自动执行遇到风险，需要人工复核。'}</AlertDescription>
        </Alert>
      )}
      {error && (
        <Alert className="mt-3" variant="destructive">
          <Codicon name="error" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <ConfirmDialog
        cancelLabel="继续人工审核"
        confirmLabel="开启全自动"
        description="系统将只处理当前启用的直播消息规则；每天最多发送 10 条。验证码、风控、身份不符、浏览器失联或回读不确定时会立即停止并切回人工审核。"
        onConfirm={() => void setAutomatic()}
        onClose={() => setConfirmOpen(false)}
        open={confirmOpen}
        title="开启全自动私信？"
      />
    </section>
  )
}
