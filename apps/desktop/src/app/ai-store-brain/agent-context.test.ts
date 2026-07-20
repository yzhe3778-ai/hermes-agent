import { describe, expect, it } from 'vitest'

import { buildPeerDiscoveryPrompt, buildStoreBrainAgentPrompt } from './agent-context'

describe('AI 店脑 Agent 安全上下文', () => {
  it('只序列化业务字段并忽略误传的凭证形状字段', () => {
    const prompt = buildPeerDiscoveryPrompt({
      cookie: 'session=never-serialize',
      priceFen: 8800,
      productId: 'product-1',
      storeId: 'store-1',
      title: '双人功夫茶',
      token: 'never-serialize'
    } as never)

    expect(prompt).toContain('product-1')
    expect(prompt).toContain('store-1')
    expect(prompt).toContain('8800 分')
    expect(prompt).not.toContain('never-serialize')
    expect(prompt).not.toContain('session=')
  })

  it('清除标题中的凭证样式和控制字符，并拒绝不安全 ID', () => {
    const prompt = buildPeerDiscoveryPrompt({
      priceFen: 100,
      productId: 'product-1',
      storeId: 'store-1',
      title: 'Cookie:\nsecret Token'
    })

    expect(prompt).not.toContain('Cookie:\nsecret Token')
    expect(prompt).toContain('[敏感样式已移除]')
    expect(() =>
      buildPeerDiscoveryPrompt({ priceFen: 100, productId: 'bad id', storeId: 'store-1', title: '标题' })
    ).toThrow('商品 ID 格式不安全')
  })

  it('通用分析提示词保持只读边界稳定', () => {
    const prompt = buildStoreBrainAgentPrompt({ tabLabel: '经营总览' })

    expect(prompt).toContain('ai-store-brain:ai-store-brain-analysis skill')
    expect(prompt).toContain('最多 3 个优先动作')
    expect(prompt).toContain('不要执行任何抖音来客写入')
  })

  it('同行发现也使用插件技能的完整命名空间', () => {
    const prompt = buildPeerDiscoveryPrompt({
      priceFen: 8800,
      productId: 'product-1',
      storeId: 'store-1',
      title: '双人功夫茶'
    })

    expect(prompt).toContain('ai-store-brain:ai-store-brain-analysis skill')
  })
})
