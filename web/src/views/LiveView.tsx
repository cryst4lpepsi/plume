import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { scaleLinear } from 'd3-scale'
import { area, line } from 'd3-shape'
import { useData } from '../App'
import { type RegionKey } from '../lib/data'
import { LIVE_URL, meanOver, useLive, type Live, type ScoreEntry } from '../lib/live'
import { bandText, fmt } from '../lib/pm'
import { HorizonChart } from '../charts/HorizonChart'
import { LensNav, Segmented } from '../ui/bits'
import { setState } from '../lib/store'
import { Wordmark } from '../ui/Loader'

/* The daily live forecast and how the earlier ones have scored. Station names come from the replay data,
   matched by station id; numbers come from latest.json on the live branch. */
type View = 'europe' | 'asia' | 'india'
const VIEWS: { value: View; label: string }[] = [{ value: 'europe', label: 'Europe' }, { value: 'asia', label: 'Asia' }, { value: 'india', label: 'India' }]
const NAME: Record<View, string> = { europe: 'Europe', asia: 'Asia', india: 'India' }
const SHOW = 15
const SHOW_ROWS = 28                    // a week of 6-hourly issues
const n0 = (v: number) => v.toLocaleString('en-GB')
const DAY = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
const LONG = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
const HOUR = (d: Date) => `${String(d.getUTCHours()).padStart(2, '0')}:00`
const mean = (xs: (number | null)[]) => { let s = 0, k = 0; for (const x of xs) if (x != null) { s += x; k++ } return k ? s / k : NaN }

interface CityLive { name: string; iso: string; pop: number; now: number; p10: number[]; p50: number[]; p90: number[]; recent: number[]; peak: number; peakAt: number }

/** City = mean of its stations, as in the Terminal. */
function cityRows(live: Live, region: RegionKey, ds: ReturnType<typeof useData>, india: boolean): CityLive[] {
  const L = live.regions[region], d = ds[region]
  const col = new Map(L.ids.map((id, j) => [id, j]))
  const out: CityLive[] = []
  d.cities.forEach((c) => {
    if (india && c.iso !== 'IN') return
    const js = c.stations.map((s) => col.get(d.stations[s].id)).filter((j): j is number => j != null)
    if (!js.length) return
    const at = (a: (number | null)[][], h: number) => mean(js.map((j) => a[j][h]))
    const p50 = Array.from({ length: 24 }, (_, h) => at(L.p50, h))
    if (!p50.every(Number.isFinite)) return
    const peakAt = p50.indexOf(Math.max(...p50))
    out.push({ name: c.name, iso: c.iso, pop: c.stations.length, now: mean(js.map((j) => L.observed_last[j])),
      p10: Array.from({ length: 24 }, (_, h) => at(L.p10, h)), p50, p90: Array.from({ length: 24 }, (_, h) => at(L.p90, h)),
      recent: Array.from({ length: 48 }, (_, h) => at(L.recent, h)), peak: p50[peakAt], peakAt })
  })
  return out.sort((a, b) => b.peak - a.peak)
}

/** Last 48 h measured, then the 24 h forecast band and median. */
function Trace({ c }: { c: CityLive }) {
  const w = 176, h = 34
  const vals = [...c.recent, ...c.p90].filter(Number.isFinite)
  const x = scaleLinear().domain([-47, 24]).range([1, w - 1])
  const y = scaleLinear().domain([0, Math.max(15, ...vals) * 1.05]).range([h - 2, 2])
  const past = line<number>().defined(Number.isFinite).x((_, i) => x(i - 47)).y((v) => y(v))(c.recent)
  const band = area<number>().x((_, i) => x(i + 1)).y0((_, i) => y(c.p10[i])).y1((_, i) => y(c.p90[i]))(c.p50)
  const mid = line<number>().x((_, i) => x(i + 1)).y((v) => y(v))(c.p50)
  return (
    <svg width={w} height={h} className="trace" aria-hidden="true">
      <line x1={x(0)} x2={x(0)} y1={0} y2={h} className="t-now" />
      <path d={band ?? ''} className="t-band" />
      <path d={past ?? ''} className="t-obs" />
      <path d={mid ?? ''} className="t-p50" />
    </svg>
  )
}

