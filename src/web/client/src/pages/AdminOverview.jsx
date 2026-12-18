import { useEffect, useState } from 'react'
import { getTrend } from '../api'
import { getAudit, getDeidStats, getUsageStats, listUsers } from '../api'
import { t, useLang } from '../i18n.js'

const ROLE_KEYS = {
  clinician: 'admin.roleClinician',
  pharmacist: 'admin.rolePharmacist',
  researcher: 'admin.roleResearcher',
  admin: 'admin.roleAdmin',
}
const DEID_KEYS = [
  { key: 'name', labelKey: 'admin.name' },
  { key: 'admission_no', labelKey: 'admin.admissionNo' },
  { key: 'phone', labelKey: 'admin.phone' },
  { key: 'id_card', labelKey: 'admin.idCard' },
]
const ACTION_KEYS = {
  login: 'admin.act.login',
  logout: 'admin.act.logout',
  logout_all: 'admin.act.logoutAll',
  session_clear: 'admin.act.clear',
  session_export: 'admin.act.export',
  user_disable: 'admin.act.disable',
  user_reset_password: 'admin.act.resetPwd',
}

const fmt = (n) => (n >= 1000 ? n.toLocaleString('en-US') : String(n))

function AreaChart({ values, labels, color = '#4d9de0' }) {
  const W = 460
  const H = 150
  const padL = 46
  const padB = 22
  const padT = 8
  const innerW = W - padL - 10
  const innerH = H - padT - padB
  const max = Math.max(1, ...values)
  const niceMax = Math.ceil(max / 3) * 3

  const pts = values.map((v, i) => {
    const x = padL + (values.length <= 1 ? 0 : (i / (values.length - 1)) * innerW)
    const y = padT + innerH - (v / niceMax) * innerH
    return [x, y]
  })
  const line = pts.map(([x, y], k) => `${k === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const area = `${line} L${padL + innerW},${padT + innerH} L${padL},${padT + innerH} Z`
  const ticks = [0, niceMax / 3, (niceMax / 3) * 2, niceMax]
  const xTicks = [0, Math.floor(values.length / 2), values.length - 1].filter(
    (v, k, arr) => v >= 0 && arr.indexOf(v) === k,
  )

  return (
    <svg className="ds-chart" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
      {ticks.map((tick) => {
        const y = padT + innerH - (tick / niceMax) * innerH
        return (
          <g key={tick}>
            <line x1={padL} y1={y} x2={padL + innerW} y2={y} stroke="#e7e7ea" strokeWidth="1" />
            <text x={padL - 8} y={y + 3} textAnchor="end" fontSize="9" fill="#9a9aa2">
              {tick >= 1000 ? `${Math.round(tick / 1000)}k` : Math.round(tick)}
            </text>
          </g>
        )
      })}
      <path d={area} fill={color} fillOpacity="0.16" />
      <path d={line} fill="none" stroke={color} strokeWidth="1.6" />
      {xTicks.map((idx) => (
        <text
          key={idx}
          x={pts[idx]?.[0] ?? padL}
          y={H - 6}
          textAnchor={idx === 0 ? 'start' : idx === values.length - 1 ? 'end' : 'middle'}
          fontSize="9"
          fill="#9a9aa2"
        >
          {labels[idx]?.slice(5)}
        </text>
      ))}
    </svg>
  )
}

export default function AdminOverview() {
  const [lang] = useLang()
  const [users, setUsers] = useState([])
  const [audit, setAudit] = useState([])
  const [deid, setDeid] = useState({ types: {}, deid_calls: 0, asks: 0 })
  const [usage, setUsage] = useState({ models: [] })
  const [trend, setTrend] = useState([])

  useEffect(() => {
    getTrend(7).then((d) => setTrend(d.days || [])).catch(() => setTrend([]))
  }, [])

  useEffect(() => {
    listUsers().then((d) => setUsers(d.items || [])).catch(() => {})
    getAudit('?limit=10').then((d) => setAudit(d.items || [])).catch(() => {})
    getDeidStats().then(setDeid).catch(() => {})
    getUsageStats().then(setUsage).catch(() => {})
  }, [])

  const byRole = (role) => users.filter((u) => u.role === role).length
  const pending = users.filter((u) => u.must_change && !u.disabled).length
  const disabled = users.filter((u) => u.disabled).length
  const models = usage.models || []
  const deidRate = deid.asks ? Math.round(((deid.deid_calls || 0) / deid.asks) * 100) : 0

  return (
    <>
      <div className="stat-grid">
        <div className="stat-card"><div className="stat-value">{users.length}</div><div className="stat-label">{t('admin.accounts')}</div></div>
        <div className="stat-card"><div className="stat-value">{byRole('clinician')}</div><div className="stat-label">{t('admin.doctors')}</div></div>
        <div className="stat-card">
          <div className="stat-value">{byRole('pharmacist') + byRole('researcher')}</div>
          <div className="stat-label">{t('admin.pharmResearch')}</div>
        </div>
        <div className="stat-card"><div className="stat-value">{pending}</div><div className="stat-label">{t('admin.pendingPwd')}</div></div>
        <div className="stat-card alert"><div className="stat-value">{disabled}</div><div className="stat-label">{t('admin.disabled')}</div></div>
      </div>

      <h2 className="section-title">{t('admin.trend')}</h2>
      <div className="trend-chart">
        {trend.map((d) => {
          const max = Math.max(...trend.map((x) => x.asks), 1)
          const h = Math.round((d.asks / max) * 72)
          return (
            <div key={d.date} className="trend-col" title={`${d.date}：${d.asks} 次提问 / ${d.logins} 次登录`}>
              <div className="trend-bar" style={{ height: `${Math.max(h, 2)}px` }} />
              <span className="trend-date">{String(d.date).slice(5)}</span>
            </div>
          )
        })}
        {trend.length === 0 && <p className="hint">{t('admin.noTrend')}</p>}
      </div>

      <h2 className="section-title">{t('admin.usage')}</h2>
      {models.length === 0 && <section className="ds-card"><p className="hint">{t('admin.deidNone')}</p></section>}
      {models.map((m) => (
        <div key={m.model} className="model-block">
          <div className="model-name">{m.model}</div>
          <div className="ds-grid">
            <section className="ds-card">
              <div className="ds-card-title">
                {t('admin.calls')} <span className="ds-card-value">{fmt(m.calls)}</span>
              </div>
              <AreaChart values={m.calls_series} labels={m.dates} color="#4d9de0" />
            </section>
            <section className="ds-card">
              <div className="ds-card-title">
                {t('admin.tokens')} <span className="ds-card-value">{fmt(m.tokens)}</span>
              </div>
              <AreaChart values={m.token_series} labels={m.dates} color="#7bb8e8" />
            </section>
          </div>
        </div>
      ))}

      <h2 className="section-title">{t('admin.deid')}</h2>
      <div className="ds-grid">
        <section className="ds-card">
          <div className="ds-card-title">
            {t('admin.deidTriggered')} <span className="ds-card-value">{deid.deid_calls || 0}</span>
            <span className="ds-card-sub">/ {deid.asks || 0} ({deidRate}%)</span>
          </div>
          <div className="bar-list">
            {DEID_KEYS.map(({ key, labelKey }) => {
              const count = deid.types?.[key] || 0
              const max = Math.max(1, ...Object.values(deid.types || {}))
              return (
                <div className="bar-row" key={key}>
                  <span className="bar-name">{t(labelKey)}</span>
                  <span className="bar-track"><span className="bar-fill warn" style={{ width: `${(count / max) * 100}%` }} /></span>
                  <span className="bar-value">{count}</span>
                </div>
              )
            })}
          </div>
        </section>
        <section className="ds-card">
          <div className="ds-card-title">{t('admin.roleDist')}</div>
          <div className="bar-list">
            {['clinician', 'pharmacist', 'researcher', 'admin'].map((role) => {
              const count = byRole(role)
              const pct = users.length ? Math.round((count / users.length) * 100) : 0
              return (
                <div className="bar-row" key={role}>
                  <span className="bar-name">{t(ROLE_KEYS[role])}</span>
                  <span className="bar-track"><span className="bar-fill" style={{ width: `${pct}%` }} /></span>
                  <span className="bar-value">{count}</span>
                </div>
              )
            })}
          </div>
        </section>
      </div>

      <h2 className="section-title">{t('admin.recentOps')}</h2>
      <section className="ds-card">
        <table className="data">
          <thead>
            <tr>
              <th>{t('admin.time')}</th>
              <th>{t('admin.actor')}</th>
              <th>{t('admin.action')}</th>
              <th>{t('admin.target')}</th>
            </tr>
          </thead>
          <tbody>
            {audit.map((row) => (
              <tr key={row.id}>
                <td>{new Date(row.ts).toLocaleString(lang === 'en' ? 'en-GB' : 'zh-CN')}</td>
                <td>{row.actor || '—'}</td>
                <td>{ACTION_KEYS[row.action] ? t(ACTION_KEYS[row.action]) : row.action}</td>
                <td>{row.target || '—'}</td>
              </tr>
            ))}
            {audit.length === 0 && <tr><td colSpan={4} className="hint">{t('admin.noRecords')}</td></tr>}
          </tbody>
        </table>
      </section>
    </>
  )
}
