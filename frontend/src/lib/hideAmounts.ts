import { useSyncExternalStore } from 'react'

/**
 * "금액 숨기기": whether the reader hid their amounts, so someone beside them on the train cannot
 * read them. One choice for this browser, kept under the app's key style; `components/Amount.tsx`
 * draws a figure or the mask by it. Today the home hero uses it; wrapping another figure in
 * `<Amount>` is all it takes to hide that one too.
 *
 * Read synchronously while rendering (no effect), so a hidden amount is never drawn for a moment
 * first. Storage may refuse (private window, blocked): then the choice lasts for this visit only.
 */
export const HIDE_AMOUNTS_STORAGE = 'asset-manager.hideAmounts'

/** What a screen reader hears in place of a hidden figure; the eye sees the dots of `Amount`. */
export const AMOUNT_HIDDEN_KO = '금액 숨김'

/** The choice while storage refuses to keep it; null = storage has it. */
let unsaved: boolean | null = null
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((l) => l())

function read(): boolean {
  if (unsaved !== null) return unsaved
  try {
    return localStorage.getItem(HIDE_AMOUNTS_STORAGE) === '1'
  } catch {
    return false
  }
}

export function setHideAmounts(hidden: boolean): void {
  try {
    localStorage.setItem(HIDE_AMOUNTS_STORAGE, hidden ? '1' : '0')
    unsaved = null
  } catch {
    unsaved = hidden
  }
  notify()
}

/** Another tab changed the choice (or cleared the storage, `key` null): follow it. */
function onStorage(e: StorageEvent) {
  if (e.key !== null && e.key !== HIDE_AMOUNTS_STORAGE) return
  unsaved = null
  notify()
}

function subscribe(listener: () => void): () => void {
  if (listeners.size === 0) window.addEventListener('storage', onStorage)
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) window.removeEventListener('storage', onStorage)
  }
}

export function useHideAmounts(): boolean {
  return useSyncExternalStore(subscribe, read, read)
}
