import { useEffect, useState } from 'react'
import Icon from '../Icon.jsx'
import { t, useLang } from '../i18n.js'
import AdminOverview from './AdminOverview.jsx'
import UsersPage from './UsersPage.jsx'
import AuditPage from './AuditPage.jsx'

const ROLE_KEYS = { admin: 'admin.roleAdmin', clinician: 'admin.roleClinician', pharmacist: 'admin.rolePharmacist', researcher: 'admin.roleResearcher' }

const SECTIONS = [
  { id: 'overview', labelKey: 'shell.overview', icon: 'chart' },
  { id: 'users', labelKey: 'shell.users', icon: 'users' },
  { id: 'audit', labelKey: 'shell.audit', icon: 'file' },
]

export default function AdminShell({ user, section, onSection, onBack, confirm }) {
  const [lang] = useLang()
  const active = SECTIONS.some((s) => s.id === section) ? section : 'overview'

  useEffect(() => {
    if (!SECTIONS.some((s) => s.id === section)) onSection('overview')
  }, [section])

  return (
    <div className="admin-shell">
      <aside className="admin-nav">
        <button type="button" className="back-chat" onClick={onBack}>
          <Icon name="chat" size={14} />
          <span>{t('shell.back')}</span>
        </button>
        <div className="shell-group">{t('shell.adminGroup')}</div>
        {SECTIONS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`shell-nav-item${active === item.id ? ' on' : ''}`}
            onClick={() => onSection(item.id)}
          >
            <Icon name={item.icon} size={15} />
            <span>{t(item.labelKey)}</span>
          </button>
        ))}
        <div className="shell-user">
          <span className="shell-user-name">{user.name}</span>
          <span className="shell-user-role">{ROLE_KEYS[user.role] ? t(ROLE_KEYS[user.role]) : user.role}</span>
        </div>
      </aside>

      <main className="admin-body">
        <h1 className="shell-title">{t(SECTIONS.find((s) => s.id === active)?.labelKey)}</h1>
        {active === 'overview' && <AdminOverview />}
        {active === 'users' && <UsersPage confirm={confirm} />}
        {active === 'audit' && <AuditPage />}
      </main>
    </div>
  )
}
