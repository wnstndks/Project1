/// <reference types="node" />
import { cleanup, render, screen } from '@testing-library/react'
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'

import { CurrencyProvider } from '../lib/currency'
import { AttentionRow, Card, CARD_BLEED, CARD_PAD, CARD_PL, CARD_PR, CARD_PX, Disclosure, PnL } from './ui'

function renderIn(currency: 'KRW' | 'USD', ui: React.ReactElement) {
  localStorage.setItem('asset-manager.currency', currency)
  return render(<CurrencyProvider>{ui}</CurrencyProvider>)
}

describe('PnL', () => {
  // No vitest globals, so Testing Library cannot auto-unmount between tests.
  afterEach(() => {
    cleanup()
    localStorage.clear()
  })

  it('marks gains red with an up arrow and plus sign', () => {
    renderIn('USD', <PnL value={12.5} pct={3.2} />)
    const el = screen.getByText(/\+\$12\.50/)
    expect(el).toHaveClass('text-gain')
    expect(el).toHaveTextContent('▲+$12.50(+3.20%)')
  })

  it('marks losses blue with a down arrow and minus sign', () => {
    renderIn('USD', <PnL value={-4} />)
    const el = screen.getByText(/−\$4\.00/)
    expect(el).toHaveClass('text-loss')
    expect(el).toHaveTextContent('▼−$4.00')
  })

  it('rounds the percentage to the requested digits', () => {
    renderIn('USD', <PnL pctOnly value={0} pct={-8.14} digits={1} />)
    expect(screen.getByText(/−8\.1%/)).toHaveClass('text-loss')
    renderIn('USD', <PnL value={2} pct={2.345} digits={1} />)
    expect(screen.getByText(/\+\$2\.00/)).toHaveTextContent('▲+$2.00(+2.3%)')
  })

  it('formats in won by default', () => {
    render(
      <CurrencyProvider>
        <PnL value={-397_000} />
      </CurrencyProvider>,
    )
    expect(screen.getByText(/−397,000원/)).toHaveClass('text-loss')
  })

  it('uses a given formatter over the selected currency (chart tooltips)', () => {
    renderIn('KRW', <PnL value={2.5} pct={1.25} format={(v) => `$${v.toFixed(2)}`} />)
    expect(screen.getByText(/\+\$2\.50/)).toHaveTextContent('▲+$2.50(+1.25%)')
  })
})

describe('AttentionRow', () => {
  afterEach(cleanup)

  const renderRow = (props: Partial<React.ComponentProps<typeof AttentionRow>> = {}) =>
    render(
      <MemoryRouter>
        <AttentionRow
          to="/rules"
          icon={<svg data-testid="icon" />}
          name="매도 검토"
          caption="내가 정한 규칙의 점검 결과예요"
          count={2}
          unit="종목"
          {...props}
        />
      </MemoryRouter>,
    )

  it('is one link holding the name, the count with its unit and the caption', () => {
    renderRow()
    const link = screen.getByRole('link')
    expect(link).toHaveAttribute('href', '/rules')
    expect(link).toHaveTextContent('매도 검토')
    expect(link).toHaveTextContent('2종목')
    expect(link).toHaveTextContent('내가 정한 규칙의 점검 결과예요')
    // One link only, and nothing interactive nested in it.
    expect(link.querySelector('a, button')).toBeNull()
  })

  it('tints the badge and the count amber for a warning, and says what it is in words', () => {
    renderRow({ tone: 'warn' })
    expect(screen.getByTestId('icon').parentElement).toHaveClass('bg-warn-soft', 'text-warn')
    expect(screen.getByText('2')).toHaveClass('text-warn')
    // The name carries the meaning; the colour only echoes it.
    expect(screen.getByText('매도 검토')).toHaveClass('text-ink')
    // The caption is on the white card in an ink tone, never on the amber tint.
    expect(screen.getByText('내가 정한 규칙의 점검 결과예요').parentElement).toHaveClass('text-ink-2')
  })

  it('stays neutral by default, with no gain/loss colour in either tone', () => {
    const neutral = renderRow()
    expect(screen.getByTestId('icon').parentElement).toHaveClass('bg-fill', 'text-ink-2')
    expect(screen.getByText('2')).toHaveClass('text-ink')
    expect(neutral.container.querySelector('[class*="warn"]')).toBeNull()
    expect(neutral.container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="danger"]')).toBeNull()
    cleanup()
    const warn = renderRow({ tone: 'warn' })
    expect(warn.container.querySelector('[class*="text-gain"], [class*="text-loss"], [class*="danger"]')).toBeNull()
  })

  it('hides the icon from assistive tech and shows a second caption line for a figure', () => {
    renderRow({ note: '손절선까지 다 내리면 총자산의 4.2%를 더 잃어요' })
    expect(screen.getByTestId('icon').parentElement).toHaveAttribute('aria-hidden', 'true')
    expect(screen.getByText('손절선까지 다 내리면 총자산의 4.2%를 더 잃어요')).toBeInTheDocument()
  })

  it('takes a word in place of a count, without a unit', () => {
    renderRow({ count: '미설정', unit: undefined, name: '내 정책' })
    expect(screen.getByRole('link')).toHaveTextContent('내 정책미설정')
  })

  it('keeps every line of text at 13px or more', () => {
    const { container } = renderRow({ tone: 'warn', note: '둘째 줄' })
    // Every explicit font size in the row (SVG elements have no string className, hence getAttribute).
    const sizes = Array.from(container.querySelectorAll('*')).flatMap((el) =>
      Array.from((el.getAttribute('class') ?? '').matchAll(/text-\[(\d+)px\]/g), (m) => Number(m[1])),
    )
    expect(sizes.length).toBeGreaterThanOrEqual(4)
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(13)
    expect(container.querySelector('.text-xs')).toBeNull()
  })
})

