import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode, type ComponentType } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router-dom'

import { createQueryClient } from './api/queryClient'
import { Layout } from './App'
import { Muted } from './components/ui'
import './index.css'
import { LOGIN_PATH } from './lib/auth'
import { CurrencyProvider } from './lib/currency'
import { ThemeProvider } from './lib/theme'

// Pages are split so each chart library (recharts, lightweight-charts) loads only where used.
const page = (load: () => Promise<{ Component: ComponentType }>) => ({ lazy: load })
const dashboard = page(() => import('./pages/Dashboard').then((m) => ({ Component: m.Dashboard })))
const transactions = page(() =>
  import('./pages/Transactions').then((m) => ({ Component: m.Transactions })),
)
const importPage = page(() => import('./pages/Import').then((m) => ({ Component: m.Import })))
const projection = page(() =>
  import('./pages/Projection').then((m) => ({ Component: m.Projection })),
)
const assetDetail = page(() =>
  import('./pages/AssetDetail').then((m) => ({ Component: m.AssetDetail })),
)
const compare = page(() => import('./pages/Compare').then((m) => ({ Component: m.Compare })))
const review = page(() => import('./pages/Review').then((m) => ({ Component: m.Review })))
const pretrade = page(() => import('./pages/Pretrade').then((m) => ({ Component: m.Pretrade })))
const learn = page(() => import('./pages/Learn').then((m) => ({ Component: m.Learn })))
const lesson = page(() => import('./pages/Lesson').then((m) => ({ Component: m.Lesson })))
const glossary = page(() => import('./pages/Glossary').then((m) => ({ Component: m.Glossary })))
const menu = page(() => import('./pages/Menu').then((m) => ({ Component: m.Menu })))
const portfolio = page(() => import('./pages/Portfolio').then((m) => ({ Component: m.Portfolio })))
const myStandard = page(() => import('./pages/MyStandard').then((m) => ({ Component: m.MyStandard })))

const login = page(() => import('./pages/Login').then((m) => ({ Component: m.Login })))

const queryClient = createQueryClient()

const router = createBrowserRouter([
  // Outside the layout: the login page is all there is to see without a session.
  { path: LOGIN_PATH, ...login },
  {
    element: <Layout />,
    children: [
      { path: '/', ...dashboard },
      { path: '/compare', ...compare },
      // The rule form and the coach's policy form are "내 기준" now (plan N, principle 4); the
      // coach's month review is `/review`. An old link lands on the one place to change limits.
      { path: '/rules', element: <Navigate to="/my-standard" replace /> },
      { path: '/coach', element: <Navigate to="/my-standard" replace /> },
      { path: '/review', ...review },
      { path: '/pretrade', ...pretrade },
      { path: '/learn', ...learn },
      // Before the lesson route for the reader; the router ranks a static segment first anyway.
      { path: '/learn/terms', ...glossary },
      { path: '/learn/:lessonId', ...lesson },
      { path: '/transactions', ...transactions },
      { path: '/import', ...importPage },
      { path: '/projection', ...projection },
      { path: '/assets/:symbol', ...assetDetail },
      { path: '/portfolio', ...portfolio },
      // "내 투자 한눈에" folded into home (plan N): an old link lands there.
      { path: '/welcome', element: <Navigate to="/" replace /> },
      { path: '/my-standard', ...myStandard },
      { path: '/menu', ...menu },
      { path: '*', element: <Muted>페이지를 찾을 수 없습니다.</Muted> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <CurrencyProvider>
        <ThemeProvider>
          <RouterProvider router={router} />
        </ThemeProvider>
      </CurrencyProvider>
    </QueryClientProvider>
  </StrictMode>,
)
