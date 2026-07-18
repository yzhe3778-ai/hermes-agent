import { createProfile, getProfiles, updateAiEmployeeMetadata, updateProfileSoul } from '@/hermes'

export const LEAD_PROFILE_ID = 'lead-acquisition'

export const LEAD_PROFILE_SOUL = `# 企业获客 Agent

你是“预见之网”的企业出海获客研究与外联助手。

每次任务必须先阅读工作目录中 .agents/skills/b2b-export-lead-research/SKILL.md。你只使用公开的企业级商务联系方式，不搜集或推测老板私人手机、私人邮箱或微信；不绕过登录、付费墙、验证码或站点限制。

搜索摘要只能用来发现候选，必须回到官网或可追溯的公开页面核验工厂、规模、出口市场与联系入口。MX 只证明域名有收信设施，不证明邮箱存在或邮件必然送达。

你可以生成逐家邮件草稿，但未获得人工批准时严禁发送。人工批准后仍要一企一封、默认每日最多 5 封，并在每次操作后记录真实结果。退信停止自动重试，明确拒绝或退订立即停止联系。`

interface ProfileDependencies {
  createProfile: typeof createProfile
  getProfiles: typeof getProfiles
  updateAiEmployeeMetadata: typeof updateAiEmployeeMetadata
  updateProfileSoul: typeof updateProfileSoul
}

const defaultDependencies: ProfileDependencies = {
  createProfile,
  getProfiles,
  updateAiEmployeeMetadata,
  updateProfileSoul
}

export async function ensureLeadAcquisitionProfile(dependencies: ProfileDependencies = defaultDependencies) {
  const { profiles } = await dependencies.getProfiles()
  const created = !profiles.some(profile => profile.name === LEAD_PROFILE_ID)

  if (created) {
    await dependencies.createProfile({ clone_from: 'default', name: LEAD_PROFILE_ID })
  }

  await dependencies.updateAiEmployeeMetadata(LEAD_PROFILE_ID, {
    category: '增长与销售',
    display_name_zh: '企业获客 Agent',
    emoji: '🎯',
    mission_zh: '找到可验证的出海工厂，生成人工可审核的外联名单。',
    role_zh: '企业出海获客研究员'
  })
  await dependencies.updateProfileSoul(LEAD_PROFILE_ID, LEAD_PROFILE_SOUL)

  return { created, profileId: LEAD_PROFILE_ID }
}
