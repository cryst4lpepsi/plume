// The daily live forecast, published by .github/workflows/live.yml to the repository's `live` branch.
// Read at run time, so a new forecast shows without rebuilding the app.
import { useEffect, useState } from 'react'

export const LIVE_URL = import.meta.env.VITE_LIVE_URL ?? 'https://raw.githubusercontent.com/cryst4lpepsi/plume/live/latest.json'

type Num = number | null
export interface LiveRegion {
  tag: string; commit: string; ids: number[]
  p10: Num[][]; p50: Num[][]; p90: Num[][]   // [station][24]
  recent: Num[][]                            // [station][48] readings before the issue, cleaned as in training
  observed_last: Num[]                       // last reading in the 48 h before issue (what persistence holds)
}
export interface Score { n: number[]; mae: Num[]; persistence: Num[]; coverage: Num }
export interface ScoreEntry { final: boolean; scored: string; regions: Partial<Record<'europe' | 'asia' | 'india', Score>> }
export interface Live {
  issue: string; generated: string; weather: string
  coverage: Record<'europe' | 'asia', { stations: number; with_reading_48h: number; by_source: Record<string, [number, number]> }>
  regions: Record<'europe' | 'asia', LiveRegion>
  scores: Record<string, ScoreEntry>       // by issue time, oldest first
}

type State = { live: Live | null; error: string | null }
let cache: Promise<Live> | null = null

export function useLive(): State {
  const [s, set] = useState<State>({ live: null, error: null })
  useEffect(() => {
    let on = true
    cache ??= fetch(LIVE_URL, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json() as Promise<Live> })
    cache.then((live) => on && set({ live, error: null }), (e) => { cache = null; if (on) set({ live: null, error: String(e.message ?? e) }) })
    return () => { on = false }
  }, [])
  return s
}

/** Mean over the horizons that have a value, weighted by the number of scored hours at each. */
export function meanOver(values: Num[], n: number[]): number {
  let s = 0, k = 0
  values.forEach((v, h) => { if (v != null && n[h]) { s += v * n[h]; k += n[h] } })
  return k ? s / k : NaN
}