describe('Card', () => {
  afterEach(cleanup)

  it('titles the card with an h2 and drops the actions under it on phones by default', () => {
    render(
      <Card title="자산 추이" actions={<button type="button">기간</button>}>
        본문
      </Card>,
    )
    expect(screen.getByRole('heading', { level: 2, name: '자산 추이' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '기간' }).parentElement).toHaveClass('basis-full')
  })

  it('keeps short actions on the title line when asked', () => {
    render(
      <Card title="보유 종목" actionsInline actions={<button type="button">정렬</button>}>
        본문
      </Card>,
    )
    expect(screen.getByRole('button', { name: '정렬' }).parentElement).not.toHaveClass('basis-full')
  })

  it('pads itself from the shared card padding, and so does the card form of a disclosure', () => {
    const { container } = render(
      <>
        <Card title="카드">본문</Card>
        <Disclosure card summary="접기">
          안쪽
        </Disclosure>
      </>,
    )
    expect(container.querySelector('section')).toHaveClass(CARD_PAD)
    expect(container.querySelector('summary')).toHaveClass(CARD_PAD)
    expect(container.querySelector('details > div')).toHaveClass(CARD_PX, 'card-pb')
    // No literal padding beside the helper that could drift from it.
    for (const el of container.querySelectorAll('section, summary, details > div')) {
      expect(el.className).not.toMatch(/(^|\s)(sm:)?p[xylrtb]?-\d/)
    }
  })
})

describe('reaching the edge of a card', () => {
  // A table inside a card that scrolls sideways has to span the card edge to edge. It must undo
  // exactly the card's padding, whatever that is: ISSUE-063 was `-mx-6` left behind when the
  // card went to 20px on phones, so five tables stuck 4px out of their cards.
  const src = resolve(process.cwd(), 'src')
  const sources = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const path = join(dir, entry.name)
      if (entry.isDirectory()) return sources(path)
      return /\.tsx$/.test(entry.name) && !/\.test\.tsx$/.test(entry.name) ? [path] : []
    })
  /** The lines of a file that are code, with their numbers: a comment may name a class it warns about. */
  const code = (file: string): [string, number][] =>
    readFileSync(file, 'utf8')
      .split('\n')
      .map((line, i): [string, number] => [line, i + 1])
      .filter(([line]) => !/^\s*(\/\/|\/?\*|\{\/\*)/.test(line))

  it('names the helpers after the classes index.css defines', () => {
    expect([CARD_PAD, CARD_BLEED, CARD_PX, CARD_PL, CARD_PR]).toEqual(['card-pad', 'card-bleed', 'card-px', 'card-pl', 'card-pr'])
    const css = readFileSync(join(src, 'index.css'), 'utf8')
    for (const name of [CARD_PAD, CARD_BLEED, CARD_PX, CARD_PL, CARD_PR, 'card-pb']) {
      expect(css, name).toMatch(new RegExp(`\\.${name}\\s*\\{[^}]*var\\(--card-pad\\)`))
    }
  })

  it('is never a hard-coded negative margin in any screen', () => {
    const files = sources(src)
    expect(files.length).toBeGreaterThan(40)
    // -mx-4 and up is a card's worth of margin; the small ones (-mx-3 on list rows, -mr-1 on a
    // link) pull a hover area out by a few pixels inside the card and are not a bleed.
    const literalBleed = /(?<![\w-])-m[xlr]-(?:[4-9]|\d{2,})(?![\w.])/
    const offenders = files.flatMap((file) =>
      code(file)
        .map(([line, n]) => (literalBleed.test(line) ? `${relative(src, file)}:${n}` : ''))
        .filter(Boolean),
    )
    expect(offenders).toEqual([])
    // The check itself sees what it is meant to see.
    expect(literalBleed.test('<div className="-mx-6 overflow-x-auto">')).toBe(true)
    expect(literalBleed.test('<div className="-mx-5 mt-2">')).toBe(true)
    expect(literalBleed.test('className="-mx-3 flex" and "-mr-1" and "-ml-2"')).toBe(false)
  })

  it('is used by the wide tables, with the card padding put back on their outer cells', () => {
    // In code, not in a comment (ui.tsx shows the pattern in its own doc comment).
    const using = sources(src).filter((file) => code(file).some(([line]) => /\$\{CARD_BLEED\}/.test(line)))
    // Rules (2 tables), coach (tile band, rebalance table), heatmap, import, corporate actions,
    // forecast scores, projection, transactions, the past-crash rows (plan M-B).
    expect(using.map((file) => relative(src, file).replace(/\\/g, '/')).sort()).toEqual([
      'components/CorporateActions.tsx',
      'components/CorrelationHeatmap.tsx',
      'components/ForecastPanel.tsx',
      'components/StressCard.tsx',
      'pages/Coach.tsx',
      'pages/Import.tsx',
      'pages/Projection.tsx',
      'pages/Rules.tsx',
      'pages/Transactions.tsx',
    ])
    for (const file of using) {
      // Whoever bleeds also re-pads with the same variable...
      expect(readFileSync(file, 'utf8'), file).toMatch(/\$\{CARD_P[XLR]\}/)
      // ...and never with a literal px-5 / px-6 on a table cell or on the bleeding box itself.
      const literalPad = code(file)
        .filter(([line]) => /<t[dh]\b|CARD_BLEED/.test(line) && /(?<![\w-])p[xlr]-[56](?![\w.])/.test(line))
        .map(([, n]) => `${relative(src, file)}:${n}`)
      expect(literalPad).toEqual([])
    }
  })
})
