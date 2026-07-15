import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { Intro } from './intro'

describe('Intro', () => {
  it('submits the selected quick-start prompt to the existing chat flow', () => {
    const onQuickStart = vi.fn()

    render(<Intro onQuickStart={onQuickStart} seed={0} />)

    fireEvent.click(screen.getByRole('button', { name: /做一份研究/ }))

    expect(onQuickStart).toHaveBeenCalledWith('帮我做一份研究，先整理关键资料，再给我可执行的结论和下一步。')
  })
})
