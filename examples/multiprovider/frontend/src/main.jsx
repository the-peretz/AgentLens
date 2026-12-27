import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  DollarSign,
  GitBranch,
  LayoutGrid,
  Moon,
  Plug,
  RefreshCw,
  Sparkles,
  Sun,
  Terminal,
  Users,
} from 'lucide-react'
import '@fontsource-variable/geist'
import '@fontsource-variable/geist-mono'
import { metrics } from './metrics'
import { date, group, lastDay, offset, sample, usd } from './demo'
import Overview from './Overview'
import './style.css'

const pages = {
  overview: ['Overview', LayoutGrid],
  users: ['Users', Users, 'Activity', 'user'],
  sessions: ['Sessions', Terminal],
  usage: ['Usage', DollarSign, 'Cost'],
  skills: ['Skills', Sparkles, 'Insights', 'skill'],
  repos: ['Repos & Context', GitBranch, null, 'repo'],
  mcp: ['MCP Health', Plug, null, 'server'],
}
const providers = { claude: 'Claude Code', codex: 'Codex', cursor: 'Cursor' }
const defaults = { provider: '', start: offset(lastDay, -6), end: lastDay }
const number = (value) => (value == null ? 'Unavailable' : value.toLocaleString('en-US'))

function Sidebar({ page }) {
  const [mini, collapse] = useState(false)
  return (
    <nav className={mini ? 'mini' : ''} aria-label="Main">
      <div className="brand">
        <div className="logo">
          <LayoutGrid size={16} />
        </div>
        <div>
          AgentLens<small>AI ENABLEMENT</small>
        </div>
      </div>
      <div className="links">
        {Object.entries(pages).map(([id, [label, Icon, section]]) => (
          <React.Fragment key={id}>
            {section && <div className="category">{section}</div>}
            <a
              href={'#' + id}
              title={label}
              aria-label={label}
              aria-current={page === id ? 'page' : undefined}
            >
              <Icon size={16} />
              <span>{label}</span>
            </a>
          </React.Fragment>
        ))}
      </div>
      <footer>
        <span className="avatar">AL</span>
        <div>
          Demo workspace<small>Local · Synthetic data</small>
        </div>
        <button
          aria-label={mini ? 'Expand sidebar' : 'Collapse sidebar'}
          onClick={() => collapse(!mini)}
        >
          {mini ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
        </button>
      </footer>
    </nav>
  )
}

function Header({ page, filters, change }) {
  const [light, toggle] = useState(() => localStorage.getItem('theme') === 'light')
  useEffect(() => {
    document.documentElement.dataset.theme = light ? 'light' : 'dark'
    localStorage.setItem('theme', light ? 'light' : 'dark')
  }, [light])
  return (
    <header>
      <h1>{pages[page][0]}</h1>
      <span className="badge">Synthetic data</span>
      <div className="switch">
        {[7, 14, 30, 90].map((days) => {
          const start = offset(lastDay, 1 - days)
          return (
            <button
              key={days}
              aria-pressed={filters.start === start && filters.end === lastDay}
              title={'Last ' + days + ' days of demo history'}
              onClick={() => change({ ...filters, start, end: lastDay })}
            >
              {days}d
            </button>
          )
        })}
        <details>
          <summary aria-label="Choose dates">
            <Calendar size={14} />
          </summary>
          <div className="dates">
            {['start', 'end'].map((key) => (
              <label key={key}>
                {key === 'start' ? 'From' : 'To'} (UTC)
                <input
                  type="date"
                  value={filters[key]}
                  onChange={(e) => change({ ...filters, [key]: e.target.value })}
                />
              </label>
            ))}
          </div>
        </details>
      </div>
      <button className="icon" aria-label="Refresh data" onClick={() => change({ ...filters })}>
        <RefreshCw size={14} />
      </button>
      <button className="icon" aria-label="Toggle theme" onClick={() => toggle(!light)}>
        {light ? <Moon size={15} /> : <Sun size={15} />}
      </button>
      <span className="avatar">AL</span>
    </header>
  )
}

function Provider({ id }) {
  return <span className={'provider ' + id}>{providers[id]}</span>
}

function Breakdown({ data }) {
  const [group, setGroup] = useState('providers')
  return (
    <section>
      <div className="heading">
        <h2>Usage</h2>
        <div className="switch" role="group" aria-label="Group usage by">
          {['providers', 'models'].map((key) => (
            <button key={key} aria-pressed={group === key} onClick={() => setGroup(key)}>
              {key === 'providers' ? 'Provider' : 'Model'}
            </button>
          ))}
        </div>
      </div>
      <table>
        <thead>
          <tr>
            <th>{group === 'providers' ? 'Provider' : 'Model'}</th>
            <th>Sessions</th>
            <th>Input tokens</th>
          </tr>
        </thead>
        <tbody>
          {data[group].map((row) => (
            <tr key={row.key}>
              <th scope="row">{group === 'providers' ? <Provider id={row.key} /> : row.key}</th>
              <td>{row.count}</td>
              <td>
                {number(row.tokens)}
                {row.known > 0 && row.known < row.count && ' (partial)'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function History({ rows }) {
  const dialog = useRef(null)
  const [selected, select] = useState(null)
  return (
    <section>
      <h2>Session history</h2>
      <div className="scroll">
        <table className="history">
          <thead>
            <tr>
              <th>Session</th>
              <th>Provider</th>
              <th>Model</th>
              <th>Started (UTC)</th>
              <th>Input tokens</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.toReversed().map((row) => (
              <tr
                key={row.provider + '/' + row.id}
                onClick={() => {
                  select(row)
                  dialog.current.showModal()
                }}
              >
                <th scope="row">
                  <button aria-haspopup="dialog">{row.id}</button>
                </th>
                <td>
                  <Provider id={row.provider} />
                </td>
                <td>{row.model ?? 'Unknown'}</td>
                <td>
                  {date(row.started_at)}, {row.started_at.slice(11, 19)}
                </td>
                <td>{number(row.input_tokens)}</td>
                <td aria-hidden="true">›</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dialog ref={dialog} aria-labelledby="detail">
        <div className="heading">
          <span className="badge">Synthetic data</span>
          <button onClick={() => dialog.current.close()}>Close ×</button>
        </div>
        {selected && (
          <>
            <h2 id="detail">Session {selected.id}</h2>
            <dl>
              <dt>Provider</dt>
              <dd>
                <Provider id={selected.provider} />
              </dd>
              <dt>User</dt>
              <dd>{selected.user}</dd>
              <dt>Repository</dt>
              <dd>{selected.repo}</dd>
              <dt>Skill</dt>
              <dd>{selected.skill}</dd>
              <dt>MCP server</dt>
              <dd>{selected.server}</dd>
              <dt>Model</dt>
              <dd>{selected.model ?? 'Unknown'}</dd>
              <dt>Started (UTC)</dt>
              <dd>{selected.started_at.replace('T', ' ').replace('Z', '')}</dd>
              <dt>Input tokens</dt>
              <dd>{number(selected.input_tokens)}</dd>
            </dl>
          </>
        )}
      </dialog>
    </section>
  )
}

function Summary({ rows, page }) {
  const [title, , , field] = pages[page]
  const mcp = page === 'mcp'
  return (
    <section>
      <div className="heading">
        <h2>{title}</h2>
        <small>{mcp ? 'Simulated calls · No live connection' : 'Synthetic activity'}</small>
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>{field}</th>
              <th>Sessions</th>
              {mcp ? (
                <>
                  <th>Calls</th>
                  <th>Failures</th>
                  <th>Success rate</th>
                </>
              ) : (
                <>
                  <th>Skill runs</th>
                  <th>Cost</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {group(rows, field).map((item) => (
              <tr key={item.name}>
                <th>{item.name}</th>
                <td>{item.count}</td>
                {mcp ? (
                  <>
                    <td>{item.calls}</td>
                    <td>{item.errors}</td>
                    <td>
                      {item.calls ? ((1 - item.errors / item.calls) * 100).toFixed(1) + '%' : '—'}
                    </td>
                  </>
                ) : (
                  <>
                    <td>{item.runs}</td>
                    <td>{usd(item.cents)}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Dashboard({ rows, filters, page }) {
  const data = metrics(rows)
  return (
    <>
      {page === 'overview' && <Overview rows={rows} data={data} filters={filters} />}
      {pages[page][3] && <Summary rows={rows} page={page} />}
      {page === 'sessions' && (
        <section>
          <h2>Daily sessions · UTC</h2>
          {data.days.map((day) => (
            <div className="rank" key={day.key}>
              <span />
              <time>{date(day.key)}</time>
              <div className="track">
                <div
                  style={{
                    width: (100 * day.count) / Math.max(...data.days.map((d) => d.count)) + '%',
                    background: 'var(--cyan)',
                  }}
                />
              </div>
              <span>{day.count}</span>
            </div>
          ))}
        </section>
      )}
      {page === 'usage' && <Breakdown data={data} />}
      <History rows={rows} />
    </>
  )
}

function currentPage() {
  const key = location.hash.slice(1)
  return Object.hasOwn(pages, key) ? key : 'overview'
}

function App() {
  const [page, setPage] = useState(currentPage)
  useEffect(() => {
    const navigate = () => {
      setPage(currentPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  const [filters, change] = useState(defaults)
  const [result, setResult] = useState(null)
  const invalid = filters.start && filters.end && filters.start > filters.end
  useEffect(() => {
    if (invalid) return
    const request = new AbortController()
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value)
    fetch('/api/sessions?' + query, { signal: request.signal })
      .then((response) => {
        if (!response.ok) throw new Error()
        return response.json()
      })
      .then(({ sessions }) => {
        if (!Array.isArray(sessions)) throw new Error()
        if (!request.signal.aborted) setResult({ filters, rows: sessions.map(sample) })
      })
      .catch(() => {
        if (!request.signal.aborted) setResult({ filters, failed: true })
      })
    return () => request.abort()
  }, [filters, invalid])

  return (
    <div className="shell">
      <Sidebar page={page} />
      <div className="workspace">
        <Header page={page} filters={filters} change={change} />
        <main>
          <div className="controls">
            <select aria-label="Workspace" defaultValue="Demo">
              <option>Demo</option>
              <option disabled>Personal</option>
              <option disabled>Team</option>
            </select>
            <small>
              {filters.start || 'First session'} – {filters.end || 'Last session'} UTC
            </small>
            <select
              aria-label="Provider"
              value={filters.provider}
              onChange={(e) => change({ ...filters, provider: e.target.value })}
            >
              <option value="">All providers</option>
              {Object.entries(providers).map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
            <button onClick={() => change(defaults)}>Reset</button>
          </div>
          {invalid ? (
            <section role="alert">Choose an end date on or after the start date.</section>
          ) : result?.filters !== filters ? (
            <section role="status">Loading sessions…</section>
          ) : result.failed ? (
            <section role="alert">
              Couldn’t load sessions. <button onClick={() => change({ ...filters })}>Retry</button>
            </section>
          ) : !result.rows.length ? (
            <section role="status">No sessions match these filters.</section>
          ) : (
            <Dashboard rows={result.rows} filters={filters} page={page} />
          )}
        </main>
      </div>
    </div>
  )
}

createRoot(document.getElementById('root')).render(<App />)
