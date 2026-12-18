import { useEffect, useState } from 'react'
import { getAudit } from '../api'
import { t, useLang } from '../i18n.js'

const ACTION_KEYS = {
  login: 'admin.act.login',
  logout: 'admin.act.logout',
  logout_all: 'admin.act.logoutAll',
  session_clear: 'admin.act.clear',
  session_export: 'admin.act.export',
  user_disable: 'admin.act.disable',
  user_reset_password: 'admin.act.resetPwd',
}

export default function AuditPage() {
  const [lang] = useLang()
  const [items, setItems] = useState([])
  const [actor, setActor] = useState('')
  const [action, setAction] = useState('')
  const [message, setMessage] = useState('')

  const load = () => {
    const params = []
    if (actor) params.push(`actor=${encodeURIComponent(actor)}`)
    if (action) params.push(`action=${encodeURIComponent(action)}`)
    params.push('limit=200')
    getAudit(`?${params.join('&')}`)
      .then((d) => setItems(d.items || []))
      .catch((e) => setMessage(e.message))
  }

  useEffect(() => { load() }, [])

  return (
    <section className="card">
      <div className="page-actions">
        <input
          className="filter"
          placeholder={t('admin.filterActor')}
          value={actor}
          onChange={(e) => setActor(e.target.value)}
        />
        <select className="filter" value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">{t('admin.allActions')}</option>
          {Object.entries(ACTION_KEYS).map(([k, key]) => (
            <option key={k} value={k}>{t(key)}</option>
          ))}
        </select>
        <button type="button" onClick={load}>{t('admin.query')}</button>
      </div>

      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr>
              <th>{t('admin.time')}</th>
              <th>{t('admin.actor')}</th>
              <th>{t('admin.action')}</th>
              <th>{t('admin.target')}</th>
              <th>{t('admin.result')}</th>
            </tr>
          </thead>
          <tbody>
            {items.map((row) => (
              <tr key={row.id}>
                <td>{new Date(row.ts).toLocaleString(lang === 'en' ? 'en-GB' : 'zh-CN')}</td>
                <td>{row.actor || '—'}</td>
                <td>{ACTION_KEYS[row.action] ? t(ACTION_KEYS[row.action]) : row.action}</td>
                <td>{row.target || '—'}</td>
                <td>{row.result}</td>
              </tr>
            ))}
            {items.length === 0 && <tr><td colSpan={5} className="hint">{t('admin.noRecords')}</td></tr>}
          </tbody>
        </table>
      </div>
      {message && <p className="hint">{message}</p>}
      <p className="hint">{t('admin.auditHint')}</p>
    </section>
  )
}
