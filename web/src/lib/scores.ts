// Test-period scores for each region view, from the third run (results/run3.json), whose model the replay
// shows. India is the Indian stations of the Asia model, scored on their own. Winter figures are the
// separate winter test (models trained on data to August 2025).
import run3 from '@results/run3.json'
import type { RegionView } from './store'

export type Scores = Record<string, { mae: number[]; rmse: number[]; skill: number[]; mae_sd?: number[] }>
export type ScoreKey = 'europe' | 'asia' | 'india'

type Slice = { stations: number; test: Scores; winter: Scores | null }
const R3 = run3 as unknown as Record<'europe' | 'asia', { test: Scores; winter: Scores | null; slices: Record<string, Slice> }> & { commit: string }
const INDIA = R3.asia.slices.india

export const COMMIT = R3.commit
export const INDIA_STATIONS = INDIA.stations
export const SCORE_NAME: Record<ScoreKey, string> = { europe: 'Europe', asia: 'Asia', india: 'India' }

export const testScores = (k: ScoreKey): Scores => (k === 'india' ? INDIA.test : R3[k].test)
export const winterScores = (k: ScoreKey): Scores | null => (k === 'india' ? INDIA.winter : R3[k].winter)

/** The score sets a region view reports: one per region, or both regions for 'both'. */
export const scoreKeys = (view: RegionView): ScoreKey[] => (view === 'both' ? ['europe', 'asia'] : [view])
