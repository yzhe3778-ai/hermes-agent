import { useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

export interface KnowledgeRule {
  id: string
  name: string
  triggerKeywords: string[]
  replyTemplate: string
  enabled: boolean
}

interface KnowledgeBaseProps {
  className?: string
  onRulesChange?: (rules: KnowledgeRule[]) => void
  rules: KnowledgeRule[]
}

export function KnowledgeBase({ className, onRulesChange, rules }: KnowledgeBaseProps) {
  const [newRuleName, setNewRuleName] = useState('')
  const [newRuleKeywords, setNewRuleKeywords] = useState('')
  const [newRuleTemplate, setNewRuleTemplate] = useState('')
  const [editingId, setEditingId] = useState<string | null>(null)

  const addRule = () => {
    if (!newRuleName.trim() || !newRuleTemplate.trim()) {
      return
    }

    const rule: KnowledgeRule = {
      enabled: true,
      id: `rule_${Date.now()}`,
      name: newRuleName.trim(),
      replyTemplate: newRuleTemplate.trim(),
      triggerKeywords: newRuleKeywords
        .split(/[,，\n]/)
        .map(k => k.trim())
        .filter(Boolean)
    }

    onRulesChange?.([...rules, rule])
    setNewRuleName('')
    setNewRuleKeywords('')
    setNewRuleTemplate('')
  }

  const toggleRule = (id: string) => {
    onRulesChange?.(rules.map(r => (r.id === id ? { ...r, enabled: !r.enabled } : r)))
  }

  const deleteRule = (id: string) => {
    onRulesChange?.(rules.filter(r => r.id !== id))
  }

  const updateRule = (id: string, updates: Partial<KnowledgeRule>) => {
    onRulesChange?.(rules.map(r => (r.id === id ? { ...r, ...updates } : r)))
    setEditingId(null)
  }

  return (
    <section className={cn('rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background)', className)}>
      <div className="border-b border-(--ui-stroke-tertiary) px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
          <Codicon className="text-(--ui-text-tertiary)" name="book" />
          知识库配置
        </h2>
        <p className="mt-1 text-xs text-(--ui-text-tertiary)">
          配置产品推荐话术。当用户评论触发关键词时，自动使用对应模板生成私信内容。
        </p>
      </div>

      <div className="p-4">
        <div className="grid gap-3 rounded-lg border border-(--ui-stroke-tertiary) bg-(--ui-bg-quinary) p-3">
          <h3 className="text-xs font-medium text-(--ui-text-secondary)">添加新规则</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            <Input
              onChange={e => setNewRuleName(e.target.value)}
              placeholder="规则名称，如：爱马仕价格优惠"
              value={newRuleName}
            />
            <Input
              onChange={e => setNewRuleKeywords(e.target.value)}
              placeholder="触发关键词，用逗号分隔，如：价格, 多少钱, 优惠"
              value={newRuleKeywords}
            />
          </div>
          <Textarea
            className="min-h-20"
            onChange={e => setNewRuleTemplate(e.target.value)}
            placeholder="回复模板，如：你好，看到你在直播间咨询价格，这里有对应商品信息，可以继续告诉我你想了解的款式。"
            value={newRuleTemplate}
          />
          <Button className="w-fit" disabled={!newRuleName.trim() || !newRuleTemplate.trim()} onClick={addRule} size="sm">
            <Codicon name="plus" />
            添加规则
          </Button>
        </div>

        <div className="mt-4 grid gap-2">
          {rules.length === 0 ? (
            <p className="py-4 text-center text-xs text-(--ui-text-tertiary)">暂无规则，请添加</p>
          ) : (
            rules.map(rule => (
              <div
                className={cn(
                  'rounded-lg border border-(--ui-stroke-tertiary) p-3 transition-opacity',
                  !rule.enabled && 'opacity-50'
                )}
                key={rule.id}
              >
                {editingId === rule.id ? (
                  <div className="grid gap-2">
                    <Input
                      onChange={e => updateRule(rule.id, { name: e.target.value })}
                      value={rule.name}
                    />
                    <Input
                      onChange={e =>
                        updateRule(rule.id, {
                          triggerKeywords: e.target.value.split(/[,，]/).map(k => k.trim())
                        })
                      }
                      value={rule.triggerKeywords.join(', ')}
                    />
                    <Textarea
                      className="min-h-16"
                      onChange={e => updateRule(rule.id, { replyTemplate: e.target.value })}
                      value={rule.replyTemplate}
                    />
                    <div className="flex gap-2">
                      <Button onClick={() => setEditingId(null)} size="sm" variant="secondary">
                        完成
                      </Button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-xs font-medium text-(--ui-text-primary)">{rule.name}</p>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {rule.triggerKeywords.map(kw => (
                            <Badge key={kw} variant="muted">
                              {kw}
                            </Badge>
                          ))}
                        </div>
                      </div>
                      <div className="flex gap-1">
                        <Button onClick={() => setEditingId(rule.id)} size="sm" variant="text">
                          <Codicon name="edit" />
                        </Button>
                        <Button onClick={() => toggleRule(rule.id)} size="sm" variant="text">
                          <Codicon name={rule.enabled ? 'eye' : 'eye-closed'} />
                        </Button>
                        <Button onClick={() => deleteRule(rule.id)} size="sm" variant="text">
                          <Codicon name="trash" />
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
