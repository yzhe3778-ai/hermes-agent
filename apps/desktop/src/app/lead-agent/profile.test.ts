import { describe, expect, it, vi } from 'vitest'

import { ensureLeadAcquisitionProfile, LEAD_PROFILE_ID, LEAD_PROFILE_SOUL } from './profile'

function dependencies(profileNames: string[]) {
  return {
    createProfile: vi.fn(async () => ({ name: LEAD_PROFILE_ID, ok: true, path: '/tmp/isolated' })),
    getProfiles: vi.fn(async () => ({
      profiles: profileNames.map(name => ({
        has_env: false,
        is_default: name === 'default',
        model: null,
        name,
        path: `/tmp/isolated/${name}`,
        provider: null,
        skill_count: 0
      }))
    })),
    updateAiEmployeeMetadata: vi.fn(async () => ({
      category: '增长与销售',
      description: '',
      display_name_zh: '企业获客 Agent',
      emoji: '🎯',
      gateway_running: false,
      mission_zh: '',
      model: null,
      profile_id: LEAD_PROFILE_ID,
      profile_path: '/tmp/isolated',
      provider: null,
      role_zh: '',
      skill_count: 0,
      sort_order: 0,
      soul_path: '/tmp/isolated/SOUL.md',
      system_name_locked: false
    })),
    updateProfileSoul: vi.fn(async () => ({ ok: true }))
  }
}

describe('ensureLeadAcquisitionProfile', () => {
  it('creates the dedicated profile once and writes metadata plus safety soul', async () => {
    const deps = dependencies(['default'])
    const result = await ensureLeadAcquisitionProfile(deps)

    expect(result).toEqual({ created: true, profileId: LEAD_PROFILE_ID })
    expect(deps.createProfile).toHaveBeenCalledWith({ clone_from: 'default', name: LEAD_PROFILE_ID })
    expect(deps.updateAiEmployeeMetadata).toHaveBeenCalledWith(
      LEAD_PROFILE_ID,
      expect.objectContaining({ display_name_zh: '企业获客 Agent' })
    )
    expect(deps.updateProfileSoul).toHaveBeenCalledWith(LEAD_PROFILE_ID, LEAD_PROFILE_SOUL)
    expect(LEAD_PROFILE_SOUL).toContain('未获得人工批准时严禁发送')
    expect(LEAD_PROFILE_SOUL).toContain('候选企业数、严格 Ready 数、Agent 可发送队列数是三个独立指标')
    expect(LEAD_PROFILE_SOUL).toContain('products 不能替代 product_focus')
    expect(LEAD_PROFILE_SOUL).toContain('mail_status 是发送状态，不能替代 status')
    expect(LEAD_PROFILE_SOUL).toContain('data_quality.passed=false')
    expect(LEAD_PROFILE_SOUL).toContain('Tavily API')
    expect(LEAD_PROFILE_SOUL).toContain('浏览器逐家打开官网')
  })

  it('reuses an existing profile without recreating it', async () => {
    const deps = dependencies(['default', LEAD_PROFILE_ID])
    const result = await ensureLeadAcquisitionProfile(deps)

    expect(result.created).toBe(false)
    expect(deps.createProfile).not.toHaveBeenCalled()
    expect(deps.updateProfileSoul).toHaveBeenCalledOnce()
  })
})
