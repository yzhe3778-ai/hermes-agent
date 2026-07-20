import type { DouyinLeadConfig } from '@hermes/shared'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { TaskBuilder } from './task-builder'

const pocConfig: DouyinLeadConfig = {
  agentProfileId: 'douyin-lead-agent',
  collectorConfigured: true,
  collectorOrigin: 'http://127.0.0.1:9090',
  commercialAuthorizationRef: null,
  commercialUseAuthorized: false,
  operatorProfileId: 'douyin-operator',
  pocLimits: { commentsPerWork: 20, works: 3 }
}

afterEach(() => cleanup())

describe('TaskBuilder', () => {
  it('enforces POC limits and marks unlicensed jobs as POC', async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined)

    render(<TaskBuilder config={pocConfig} onCreate={onCreate} pending={false} />)

    fireEvent.change(screen.getByLabelText('搜索关键词'), {
      target: { value: '木门 装修\n全屋定制' }
    })
    fireEvent.change(screen.getByLabelText('作品上限'), { target: { value: '9' } })
    fireEvent.change(screen.getByLabelText('每个作品评论上限'), { target: { value: '200' } })
    fireEvent.change(screen.getByLabelText('目标用户画像'), {
      target: { value: '正在装修并主动询问产品方案的公开评论用户' }
    })
    fireEvent.click(screen.getByRole('button', { name: '创建采集任务' }))

    await waitFor(() => expect(onCreate).toHaveBeenCalledTimes(1))
    expect(onCreate).toHaveBeenCalledWith({
      kind: 'keyword_search',
      query: expect.objectContaining({
        commentsPerWork: 20,
        keywords: ['木门 装修', '全屋定制'],
        poc: true,
        targetAudience: '正在装修并主动询问产品方案的公开评论用户',
        worksLimit: 3
      })
    })
    expect(screen.queryByText(/定时采集/)).toBeNull()
  })

  it('rejects empty and duplicate normalized keywords before calling the API', async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined)

    render(<TaskBuilder config={pocConfig} onCreate={onCreate} pending={false} />)

    fireEvent.click(screen.getByRole('button', { name: '创建采集任务' }))
    expect(await screen.findByText('至少输入一个搜索关键词。')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('搜索关键词'), {
      target: { value: '木门   装修\n木门 装修' }
    })
    fireEvent.click(screen.getByRole('button', { name: '创建采集任务' }))

    expect(await screen.findByText('关键词去重后仍有重复，请删除重复项。')).toBeTruthy()
    expect(onCreate).not.toHaveBeenCalled()
  })

  it('creates a specified-video comment job with the POC comment cap', async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined)

    render(<TaskBuilder config={pocConfig} onCreate={onCreate} pending={false} />)

    fireEvent.click(screen.getByRole('button', { name: '指定视频' }))
    fireEvent.change(screen.getByLabelText('抖音视频链接'), {
      target: { value: 'https://www.douyin.com/video/7646665973897973043' }
    })
    fireEvent.change(screen.getByLabelText('评论上限'), { target: { value: '200' } })
    fireEvent.click(screen.getByRole('button', { name: '创建采集任务' }))

    await waitFor(() => expect(onCreate).toHaveBeenCalledTimes(1))
    expect(onCreate).toHaveBeenCalledWith({
      kind: 'video_comments',
      query: expect.objectContaining({
        commentsPerWork: 20,
        poc: true,
        videoUrl: 'https://www.douyin.com/video/7646665973897973043',
        worksLimit: 1
      })
    })
  })

  it('rejects a non-Douyin URL in specified-video mode', async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined)

    render(<TaskBuilder config={pocConfig} onCreate={onCreate} pending={false} />)

    fireEvent.click(screen.getByRole('button', { name: '指定视频' }))
    fireEvent.change(screen.getByLabelText('抖音视频链接'), {
      target: { value: 'https://example.com/video/7646665973897973043' }
    })
    fireEvent.click(screen.getByRole('button', { name: '创建采集任务' }))

    expect(await screen.findByText('请输入有效的抖音视频链接。')).toBeTruthy()
    expect(onCreate).not.toHaveBeenCalled()
  })

  it('disables double-submit while creation is pending', () => {
    render(<TaskBuilder config={pocConfig} onCreate={vi.fn()} pending />)

    expect(screen.getByRole('button', { name: '正在创建…' }).hasAttribute('disabled')).toBe(true)
  })
})
