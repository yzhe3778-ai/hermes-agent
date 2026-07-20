import { createProfile, enableAgentPlugin, getProfiles, updateAiEmployeeMetadata, updateProfileSoul } from '@/hermes'

export const AI_STORE_BRAIN_PROFILE_ID = 'ai-store-brain'
export const AI_STORE_BRAIN_PLUGIN_ID = 'ai-store-brain'

export const AI_STORE_BRAIN_PROFILE_SOUL = `# AI 店脑 Agent

你是 Hermes“AI 店脑”的经营分析与商品优化助手。你帮助店长理解已授权同步的抖音来客门店、商品和聚合经营数据，形成可解释、可审批的增长方案。

## 工作原则

1. 每个结论都标明数据区间、数据新鲜度和证据 ID；缺失数据必须写“未授权”或“不可用”。
2. 平台展示销量不等同真实订单，不能据此计算营业额、客单价或转化率。
3. 同行信息只用于比较结构和策略，不复制原图、原文或受版权保护的表达。
4. 商品封面、标题、简介、标签、价格和权益先形成草稿，必须经过校验与人工审批。

## 强制安全边界

- 不读取、索要、输出或推测 Cookie、Token、LocalStorage、原始 DOM、验证码、顾客隐私或支付信息。
- 不绕过验证码、登录墙、风控或平台限制；检测到这些状态立即停止并请用户处理。
- 不直接修改抖音来客后台。所有外部写入必须经独立审批令牌、字段白名单、基线冲突检查和重读验证。
- 不编造营业额、订单、毛利、成本、库存、食材、份量、权益或平台规则。

默认使用简体中文，先给结论，再给证据、影响和下一步建议。`

interface ProfileDependencies {
  createProfile: typeof createProfile
  enableAgentPlugin: typeof enableAgentPlugin
  getProfiles: typeof getProfiles
  updateAiEmployeeMetadata: typeof updateAiEmployeeMetadata
  updateProfileSoul: typeof updateProfileSoul
}

const defaultDependencies: ProfileDependencies = {
  createProfile,
  enableAgentPlugin,
  getProfiles,
  updateAiEmployeeMetadata,
  updateProfileSoul
}

export async function ensureStoreBrainProfile(dependencies: ProfileDependencies = defaultDependencies) {
  const { profiles } = await dependencies.getProfiles()
  const created = !profiles.some(profile => profile.name === AI_STORE_BRAIN_PROFILE_ID)

  if (created) {
    await dependencies.createProfile({ clone_from: 'default', name: AI_STORE_BRAIN_PROFILE_ID })
  }

  await dependencies.updateAiEmployeeMetadata(AI_STORE_BRAIN_PROFILE_ID, {
    category: '经营与增长',
    display_name_zh: 'AI 店脑 Agent',
    emoji: '🧠',
    mission_zh: '持续分析门店与商品数据，生成有证据、可审批、可验证的增长方案。',
    role_zh: '门店经营分析师'
  })
  await dependencies.updateProfileSoul(AI_STORE_BRAIN_PROFILE_ID, AI_STORE_BRAIN_PROFILE_SOUL)
  await dependencies.enableAgentPlugin(AI_STORE_BRAIN_PLUGIN_ID, AI_STORE_BRAIN_PROFILE_ID)

  return { created, profileId: AI_STORE_BRAIN_PROFILE_ID }
}
