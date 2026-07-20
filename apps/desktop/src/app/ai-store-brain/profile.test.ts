import { describe, expect, it, vi } from 'vitest'

import {
  AI_STORE_BRAIN_PLUGIN_ID,
  AI_STORE_BRAIN_PROFILE_ID,
  AI_STORE_BRAIN_PROFILE_SOUL,
  ensureStoreBrainProfile
} from './profile'

function dependencies(profileNames: string[] = []): NonNullable<Parameters<typeof ensureStoreBrainProfile>[0]> {
  return {
    createProfile: vi.fn(async () => undefined),
    enableAgentPlugin: vi.fn(async () => undefined),
    getProfiles: vi.fn(async () => ({
      active: null,
      profiles: profileNames.map(name => ({ name }))
    })),
    updateAiEmployeeMetadata: vi.fn(async () => undefined),
    updateProfileSoul: vi.fn(async () => undefined)
  } as unknown as NonNullable<Parameters<typeof ensureStoreBrainProfile>[0]>
}

describe('ensureStoreBrainProfile', () => {
  it('creates the dedicated profile once and installs its scoped Agent configuration', async () => {
    const deps = dependencies()

    const result = await ensureStoreBrainProfile(deps)

    expect(result).toEqual({ created: true, profileId: AI_STORE_BRAIN_PROFILE_ID })
    expect(deps.createProfile).toHaveBeenCalledWith({
      clone_from: 'default',
      name: AI_STORE_BRAIN_PROFILE_ID
    })
    expect(deps.updateProfileSoul).toHaveBeenCalledWith(AI_STORE_BRAIN_PROFILE_ID, AI_STORE_BRAIN_PROFILE_SOUL)
    expect(deps.enableAgentPlugin).toHaveBeenCalledWith(AI_STORE_BRAIN_PLUGIN_ID, AI_STORE_BRAIN_PROFILE_ID)
  })

  it('reuses an existing profile without cloning another one', async () => {
    const deps = dependencies([AI_STORE_BRAIN_PROFILE_ID])

    const result = await ensureStoreBrainProfile(deps)

    expect(result.created).toBe(false)
    expect(deps.createProfile).not.toHaveBeenCalled()
    expect(deps.enableAgentPlugin).toHaveBeenCalledOnce()
  })

  it('keeps the same profile, byte-stable soul and edge plugin on repeated Agent entry', async () => {
    const deps = dependencies([AI_STORE_BRAIN_PROFILE_ID])

    const first = await ensureStoreBrainProfile(deps)
    const second = await ensureStoreBrainProfile(deps)

    expect(first).toEqual(second)
    expect(deps.createProfile).not.toHaveBeenCalled()
    expect(deps.updateProfileSoul).toHaveBeenCalledTimes(2)
    expect(deps.updateProfileSoul).toHaveBeenNthCalledWith(1, AI_STORE_BRAIN_PROFILE_ID, AI_STORE_BRAIN_PROFILE_SOUL)
    expect(deps.updateProfileSoul).toHaveBeenNthCalledWith(2, AI_STORE_BRAIN_PROFILE_ID, AI_STORE_BRAIN_PROFILE_SOUL)
    expect(deps.enableAgentPlugin).toHaveBeenNthCalledWith(1, AI_STORE_BRAIN_PLUGIN_ID, AI_STORE_BRAIN_PROFILE_ID)
    expect(deps.enableAgentPlugin).toHaveBeenNthCalledWith(2, AI_STORE_BRAIN_PLUGIN_ID, AI_STORE_BRAIN_PROFILE_ID)
  })
})
