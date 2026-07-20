import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { AiStoreBrainView } from './index'

afterEach(() => cleanup())

describe('AI 店脑页面壳', () => {
  it('展示固定五 Tab，并在未登录时锁定业务数据', () => {
    render(<AiStoreBrainView />)

    expect(screen.getByRole('tab', { name: '经营总览' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '商品诊断' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '同行对标' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '优化方案' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: '巡店与审批' })).toBeTruthy()
    expect(screen.getByText('连接抖音来客后启用此工作区')).toBeTruthy()
    expect(screen.getByText('尚未同步')).toBeTruthy()
  })

  it('切换 Tab 后保持数据门禁并更新页面说明', () => {
    render(<AiStoreBrainView />)

    fireEvent.mouseDown(screen.getByRole('tab', { name: '同行对标' }), { button: 0 })

    expect(screen.getByText('选择真正可比的同行样本，解释差距但不照搬。')).toBeTruthy()
    expect(screen.getByText('连接抖音来客后启用此工作区')).toBeTruthy()
  })

  it('把登录动作交给专用会话桥接层', async () => {
    const onConnect = vi.fn().mockResolvedValue(undefined)
    render(<AiStoreBrainView onConnect={onConnect} />)

    fireEvent.click(screen.getAllByRole('button', { name: '登录抖音来客' })[0])

    await waitFor(() => expect(onConnect).toHaveBeenCalledTimes(1))
  })
})
