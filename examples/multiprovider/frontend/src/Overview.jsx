import React from 'react'
import { ArrowRight } from 'lucide-react'
import { group, date, sum, usd, offset } from './demo'

function Stat({ label, value, hint }) {
  return (
    <section className="stat">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{hint}</small>
    </section>
  )
}

function Chart({ days, bars = false }) {
  const values = days.map((d) => (bars ? d.errors : d.cents / 100))
  const top = Math.max(1, Math.ceil(Math.max(...values) / 4)) * 4
  const y = (n) => 154 - (n * 144) / top
  const step = 600 / days.length
  const x = (i) => (i + 0.5) * step
  const line = values.map((v, i) => x(i) + ',' + y(v)).join(' ')
  return (
    <section>
      <div className="heading">
        <h2>{bars ? 'MCP errors' : 'Cost trend'}</h2>
        <small>{bars ? 'failed calls per day' : 'daily spend, USD'}</small>
      </div>
      <div className="graph">
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} style={{ top: y((i * top) / 4) }}>
            {bars ? '' : '$'}
            {(i * top) / 4}
          </span>
        ))}
        <svg viewBox="0 0 600 158" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="shade" x2="0" y2="1">
              <stop stopColor="var(--cyan)" stopOpacity=".32" />
              <stop offset="1" stopColor="var(--cyan)" stopOpacity=".02" />
            </linearGradient>
          </defs>
          {[0, 1, 2, 3, 4].map((i) => (
            <path key={i} stroke="var(--border)" d={'M0 ' + y((i * top) / 4) + 'h600'} />
          ))}
          {bars ? (
            values.map((v, i) => (
              <rect
                key={i}
                fill="var(--red)"
                rx="3"
                x={x(i) - step * 0.27}
                width={step * 0.54}
                y={y(v)}
                height={154 - y(v)}
              />
            ))
          ) : (
            <>
              <polygon
                points={x(0) + ',154 ' + line + ' ' + x(days.length - 1) + ',154'}
                fill="url(#shade)"
              />
              <polyline
                points={line}
                stroke="var(--cyan)"
                strokeWidth="2"
                strokeLinejoin="round"
                fill="none"
                vectorEffect="non-scaling-stroke"
              />
            </>
          )}
        </svg>
        {days.map((d, i) => (
          <div
            key={d.day}
            className="point"
            style={{ left: x(i) / 6 + '%', width: 100 / days.length + '%' }}
          >
            {!bars && days.length <= 14 && <i style={{ top: y(values[i]) }} />}
            <time>{i % Math.ceil(days.length / 7) === 0 && date(d.day)}</time>
            <b>
              {date(d.day)} · {bars ? values[i] : usd(d.cents)}
            </b>
          </div>
        ))}
      </div>
    </section>
  )
}

function Ranking({ rows, skills = false }) {
  const field = skills ? 'runs' : 'cents'
  const items = group(rows, skills ? 'skill' : 'model').sort((a, b) => b[field] - a[field])
  return (
    <section>
      <div className="heading">
        <h2>{skills ? 'Top skills' : 'Top models'}</h2>
        <a href={skills ? '#skills' : '#usage'}>
          {skills ? 'All skills' : 'View usage'} <ArrowRight size={12} />
        </a>
      </div>
      {items.map((item, i) => (
        <div className="rank" key={item.name}>
          <small>{i + 1}</small>
          <code>{item.name}</code>
          <div className="track">
            <div
              style={{
                width: (100 * item[field]) / (items[0][field] || 1) + '%',
                background: 'var(--c' + ((i % 4) + 1) + ')',
              }}
            />
          </div>
          <span>{skills ? item.runs + ' runs' : usd(item.cents)}</span>
        </div>
      ))}
    </section>
  )
}

export default function Overview({ rows, data, filters }) {
  const { count, known, tokens } = data.total
  const calls = sum(rows, 'calls')
  const errors = sum(rows, 'errors')
  const end = filters.end || rows.at(-1).started_at.slice(0, 10)
  const start = filters.start || rows[0].started_at.slice(0, 10)
  const days = []
  // Only show the window covered by the fictional dataset.
  for (
    let day = start < '2026-01-01' ? '2026-01-01' : start;
    day <= end && day <= '2026-01-07';
    day = offset(day, 1)
  ) {
    const dayRows = rows.filter((row) => row.started_at.startsWith(day))
    days.push({ day, cents: sum(dayRows, 'cents'), errors: sum(dayRows, 'errors') })
  }
  return (
    <>
      <div className="tiles primary">
        <Stat
          label="Active users"
          value={group(rows, 'user').length}
          hint={data.providers.length + ' active providers'}
        />
        <Stat label="Total sessions" value={count} hint={data.days.length + ' active days'} />
        <Stat label="Total cost" value={usd(sum(rows, 'cents'))} hint="Simulated spend · USD" />
      </div>
      <div className="tiles">
        <Stat
          label="Input tokens"
          value={tokens ?? '—'}
          hint={
            known === 0 ? 'Unavailable' : known === count ? 'Full coverage' : 'Partial coverage'
          }
        />
        <Stat label="Token coverage" value={known + ' / ' + count} hint="Sessions reporting" />
        <Stat
          label="Skill runs"
          value={sum(rows, 'runs')}
          hint={group(rows, 'skill').length + ' skills'}
        />
        <Stat label="Repositories" value={group(rows, 'repo').length} hint="With activity" />
        <Stat label="MCP calls" value={calls} hint={group(rows, 'server').length + ' servers'} />
        <Stat
          label="MCP error rate"
          value={calls ? ((100 * errors) / calls).toFixed(1) + '%' : '—'}
          hint={errors + ' failed calls'}
        />
      </div>
      {days.length > 0 && (
        <div className="charts">
          <Chart days={days} />
          <Chart days={days} bars />
        </div>
      )}
      <div className="lists">
        <Ranking rows={rows} />
        <Ranking rows={rows} skills />
      </div>
    </>
  )
}
