import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'

import { HoldingsCard } from '../components/HoldingsList'
import '../index.css'
import { CurrencyProvider } from '../lib/currency'
import { LAYOUT_KINDS, LAYOUT_RULE_CHECKS, layoutHoldings, layoutKindsKey } from './holdingRows'

// Development only: the entry of `/layout-check.html` (not part of the build). It draws the real
// holdings card with synthetic rows inside the app's page gutter, so `npm run check:screens` can
// measure in a real browser what jsdom cannot: that rows with short and with nine-digit amounts
// are the same height and that no line is wider than its row. Nothing here asks the backend: the
// rule checks and the kinds are put straight into the query cache.
const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } })
client.setQueryData(['rules', 'check'], LAYOUT_RULE_CHECKS)
client.setQueryData(layoutKindsKey(), LAYOUT_KINDS)

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={client}>
    <CurrencyProvider>
      <MemoryRouter>
        <main className="mx-auto max-w-2xl px-4 py-5 lg:max-w-6xl">
          <p className="pb-3 text-[13px] text-muted">화면 점검용 견본입니다 · 합성 데이터 · 개발 전용</p>
          <HoldingsCard holdings={layoutHoldings()} />
        </main>
      </MemoryRouter>
    </CurrencyProvider>
  </QueryClientProvider>,
)
