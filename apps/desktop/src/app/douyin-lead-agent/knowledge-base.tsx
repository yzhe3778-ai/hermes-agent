import type { MessageRule, MessageRuleInput } from '@hermes/shared'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

export type KnowledgeRule = MessageRule

interface KnowledgeBaseProps {
  className?: string
  onCreate: (input: MessageRuleInput) => Promise<void>
  onUpdate: (ruleId: string, input: MessageRuleInput) => Promise<void>
  rules: MessageRule[]
}

function parseKeywords(value: string): string[] {
  return value
    .split(/[,，\n]/)
    .map(keyword => keyword.trim().replace(/\s+/g, ' '))
    .filter(Boolean)
}

function editable(rule: MessageRule): MessageRuleInput {
  return {
    enabled: rule.enabled,
    keywords: rule.keywords,
    name: rule.name,
    replyTemplate: rule.replyTemplate
  }
}

export function KnowledgeBase({ className, onCreate, onUpdate, rules }: KnowledgeBaseProps) {
  const [newRuleName, setNewRuleName] = useState('')
  const [newRuleKeywords, setNewRuleKeywords] = useState('')
  const [newRuleTemplate, setNewRuleTemplate] = useState('')
  const [editing, setEditing] = useState<null | { id: string; input: MessageRuleInput }>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const addRule = async () => {
    const input: MessageRuleInput = {
      enabled: true,
      keywords: parseKeywords(newRuleKeywords),
      name: newRuleName.trim(),
      replyTemplate: newRuleTemplate.trim()
    }

    setBusyId('new')
    setError(null)

    try {
      await onCreate(input)
      setNewRuleName('')
      setNewRuleKeywords('')
      setNewRuleTemplate('')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '消息规则保存失败。')
    } finally {
      setBusyId(null)
    }
  }

  const saveRule = async () => {
    if (!editing) {
      return
    }

    setBusyId(editing.id)
    setError(null)

    try {
      await onUpdate(editing.id, editing.input)
      setEditing(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '消息规则更新失败。')
    } finally {
      setBusyId(null)
    }
  }

  const toggleRule = async (rule: MessageRule) => {
    setBusyId(rule.id)
    setError(null)

    try {
      await onUpdate(rule.id, { ...editable(rule), enabled: !rule.enabled })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '消息规则更新失败。')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
      <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
          <Codicon className="text-(--ui-text-tertiary)" name="book" />
          消息规则
        </h2>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">
          启用规则命中直播评论后，系统自动建立高价值用户、核对抖音号并按该版本生成私信草稿。
        </p>
      </div>

      <div className="p-4">
        <div className="grid gap-3 rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) p-3">
          <h3 className="text-xs font-medium text-(--ui-text-secondary)">添加规则</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            <Input onChange={event => setNewRuleName(event.target.value)} placeholder="规则名称" value={newRuleName} />
            <Input
              onChange={event => setNewRuleKeywords(event.target.value)}
              placeholder="触发关键词，用逗号分隔"
              value={newRuleKeywords}
            />
          </div>
          <Textarea
            className="min-h-20"
            onChange={event => setNewRuleTemplate(event.target.value)}
            placeholder="命中后生成的私信模板"
            value={newRuleTemplate}
          />
          <Button
            className="w-fit"
            disabled={
              busyId !== null ||
              !newRuleName.trim() ||
              parseKeywords(newRuleKeywords).length === 0 ||
              !newRuleTemplate.trim()
            }
            onClick={() => void addRule()}
            size="sm"
          >
            <Codicon name={busyId === 'new' ? 'loading' : 'plus'} spinning={busyId === 'new'} />
            添加规则
          </Button>
        </div>

        {error && (
          <Alert className="mt-3" variant="destructive">
            <Codicon name="error" />
            <AlertTitle>规则未保存</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="mt-4 grid gap-2">
          {rules.length === 0 ? (
            <p className="py-4 text-center text-xs text-(--ui-text-tertiary)">暂无规则，请先添加</p>
          ) : (
            rules.map(rule => (
              <div
                className={cn(
                  'rounded-lg border border-(--ui-stroke-tertiary) p-3 transition-opacity',
                  !rule.enabled && 'opacity-55'
                )}
                key={rule.id}
              >
                {editing?.id === rule.id ? (
                  <div className="grid gap-2">
                    <Input
                      onChange={event =>
                        setEditing(current =>
                          current ? { ...current, input: { ...current.input, name: event.target.value } } : current
                        )
                      }
                      value={editing.input.name}
                    />
                    <Input
                      onChange={event =>
                        setEditing(current =>
                          current
                            ? { ...current, input: { ...current.input, keywords: parseKeywords(event.target.value) } }
                            : current
                        )
                      }
                      value={editing.input.keywords.join(', ')}
                    />
                    <Textarea
                      className="min-h-16"
                      onChange={event =>
                        setEditing(current =>
                          current
                            ? { ...current, input: { ...current.input, replyTemplate: event.target.value } }
                            : current
                        )
                      }
                      value={editing.input.replyTemplate}
                    />
                    <div className="flex gap-2">
                      <Button disabled={busyId !== null} onClick={() => void saveRule()} size="sm">
                        保存
                      </Button>
                      <Button disabled={busyId !== null} onClick={() => setEditing(null)} size="sm" variant="secondary">
                        取消
                      </Button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <p className="text-xs font-medium text-(--ui-text-primary)">{rule.name}</p>
                          <Badge variant={rule.enabled ? 'default' : 'muted'}>v{rule.version}</Badge>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {rule.keywords.map(keyword => (
                            <Badge key={keyword} variant="muted">
                              {keyword}
                            </Badge>
                          ))}
                        </div>
                      </div>
                      <div className="flex gap-1">
                        <Button
                          disabled={busyId !== null}
                          onClick={() => setEditing({ id: rule.id, input: editable(rule) })}
                          size="sm"
                          variant="text"
                        >
                          <Codicon name="edit" />
                        </Button>
                        <Button
                          disabled={busyId !== null}
                          onClick={() => void toggleRule(rule)}
                          size="sm"
                          variant="text"
                        >
                          <Codicon name={rule.enabled ? 'eye' : 'eye-closed'} />
                        </Button>
                      </div>
                    </div>
                    <p className="mt-2 text-xs leading-5 text-(--ui-text-secondary)">{rule.replyTemplate}</p>
                  </>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </section>
  )
}
