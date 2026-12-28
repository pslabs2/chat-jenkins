// @vitest-environment jsdom

import '@testing-library/jest-dom/vitest'
import {
  cleanup,
  fireEvent,
  render,
  screen,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Composer } from './Composer'

afterEach(cleanup)

describe('Composer', () => {
  it('disables send when the message is empty', () => {
    render(
      <Composer
        onSend={vi.fn()}
        onStop={vi.fn()}
        isStreaming={false}
      />,
    )

    expect(
      screen.getByRole('button', { name: 'Send' }),
    ).toBeDisabled()
  })

  it('submits a message', () => {
    const onSend = vi.fn()

    render(
      <Composer
        onSend={onSend}
        onStop={vi.fn()}
        isStreaming={false}
      />,
    )

    fireEvent.change(screen.getByLabelText('Message'), {
      target: { value: 'Hello' },
    })

    fireEvent.click(
      screen.getByRole('button', { name: 'Send' }),
    )

    expect(onSend).toHaveBeenCalledWith('Hello')
  })
})
