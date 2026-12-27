// Illustrative details for the six demo sessions only. No pricing or live telemetry.
const details = {
  'claude-1': ['Alex Kim', 'web-app', '/review', 14, 215, 'GitHub', 31, 1],
  'codex-1': ['Sam Rivera', 'api', '/debug', 11, 306, 'Postgres', 18, 0],
  'cursor-1': ['Maya Chen', 'web-app', '/review', 8, 126, 'Browser', 14, 2],
  'claude-2': ['Sam Rivera', 'api', '/test', 9, 117, 'Postgres', 24, 0],
  'codex-2': ['Alex Kim', 'cli', '/refactor', 6, 86, 'GitHub', 13, 0],
  'cursor-2': ['Jamie Park', 'cli', '/debug', 10, 348, 'Docs', 47, 1],
}

export function sample(row) {
  const [user, repo, skill, runs, cents, server, calls, errors] = details[row.id] ?? []
  return { ...row, user, repo, skill, runs, cents, server, calls, errors }
}

export const sum = (rows, field) => rows.reduce((n, row) => n + (row[field] ?? 0), 0)
export const usd = (cents) => '$' + (cents / 100).toFixed(2)
export const date = (value) =>
  new Date(value).toLocaleDateString('en-US', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
  })
export function group(rows, key) {
  const groups = new Map()
  for (const row of rows) {
    const name = row[key] ?? 'Unknown'
    if (!groups.has(name)) groups.set(name, [])
    groups.get(name).push(row)
  }
  return [...groups].map(([name, items]) => ({
    name,
    count: items.length,
    cents: sum(items, 'cents'),
    runs: sum(items, 'runs'),
    calls: sum(items, 'calls'),
    errors: sum(items, 'errors'),
  }))
}

export const lastDay = '2026-01-07'
export function offset(day, delta) {
  const d = new Date(day)
  d.setUTCDate(d.getUTCDate() + delta)
  return d.toISOString().slice(0, 10)
}
