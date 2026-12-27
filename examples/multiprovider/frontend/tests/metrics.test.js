import test from 'node:test'
import assert from 'node:assert/strict'
import { metrics } from '../src/metrics.js'

const rows = [
  ['claude', 'ember', '04T23:59:59', 100],
  ['codex', 'orbit', '05T00:00:00', 200],
  ['cursor', 'birch', '05T14:45:00', null],
  ['claude', 'ember', '06T08:30:00', 100],
  ['codex', 'orbit', '06T11:00:00', 200],
  ['cursor', 'birch', '07T16:00:00', null],
].map(([provider, model, date, input_tokens]) => ({
  provider, model, started_at: '2026-01-' + date + 'Z', input_tokens,
}))

test('counts only reported tokens and identifies partial coverage', () => {
  assert.deepEqual(metrics(rows).total, { count: 6, known: 4, tokens: 600 })
})

test('groups by UTC start day, provider and model', () => {
  const { days, providers, models } = metrics(rows.toReversed())
  assert.deepEqual(days.map(d => [d.key, d.count, d.tokens]), [
    ['2026-01-04', 1, 100], ['2026-01-05', 2, 200],
    ['2026-01-06', 2, 300], ['2026-01-07', 1, null],
  ])
  assert.deepEqual(providers.map(p => [p.key, p.count, p.tokens]), [
    ['claude', 2, 200], ['codex', 2, 400], ['cursor', 2, null],
  ])
  assert.deepEqual(models.map(m => [m.key, m.tokens]), [
    ['birch', null], ['ember', 200], ['orbit', 400],
  ])
})

test('distinguishes unavailable, reported zero and empty results', () => {
  assert.deepEqual(metrics([rows[2]]).total, { count: 1, known: 0, tokens: null })
  assert.equal(metrics([{ ...rows[2], input_tokens: 0 }]).total.tokens, 0)
  assert.deepEqual(metrics([]), {
    total: { count: 0, known: 0, tokens: null }, days: [], providers: [], models: [],
  })
})
