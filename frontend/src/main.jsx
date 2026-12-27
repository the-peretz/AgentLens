import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { metrics } from './metrics'
import './style.css'

const providers = { claude: 'Claude Code', codex: 'Codex', cursor: 'Cursor' }
const defaults = { provider: '', start: '', end: '' }
const number = value => value == null ? 'Unavailable' : value.toLocaleString('en-US')
const date = value => new Date(value).toLocaleDateString('en-US', {
  timeZone: 'UTC', day: 'numeric', month: 'short',
})

function Header() {
  return <header><div className="wrap">
    <strong className="brand">
      <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
        <rect width="36" height="36" rx="11" fill="#163d34" />
        <path d="M6 18Q18 -1 30 18Q18 37 6 18Z" fill="#bbfa99" />
        <circle cx="18" cy="18" r="6" fill="#163d34"/>
        <circle cx="20" cy="16" r="2" fill="white"/>
      </svg>AgentLens
    </strong>
    <div className="switch" role="group" aria-label="Workspace">
      <button aria-pressed="true" disabled>Demo</button>
      <button disabled>Personal</button>
      <button disabled>Team</button>
    </div>
    <span className="badge">Synthetic data</span>
  </div></header>
}

function Trend({ days }) {
  const max = Math.max(...days.map(day => day.count))
  return <section>
    <h2>Daily sessions <small>UTC</small></h2>
    <div className="chart">
      {days.map(day => <div className="column" key={day.key}>
        <strong>{day.count}</strong>
        <div className="bar" style={{ height: day.count / max * 120 }} />
        <time dateTime={day.key}>{date(day.key)}</time>
      </div>)}
    </div>
  </section>
}

function Provider({ id }) {
  return <span className={'provider ' + id}>{providers[id]}</span>
}

function Breakdown({ data }) {
  const [group, setGroup] = useState('providers')
  return <section>
    <div className="heading">
      <h2>Usage</h2>
      <div className="switch" role="group" aria-label="Group usage by">
        {['providers', 'models'].map(key => <button key={key} aria-pressed={group === key}
          onClick={() => setGroup(key)}>{key === 'providers' ? 'Provider' : 'Model'}</button>)}
      </div>
    </div>
    <table>
      <thead><tr><th>{group === 'providers' ? 'Provider' : 'Model'}</th><th>Sessions</th><th>Input tokens</th></tr></thead>
      <tbody>{data[group].map(row => <tr key={row.key}>
        <th scope="row">{group === 'providers' ? <Provider id={row.key} /> : row.key}</th>
        <td>{row.count}</td>
        <td>{number(row.tokens)}{row.known > 0 && row.known < row.count && ' (partial)'}</td>
      </tr>)}</tbody>
    </table>
  </section>
}

function History({ rows }) {
  const dialog = useRef(null)
  const [selected, select] = useState(null)
  return <section>
    <h2>Session history</h2>
    <div className="scroll">
      <table className="history">
        <thead><tr><th>Session</th><th>Provider</th><th>Model</th><th>Started (UTC)</th><th>Input tokens</th><th /></tr></thead>
        <tbody>{rows.toReversed().map(row =>
          <tr key={row.provider + '/' + row.id} onClick={() => {
            select(row)
            dialog.current.showModal()
          }}>
            <th scope="row"><button aria-haspopup="dialog">{row.id}</button></th>
            <td><Provider id={row.provider} /></td>
            <td>{row.model ?? 'Unknown'}</td>
            <td>{date(row.started_at)}, {row.started_at.slice(11, 19)}</td>
            <td>{number(row.input_tokens)}</td><td aria-hidden="true">›</td>
          </tr>)}</tbody>
      </table>
    </div>
    <dialog ref={dialog} aria-labelledby="detail">
      <div className="heading"><span className="badge">Synthetic data</span>
        <button onClick={() => dialog.current.close()}>Close ×</button>
      </div>
      {selected && <>
        <h2 id="detail">Session {selected.id}</h2>
        <dl>
          <dt>Provider</dt><dd><Provider id={selected.provider} /></dd>
          <dt>Model</dt><dd>{selected.model ?? 'Unknown'}</dd>
          <dt>Started (UTC)</dt><dd>{selected.started_at.replace('T', ' ').replace('Z', '')}</dd>
          <dt>Input tokens</dt><dd>{number(selected.input_tokens)}</dd>
        </dl>
      </>}
    </dialog>
  </section>
}

function Dashboard({ rows }) {
  const data = metrics(rows)
  const { count, known, tokens } = data.total
  return <>
    <section className="summary">
      <div><span>Sessions</span><strong>{count}</strong></div>
      <div><span>Known input tokens</span><strong>{number(tokens)}</strong></div>
      <div><span>Token coverage</span><strong>{known} of {count}</strong>
        {known > 0 && known < count && <span className="partial">Partial</span>}
      </div>
    </section>
    <div className="panels"><Trend days={data.days} /><Breakdown data={data} /></div>
    <History rows={rows} />
  </>
}

function App() {
  const [filters, change] = useState(defaults)
  const [result, setResult] = useState(null)
  const invalid = filters.start && filters.end && filters.start > filters.end
  useEffect(() => {
    if (invalid) return
    const request = new AbortController()
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value)
    fetch('/api/sessions?' + query, { signal: request.signal })
      .then(response => {
        if (!response.ok) throw new Error()
        return response.json()
      })
      .then(({ sessions }) => {
        if (!Array.isArray(sessions)) throw new Error()
        if (!request.signal.aborted) setResult({ filters, rows: sessions })
      })
      .catch(() => {
        if (!request.signal.aborted) setResult({ filters, failed: true })
      })
    return () => request.abort()
  }, [filters, invalid])

  function field(name) {
    return { value: filters[name], onChange: event => change({ ...filters, [name]: event.target.value }) }
  }

  return <>
    <Header />
    <main className="wrap">
      <div className="controls">
        <h1>Usage overview</h1>
        <label>Provider<select {...field('provider')}>
          <option value="">All providers</option>
          {Object.entries(providers).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
        <label>From (UTC)<input type="date" {...field('start')} /></label>
        <label>To (UTC)<input type="date" {...field('end')} /></label>
        <button onClick={() => change(defaults)}>Clear filters</button>
      </div>
      {invalid ? <section role="alert">Choose an end date on or after the start date.</section>
        : result?.filters !== filters ? <section role="status">Loading sessions…</section>
        : result.failed ? <section role="alert">Couldn’t load sessions. <button onClick={() => change({ ...filters })}>Retry</button></section>
        : !result.rows.length ? <section role="status">No sessions match these filters.</section>
        : <Dashboard rows={result.rows} />}
    </main>
  </>
}

createRoot(document.getElementById('root')).render(<App />)
