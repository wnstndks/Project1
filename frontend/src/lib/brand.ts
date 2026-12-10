/**
 * The app's name and how it is drawn (decided 2026-12-03). Read aloud it is "Know Money"
 * (`NAV_TEXT.brand`), in Korean 노머니. Drawn, KNOW is always the heavy word and money the light
 * one, so the name never reads as "no money" (an app without money). The one Korean line is
 * `NAV_TEXT.tagline`; the English line goes with it in index.html and the web manifest.
 */
export const BRAND = {
  /** The heavy word of the wordmark, in the brand colour. */
  strong: 'KNOW',
  /** The light word of the wordmark, in ink. */
  rest: 'money',
  nameKo: '노머니',
  taglineEn: 'No money yet? Know money first.',
} as const
