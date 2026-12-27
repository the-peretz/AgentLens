function summarize(rows) {
  const reported = rows.filter(row => row.input_tokens != null)
  return {
    count: rows.length,
    known: reported.length,
    tokens: reported.length ? reported.reduce((sum, row) => sum + row.input_tokens, 0) : null,
  }
}

function group(rows, keyFor) {
  const groups = new Map()
  for (const row of rows) {
    const key = keyFor(row)
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(row)
  }
  return [...groups.keys()].sort().map(key => ({ key, ...summarize(groups.get(key)) }))
}

export function metrics(rows) {
  return {
    total: summarize(rows),
    days: group(rows, row => new Date(row.started_at).toISOString().slice(0, 10)),
    providers: group(rows, row => row.provider),
    models: group(rows, row => row.model ?? 'Unknown'),
  }
}