/** Warnings of polluted hours, summed over the final scores where Plume, persistence and CAMS were all counted. */
function Warnings({ rows, view }: { rows: { s?: ScoreEntry['regions'][View] }[]; view: View }) {
  const MODELS = [['plume', 'Plume'], ['persistence', 'Persistence'], ['cams', 'CAMS']] as const
  const tot: Record<string, Record<string, [number, number, number]>> = {}
  let issues = 0
  for (const { s } of rows) {
    const ex = s?.exceed
    if (!ex || !Object.values(ex).every((m) => m.cams)) continue
    issues++
    for (const [th, m] of Object.entries(ex)) for (const [k] of MODELS) {
      const a = ((tot[th] ??= {})[k] ??= [0, 0, 0]); m[k].forEach((v, i) => { a[i] += v })
    }
  }
  const ths = Object.keys(tot).filter((th) => tot[th].plume[0] + tot[th].plume[1] > 0)
  if (!ths.length) return null
  const pc = (x: number, y: number) => (y ? `${Math.round((x / y) * 100)}%` : '–')
  return (
    <>
      <h3>Warnings of polluted hours</h3>
      <p>How often each forecast said an hour would be above a level when it was, and how often it said so when it was not, over {issues} final forecast{issues > 1 ? 's' : ''}. A good warning catches most events with few false alarms; the critical success index (hits over hits, misses and false alarms) weighs both.</p>
      <div className="table-wrap">
        <table className="mt">
          <caption><span>{NAME[view]}: hours above each level, µg/m³, all three forecasts on the same hours. Caught: share of the hours above the level that were forecast above it. False alarms: share of the forecasts above it that were wrong.</span></caption>
          <thead><tr><th scope="col">Above</th><th scope="col">Hours</th>{MODELS.map(([k, n]) => <th key={k} scope="col">{n}: caught · false · CSI</th>)}</tr></thead>
          <tbody>
            {ths.map((th) => {
              const csi = (k: string) => { const [h, m, f] = tot[th][k]; return h + m + f ? h / (h + m + f) : NaN }
              const best = Math.max(...MODELS.map(([k]) => csi(k)))
              return (
                <tr key={th}>
                  <th scope="row">{th}</th>
                  <td>{n0(tot[th].plume[0] + tot[th].plume[1])}</td>
                  {MODELS.map(([k]) => {
                    const [h, m, f] = tot[th][k]
                    return <td key={k} className={csi(k) === best ? 'best' : ''}>{pc(h, h + m)} · {pc(f, h + f)} · {Number.isFinite(csi(k)) ? csi(k).toFixed(2) : '–'}</td>
                  })}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}

function Scores({ scores, view }: { scores: [string, ScoreEntry][]; view: View }) {
  const rows = scores.map(([issue, e]) => ({ issue, e, s: e.regions[view] })).filter((r) => r.s && r.s.n.some((n) => n > 0)).reverse()
  if (!rows.length) return <p className="live-empty">No scores yet. A forecast is first scored 24 hours after it is issued, once the day it covers has been measured.</p>
  const fin = rows.filter((r) => r.e.final)
  type K = 'mae' | 'persistence' | 'cams'
  const pool = (k: K) => Array.from({ length: 24 }, (_, h) => {
    let s = 0, n = 0
    for (const r of fin) { const v = r.s![k]?.[h]; if (v != null && r.s!.n[h]) { s += v * r.s!.n[h]; n += r.s!.n[h] } }
    return n ? s / n : NaN
  })
  const pm = pool('mae'), pp = pool('persistence'), pc = pool('cams')
  const all = (k: K, among = fin) => { let s = 0, n = 0; for (const r of among) { const v = r.s![k] ? meanOver(r.s![k]!, r.s!.n) : NaN; const m = r.s!.n.reduce((a, b) => a + b, 0); if (Number.isFinite(v)) { s += v * m; n += m } } return n ? s / n : NaN }
  const a = all('mae'), b = all('persistence')
  const withCams = fin.filter((r) => r.s!.cams)            // CAMS is scored from 29 November 2026
  const c = all('cams', withCams), ac = all('mae', withCams)
  const pct = (x: number, y: number) => (x < y ? `${((1 - x / y) * 100).toFixed(0)}% lower` : `${((x / y - 1) * 100).toFixed(0)}% higher`)
  return (
    <>
      {fin.length > 0 && (
        <p>Over {fin.length} scored forecast{fin.length > 1 ? 's' : ''}, the live forecasts for {NAME[view]} missed by <strong>{a.toFixed(2)} µg/m³</strong> on average across the 24 hours, against {b.toFixed(2)} for persistence ({pct(a, b)}).
          {withCams.length > 0 && <> On the {withCams.length} with a CAMS forecast to compare, Plume missed by {ac.toFixed(2)} and CAMS by {c.toFixed(2)} ({pct(ac, c)} for Plume).</>}
          {fin.length < 56 && ' That is too few to read much into yet.'}</p>
      )}
      {fin.length >= 3 && (
        <figure className="wide">
          <HorizonChart label={`${NAME[view]}: live forecast error by horizon, all final scores`} yLabel="MAE, µg/m³" height={220}
            series={[{ name: 'Plume', values: pm, cls: 's-plume' }, { name: 'Persistence', values: pp, cls: 's-persistence', dash: '2 3' },
                     ...(pc.some(Number.isFinite) ? [{ name: 'CAMS', values: pc, cls: 's-cams', dash: '6 3' }] : [])]} />
          <figcaption>Mean absolute error of the median forecast by hours ahead, pooled over every final score.</figcaption>
        </figure>
      )}
      <Warnings rows={fin} view={view} />
      <h3>Each forecast</h3>
      <div className="table-wrap">
        <table className="mt">
          <caption><span>{NAME[view]}: each issued forecast against what was then measured. Mean absolute error over the 24 hours, µg/m³; CAMS is the newest CAMS run published by the time Plume’s forecast was made, scored from 29 November 2026. A score is provisional for a day while late readings arrive. The last week of issues is listed; the summary and the chart use every final score.</span></caption>
          <thead><tr><th scope="col">Issued</th><th scope="col">Hours scored</th><th scope="col">Plume</th><th scope="col">Persistence</th><th scope="col">CAMS</th><th scope="col">Skill</th><th scope="col">Inside P10–P90</th></tr></thead>
          <tbody>
            {rows.slice(0, SHOW_ROWS).map(({ issue, e, s }) => {
              const m = meanOver(s!.mae, s!.n), p = meanOver(s!.persistence, s!.n), cm = s!.cams ? meanOver(s!.cams, s!.n) : NaN
              return (
                <tr key={issue} className={e.final ? '' : 'prov'}>
                  <th scope="row">{DAY.format(new Date(issue))} {HOUR(new Date(issue))}{!e.final && <small> provisional</small>}</th>
                  <td>{n0(s!.n.reduce((x, y) => x + y, 0))}</td>
                  <td className={m < p && !(cm <= m) ? 'best' : ''}>{m.toFixed(2)}</td>
                  <td>{p.toFixed(2)}</td>
                  <td className={cm < m ? 'best' : ''}>{Number.isFinite(cm) ? cm.toFixed(2) : '–'}</td>
                  <td>{`${m <= p ? '+' : '−'}${Math.abs((1 - m / p) * 100).toFixed(0)}%`}</td>
                  <td>{s!.coverage == null ? '–' : `${(s!.coverage * 100).toFixed(0)}%`}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}

export default function LiveView() {
  const ds = useData()
  const { live, error } = useLive()
  const [view, setView] = useState<View>('europe')
  const [all, setAll] = useState(false)
  const region: RegionKey = view === 'europe' ? 'europe' : 'asia'
  const cities = useMemo(() => (live ? cityRows(live, region, ds, view === 'india') : []), [live, region, ds, view])
  const issue = live ? new Date(live.issue) : null
  const cov = live?.coverage[region]
  return (
    <div className="methods live">
      <header className="m-top"><Link to="/" className="m-mark"><Wordmark /></Link><LensNav /></header>
      <article>
        <header className="m-head">
          <h1>Today’s forecast</h1>
          {issue ? (
            <p className="standfirst">PM2.5 for the 24 hours from {LONG.format(issue)}, {HOUR(issue)} UTC, forecast from the latest readings by the released models. A new one appears every 6 hours.</p>
          ) : (
            <p className="standfirst">PM2.5 for the next 24 hours, forecast every 6 hours from the latest readings by the released models.</p>
          )}
          {live && cov && (
            <p className="m-meta">Readings from {n0(live.coverage.europe.with_reading_48h + live.coverage.asia.with_reading_48h)} of {n0(live.coverage.europe.stations + live.coverage.asia.stations)} stations in the 48 hours before issue; a station without one is forecast from its neighbours. Weather from {live.weather}, not the ERA5 reanalysis the models were trained on, which arrives five days late; on 14 test days that swap raised the error by under 0.5%. Generated {live.generated.replace('T', ' ').replace('Z', ' UTC')}. <a href={LIVE_URL}>The data</a>.</p>
          )}
        </header>
        {error && <p className="live-empty" role="alert">The live forecast could not be loaded ({error}). The replay on the other pages is unaffected.</p>}
        {!live && !error && <p className="live-empty" aria-live="polite">Loading the latest forecast…</p>}
        {live && (
          <>
            <div className="live-controls">
              <Segmented label="Region" value={view} options={VIEWS} onChange={(v) => { setView(v); setAll(false) }} />
              {live.globe && <Link to="/" className="live-more live-globe" onClick={() => setState({ source: 'live', region: view })}>See it on the globe</Link>}
            </div>
            <section>
              <h2>Next 24 hours</h2>
              <p>Cities ordered by their forecast peak. The trace shows the last 48 hours as measured, then the median forecast inside its P10 to P90 band; the vertical line is the issue time.</p>
              <div className="table-wrap">
                <table className="mt live-table">
                  <caption><span>{NAME[view]}: forecast PM2.5 in µg/m³, the mean of each city’s stations. {n0(cities.length)} cities.</span></caption>
                  <thead><tr><th scope="col">City</th><th scope="col">At issue</th><th scope="col">+6 h</th><th scope="col">+12 h</th><th scope="col">+24 h</th><th scope="col">Peak</th><th scope="col"><span className="sr-only">Trace</span></th></tr></thead>
                  <tbody>
                    {(all ? cities : cities.slice(0, SHOW)).map((c) => (
                      <tr key={c.name + c.iso}>
                        <th scope="row">{c.name} <small>{c.iso}</small></th>
                        <td>{Number.isFinite(c.now) ? fmt(c.now, 1) : '–'}</td>
                        {[5, 11, 23].map((h) => <td key={h} style={{ color: bandText(c.p50[h]) }}>{fmt(c.p50[h], 1)}</td>)}
                        <td><span style={{ color: bandText(c.peak) }}>{fmt(c.peak, 1)}</span> <small>{HOUR(new Date(issue!.getTime() + (c.peakAt + 1) * 3600e3))}</small></td>
                        <td className="trace-cell"><Trace c={c} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {cities.length > SHOW && <button type="button" className="live-more" onClick={() => setAll(!all)}>{all ? `Show the top ${SHOW}` : `Show all ${n0(cities.length)} cities`}</button>}
            </section>
            <section>
              <h2>How the live forecasts have done</h2>
              <p>Each run compares the forecasts issued 24 and 48 hours earlier with what was measured, on the hours that were really measured at stations with a reading before the issue. Persistence, the last reading held for 24 hours, is scored on the same hours. These are the same rules as the test period on the Methods page.</p>
              <Scores scores={Object.entries(live.scores)} view={view} />
              {live.bias && (
                <>
                  <h3>Bias correction</h3>
                  <p>Some stations are forecast consistently too high or too low. Each final score teaches every station its own average miss, and a corrected forecast, shifted by it, is issued and scored alongside. It is shown here only if, over at least {live.bias.needed} final forecasts, it beats the uncorrected one by {Math.round(live.bias.min_gain * 100)}% in both Europe and Asia.{' '}
                    {live.bias.published ? <strong>It has, so the forecasts on this page are corrected.</strong>
                      : <>So far {live.bias.finals} of {live.bias.needed} final forecasts are in{(['europe', 'asia'] as const).filter((r) => live.bias!.pooled[r].plume != null).map((r) => `; ${r === 'europe' ? 'Europe' : 'Asia'}: ${live.bias!.pooled[r].corrected!.toFixed(2)} corrected against ${live.bias!.pooled[r].plume!.toFixed(2)}`).join('')}. The forecasts shown are uncorrected.</>}</p>
                </>
              )}
            </section>
          </>
        )}
      </article>
    </div>
  )
}
