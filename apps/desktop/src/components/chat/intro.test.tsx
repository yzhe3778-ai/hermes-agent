import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { Intro } from './intro'

describe('Intro', () => {
  it('renders the stable Hermes wordmark without requiring a quick-start callback', () => {
    render(<Intro seed={0} />)

    expect(screen.getByLabelText('HERMES AGENT')).toBeTruthy()
  })
})
