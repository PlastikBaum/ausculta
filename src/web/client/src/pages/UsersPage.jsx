import { useEffect, useState } from 'react'
import { createUser, disableUser, listUsers, resetUserPassword } from '../api'
import { t, useLang } from '../i18n.js'

const ROLE_KEYS = {
  admin: 'admin.roleAdmin',
  clinician: 'admin.roleClinician',
  pharmacist: 'admin.rolePharmacist',
  researcher: 'admin.roleResearcher',
}

export default function UsersPage({ confirm }) {
  const [lang] = useLang()
  const [items, setItems] = useState([])
  const [keyword, setKeyword] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [form, setForm] = useState({ employee_no: '', name: '', role: 'clinician', password: '' })
  const [message, setMessage] = useState('')
  const [newPassword, setNewPassword] = useState('')

  const load = () => listUsers().then((d) => setItems(d.items || [])).catch((e) => setMessage(e.message))
  useEffect(() => { load() }, [])

  const submit = async (event) => {
    event.preventDefault()
    setMessage('')
    try {
      await createUser(form)
      setMessage(`${form.employee_no} ✓`)
      setForm({ employee_no: '', name: '', role: 'clinician', password: '' })
      load()
    } catch (err) {
      setMessage(err.message)
    }
  }

  const toggle = async (user) => {
    const next = !user.disabled
    if (next) {
      const ok = await confirm({
        title: t('admin.disable'),
        message: `${user.name} (${user.employee_no})`,
        confirmText: t('admin.disable'),
        danger: true,
      })
      if (!ok) return
    }
    await disableUser(user.id, next).catch(() => {})
    load()
  }

  const reset = async (user) => {
    const ok = await confirm({
      title: t('admin.resetPwd'),
      message: `${user.name} (${user.employee_no})`,
      confirmText: t('admin.resetPwd'),
    })
    if (!ok) return
    const res = await resetUserPassword(user.id).catch(() => null)
    if (res) {
      setNewPassword(`${user.employee_no} · ${t('admin.pwdReset')}: ${res.password}`)
      load()
    }
  }

  const filtered = items.filter((u) => (
    (!roleFilter || u.role === roleFilter)
    && (!keyword || u.employee_no.includes(keyword) || u.name.includes(keyword))
  ))

  return (
    <>
      <section className="card">
        <div className="page-actions">
          <input
            className="filter"
            placeholder={t('admin.search')}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <select className="filter" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}>
            <option value="">{t('admin.allRoles')}</option>
            <option value="clinician">{t('admin.roleClinician')}</option>
            <option value="pharmacist">{t('admin.rolePharmacist')}</option>
            <option value="researcher">{t('admin.roleResearcher')}</option>
            <option value="admin">{t('admin.roleAdmin')}</option>
          </select>
        </div>

        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>{t('admin.staffId')}</th>
                <th>{t('admin.staffName')}</th>
                <th>{t('admin.role')}</th>
                <th>{t('admin.status')}</th>
                <th>{t('admin.actions')}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((u) => (
                <tr key={u.id}>
                  <td>{u.employee_no}</td>
                  <td>{u.name}</td>
                  <td>{ROLE_KEYS[u.role] ? t(ROLE_KEYS[u.role]) : u.role}</td>
                  <td>
                    {u.disabled ? t('admin.stDisabled') : u.must_change ? t('admin.stPending') : t('admin.stNormal')}
                  </td>
                  <td className="row-actions">
                    <button type="button" className="link-btn" onClick={() => reset(u)}>{t('admin.resetPwd')}</button>
                    <button type="button" className="link-btn" onClick={() => toggle(u)}>
                      {u.disabled ? t('admin.enable') : t('admin.disable')}
                    </button>
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && <tr><td colSpan={5} className="hint">{t('admin.noMatch')}</td></tr>}
            </tbody>
          </table>
        </div>
        {newPassword && <p className="hint">{newPassword}</p>}
      </section>

      <section className="card">
        <h2>{t('admin.createAccount')}</h2>
        <form className="inline-form" onSubmit={submit}>
          <label>{t('admin.staffId')}
            <input value={form.employee_no} onChange={(e) => setForm({ ...form, employee_no: e.target.value })} />
          </label>
          <label>{t('admin.staffName')}
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </label>
          <label>{t('admin.role')}
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="clinician">{t('admin.roleClinician')}</option>
              <option value="pharmacist">{t('admin.rolePharmacist')}</option>
              <option value="researcher">{t('admin.roleResearcher')}</option>
              <option value="admin">{t('admin.roleAdmin')}</option>
            </select>
          </label>
          <label>{t('admin.initialPwd')}
            <input value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </label>
          <button type="submit" className="primary" disabled={!form.employee_no || form.password.length < 8}>
            {t('admin.create')}
          </button>
        </form>
        {message && <p className="hint">{message}</p>}
      </section>
    </>
  )
}
