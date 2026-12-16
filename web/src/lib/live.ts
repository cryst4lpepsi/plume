// The daily live forecast, published by .github/workflows/live.yml to the repository's `live` branch.
// Read at run time, so a new forecast shows without rebuilding the app.
import { useEffect, useState } from 'react'
import { REGIONS, build, type RegionData, type RegionKey } from './data'
import type { DataSet } from './derive'

export const LIVE_URL = import.meta.env.VITE_LIVE_URL ?? 'https://raw.githubusercontent.com/cryst4lpepsi/plume/live/latest.json'

type Num = number | null
export interface LiveRegion {
  tag: string; commit: string; ids: number[]
  p10: Num[][]; p50: Num[][]; p90: Num[][]   // [station][24]
  recent: Num[][]                            // [station][48] readings before the issue, cleaned as in training
  observed_last: Num[]                       // last reading in the 48 h before issue (what persistence holds)
}
export interface Score {
  n: number[]; mae: Num[]; persistence: Num[]; cams?: Num[]; coverage: Num   // cams: from 29 Nov 2026
  corrected?: Num[]                          // the bias-corrected median, from 16 Dec 2026
  exceed?: Record<string, Record<'plume' | 'persistence' | 'cams', [number, number, number]>>   // [hits, misses, false alarms] above each threshold, from 30 Nov 2026
}
export interface ScoreEntry { final: boolean; scored: string; regions: Partial<Record<'europe' | 'asia' | 'india', Score>> }
export interface Live {
  issue: string; generated: string; weather: string
  coverage: Record<'europe' | 'asia', { stations: number; with_reading_48h: number; by_source: Record<string, [number, number]> }>
  regions: Record<'europe' | 'asia', LiveRegion>
  scores: Record<string, ScoreEntry>       // by issue time, oldest first
  globe?: { t0: string; hours: number; originStart: number; originStep: number; origins: number; issued: boolean[] }
  bias?: { published: boolean; finals: number; needed: number; min_gain: number; since: string
           pooled: Record<'europe' | 'asia', { plume: number | null; corrected: number | null }> }
}

type State = { live: Live | null; error: string | null }
let cache: Promise<Live> | null = null
const fetchLive = () => (cache ??= fetch(LIVE_URL, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json() as Promise<Live> }).catch((e) => { cache = null; throw e }))

export function useLive(): State {
  const [s, set] = useState<State>({ live: null, error: null })
  useEffect(() => {
    let on = true
    fetchLive().then((live) => on && set({ live, error: null }), (e) => { if (on) set({ live: null, error: String(e.message ?? e) }) })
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

/** Today's window in the replay's shape, so every view can show it: the replay's stations, cities and graph,
 * with the live readings, wind, forecasts and edge weights. Baselines are not run live and stay empty. */
let liveSet: Promise<DataSet> | null = null
export function loadLiveSet(replay: DataSet): Promise<DataSet> {
  liveSet ??= (async () => {
    const live = await fetchLive()
    const g = live.globe
    if (!g) throw new Error('this forecast has no globe files yet')
    const dir = LIVE_URL.replace(/[^/]*$/, '') + 'globe/'
    const bin = (r: RegionKey, f: string) => fetch(dir + `${r}/${f}`, { cache: 'no-cache' }).then((x) => { if (!x.ok) throw new Error(`${f}: HTTP ${x.status}`); return x.arrayBuffer() })
    const out = {} as DataSet
    await Promise.all(REGIONS.map(async (r) => {
      const R = replay[r]
      if (live.regions[r].ids.some((id, j) => R.stations[j]?.id !== id)) throw new Error(`${r}: the live stations do not match the replay`)
      const [obs, wind, fc, att] = await Promise.all(['obs.f16', 'wind.i8', 'fc.f16', 'att.u8'].map((f) => bin(r, f)))
      const nan = (k: number) => new Uint16Array(k).fill(0x7e00).buffer       // float16 NaN
      const idx = { ...R, t0: g.t0, hours: g.hours, leadIn: g.originStart, originStart: g.originStart, originStep: g.originStep, origins: g.origins }
      const d: RegionData = build(idx, { obs, wind, fc, att, cams: nan(g.hours * R.n), lgb: nan(g.origins * R.n * R.horizons) })
      out[r] = { ...d, live: true }
    }))
    return out
  })().catch((e) => { liveSet = null; throw e })
  return liveSet
}

/** Final live scores pooled at hour-ahead index h (0-23) for a region, weighted by scored hours. */
export function pooledAt(scores: Record<string, ScoreEntry>, key: 'europe' | 'asia' | 'india', h: number) {
  let m = 0, p = 0, n = 0, issues = 0, cm = 0, cp = 0, cn = 0
  for (const e of Object.values(scores)) {
    const s = e.final ? e.regions[key] : undefined
    const k = s?.n[h] ?? 0
    if (!s || !k || s.mae[h] == null || s.persistence[h] == null) continue
    m += s.mae[h]! * k; p += s.persistence[h]! * k; n += k; issues++
    if (s.cams?.[h] != null) { cm += s.cams[h]! * k; cp += s.mae[h]! * k; cn += k }
  }
  // CAMS is compared on the forecasts that had a CAMS run, with Plume on exactly those
  return { plume: n ? m / n : NaN, persistence: n ? p / n : NaN, hours: n, issues,
           cams: cn ? cm / cn : NaN, plumeWithCams: cn ? cp / cn : NaN }
}
