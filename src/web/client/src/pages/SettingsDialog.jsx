import { useEffect, useState } from 'react'
import { changePassword, clearSessions, exportSessions, logoutAll, getDevices } from '../api'
import Icon from '../Icon.jsx'
import { setLang, t, useLang } from '../i18n.js'
import { applyDensity, applyFontSize, applyTheme } from '../theme'

const ROLE_KEYS = {
  admin: 'settings.roleAdmin',
  clinician: 'settings.roleClinician',
  pharmacist: 'settings.rolePharmacist',
  researcher: 'settings.roleResearcher',
}

const ALL_SECTIONS = [
  { id: 'general', labelKey: 'settings.general', icon: 'sliders', auth: false },
  { id: 'account', labelKey: 'settings.account', icon: 'user', auth: true },
  { id: 'security', labelKey: 'settings.security', icon: 'key', auth: true },
  { id: 'data', labelKey: 'settings.data', icon: 'database', auth: false },
  { id: 'about', labelKey: 'settings.about', icon: 'info', auth: false },
]

export default function SettingsDialog({ user, sessions, onClose, confirm, onRefresh, onLogout, onModelChange, onMaxTokensChange }) {
  const sections = user ? ALL_SECTIONS : ALL_SECTIONS.filter((s) => !s.auth)
  const [section, setSection] = useState('general')
  const [lang] = useLang()
  const [oldPwd, setOldPwd] = useState('')
  const [newPwd, setNewPwd] = useState('')
  const [density, setDensity] = useState(() => localStorage.getItem('qa.density') || 'comfortable')
  const [theme, setTheme] = useState(() => localStorage.getItem('qa.theme') || 'system')
  const [defaultModel, setDefaultModel] = useState(() => localStorage.getItem('qa.model') || 'deepseek-flash')
  const [devices, setDevices] = useState([])
  const [fontSize, setFontSize] = useState(() => localStorage.getItem('qa.font') || '14')
  const [maxTokens, setMaxTokens] = useState(() => localStorage.getItem('qa.maxTokens') || '2000')
  const [message, setMessage] = useState('')

  const turns = sessions.reduce((sum, s) => sum + (s.turn_count || 0), 0)
  const roleText = user ? (ROLE_KEYS[user.role] ? t(ROLE_KEYS[user.role]) : user.role) : ''

  useEffect(() => {
    if (!user) return
    getDevices().then((d) => setDevices(d.items || [])).catch(() => setDevices([]))
  }, [user])

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const savePrefs = (nextDensity, nextFont) => {
    if (nextDensity) {
      localStorage.setItem('qa.density', nextDensity)
      applyDensity(nextDensity)
    }
    if (nextFont) {
      localStorage.setItem('qa.font', nextFont)
      applyFontSize(nextFont)
    }
  }

  const doExport = async () => {
    try {
      const data = await exportSessions()
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `sessions-${new Date().toISOString().slice(0, 10)}.json`
      link.click()
      URL.revokeObjectURL(url)
      setMessage(t('settings.exported'))
    } catch (err) {
      setMessage(err.message)
    }
  }

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="settings-dialog" onClick={(e) => e.stopPropagation()}>
        <aside className="settings-nav">
          <div className="settings-brand">
            <svg width="26" height="26" viewBox="0 0 32 32" fill="none" aria-hidden="true">
              <rect x="1" y="1" width="30" height="30" rx="9" fill="var(--brand)" />
              <path d="M7 17h4l2.5-5 3 10 2.5-5h6" stroke="#fff" strokeWidth="1.9"
                    strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <div>
              <div className="settings-brand-name">{t('app.name')}</div>
              <div className="settings-brand-sub">{t('settings.title')}</div>
            </div>
          </div>

          {sections.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`settings-nav-item${section === item.id ? ' on' : ''}`}
              onClick={() => { setSection(item.id); setMessage('') }}
            >
              <Icon name={item.icon} size={15} />
              <span>{t(item.labelKey)}</span>
            </button>
          ))}

          <button type="button" className="settings-nav-item close" onClick={onClose}>
            {t('settings.close')}
          </button>
        </aside>

        <div className="settings-body">
          {section === 'general' && (
            <section>
              <h2>{t('settings.general')}</h2>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.language')}</div>
                  <div className="setting-desc">{t('settings.languageDesc')}</div>
                </div>
                <select value={lang} onChange={(e) => setLang(e.target.value)}>
                  <option value="zh">简体中文</option>
                  <option value="en">English</option>
                </select>
              </div>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.defaultModel')}</div>
                  <div className="setting-desc">{t('settings.defaultModelDesc')}</div>
                </div>
                <select
                  value={defaultModel}
                  onChange={(e) => {
                    setDefaultModel(e.target.value)
                    localStorage.setItem('qa.model', e.target.value)
                    onModelChange?.(e.target.value)
                  }}
                >
                  <option value="deepseek-flash">{t('model.flash')}</option>
                  <option value="deepseek-v4-pro">{t('model.pro')}</option>
                </select>
              </div>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.maxTokens')}</div>
                  <div className="setting-desc">{t('settings.maxTokensDesc')}</div>
                </div>
                <select
                  value={maxTokens}
                  onChange={(e) => {
                    setMaxTokens(e.target.value)
                    localStorage.setItem('qa.maxTokens', e.target.value)
                    onMaxTokensChange?.(Number(e.target.value))
                  }}
                >
                  <option value="800">{t('settings.maxTokensShort')}</option>
                  <option value="2000">{t('settings.maxTokensNormal')}</option>
                  <option value="3200">{t('settings.maxTokensLong')}</option>
                </select>
              </div>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.theme')}</div>
                  <div className="setting-desc">{t('settings.themeDesc')}</div>
                </div>
                <select
                  value={theme}
                  onChange={(e) => {
                    setTheme(e.target.value)
                    localStorage.setItem('qa.theme', e.target.value)
                    applyTheme(e.target.value)
                  }}
                >
                  <option value="system">{t('settings.theme.system')}</option>
                  <option value="light">{t('settings.theme.light')}</option>
                  <option value="dark">{t('settings.theme.dark')}</option>
                </select>
              </div>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.density')}</div>
                  <div className="setting-desc">{t('settings.densityDesc')}</div>
                </div>
                <select
                  value={density}
                  onChange={(e) => { setDensity(e.target.value); savePrefs(e.target.value, null) }}
                >
                  <option value="comfortable">{t('settings.density.comfortable')}</option>
                  <option value="compact">{t('settings.density.compact')}</option>
                </select>
              </div>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.font')}</div>
                  <div className="setting-desc">{t('settings.fontDesc')}</div>
                </div>
                <select
                  value={fontSize}
                  onChange={(e) => { setFontSize(e.target.value); savePrefs(null, e.target.value) }}
                >
                  <option value="13">13 px</option>
                  <option value="14">14 px</option>
                  <option value="15">15 px</option>
                  <option value="16">16 px</option>
                </select>
              </div>

              <p className="hint">{t('settings.prefsHint')}</p>
            </section>
          )}

          {section === 'account' && user && (
            <section>
              <h2>{t('settings.account')}</h2>
              <dl className="kv">
                <dt>{t('settings.name')}</dt><dd>{user.name}</dd>
                <dt>{t('settings.employeeNo')}</dt><dd>{user.employee_no}</dd>
                <dt>{t('settings.role')}</dt><dd>{roleText}</dd>
                <dt>{t('settings.status')}</dt>
                <dd>{user.must_change ? t('settings.mustChange') : t('settings.normal')}</dd>
              </dl>
              <p className="hint">{t('settings.accountHint')}</p>
              <button type="button" className="link-btn" onClick={onLogout}>{t('settings.logout')}</button>
            </section>
          )}

          {section === 'security' && user && (
            <section>
              <h2>{t('settings.security')}</h2>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.devices')}</div>
                  <div className="setting-desc">{t('settings.devicesDesc')}</div>
                </div>
              </div>
              <ul className="device-list">
                {devices.map((d) => (
                  <li key={d.id}>
                    <span className="device-id">{d.id}</span>
                    <span className="device-meta">
                      {String(d.created_at).slice(0, 16).replace('T', ' ')} → {String(d.expires_at).slice(0, 10)}
                    </span>
                    {d.current && <span className="device-current">{t('settings.deviceCurrent')}</span>}
                  </li>
                ))}
                {devices.length === 0 && <li className="hint">{t('settings.devicesEmpty')}</li>}
              </ul>

              <form
                className="setting-form"
                onSubmit={async (event) => {
                  event.preventDefault()
                  try {
                    await changePassword(oldPwd, newPwd)
                    setMessage(t('settings.pwdChanged'))
                    setOldPwd('')
                    setNewPwd('')
                  } catch (err) {
                    setMessage(err.message)
                  }
                }}
              >
                <label>
                  {t('settings.oldPwd')}
                  <input type="password" value={oldPwd} onChange={(e) => setOldPwd(e.target.value)} />
                </label>
                <label>
                  {t('settings.newPwd')}
                  <input type="password" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} />
                </label>
                <button type="submit" className="primary" disabled={!oldPwd || newPwd.length < 8}>
                  {t('settings.changePwd')}
                </button>
              </form>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.expiry')}</div>
                  <div className="setting-desc">{t('settings.expiryDesc')}</div>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const ok = await confirm({
                      title: t('settings.logoutAll'),
                      message: t('settings.expiryDesc'),
                      confirmText: t('settings.logoutAll'),
                      danger: true,
                    })
                    if (!ok) return
                    await logoutAll().catch(() => {})
                    window.location.reload()
                  }}
                >
                  {t('settings.logoutAll')}
                </button>
              </div>
              {message && <p className="hint">{message}</p>}
            </section>
          )}

          {section === 'data' && (
            <section>
              <h2>{t('settings.data')}</h2>

              <div className="setting-row">
                <div>
                  <div className="setting-label">{t('settings.clearLocal')}</div>
                  <div className="setting-desc">{t('settings.clearLocalDesc')}</div>
                </div>
                <button
                  type="button"
                  className="ghost"
                  onClick={async () => {
                    const ok = await confirm({
                      title: t('settings.clearLocal'),
                      message: t('settings.clearLocalDesc'),
                      confirmText: t('settings.clearLocalBtn'),
                      danger: true,
                    })
                    if (!ok) return
                    Object.keys(localStorage)
                      .filter((k) => k.startsWith('qa.'))
                      .forEach((k) => localStorage.removeItem(k))
                    try {
                      const mod = await import('../localStore')
                      await mod.clearLocalSessions()
                    } catch { /* 访客无本地库时忽略 */ }
                    window.location.reload()
                  }}
                >
                  {t('settings.clearLocalBtn')}
                </button>
              </div>

              <dl className="kv">
                <dt>{t('settings.sessionCount')}</dt><dd>{sessions.length}</dd>
                <dt>{t('settings.turnCount')}</dt><dd>{turns}</dd>
              </dl>
              {user ? (
                <div className="page-actions">
                  <button type="button" onClick={doExport}>{t('settings.export')}</button>
                  <button
                    type="button"
                    className="danger"
                    onClick={async () => {
                      const ok = await confirm({
                        title: t('settings.clear'),
                        message: t('settings.prefsHint'),
                        confirmText: t('settings.clear'),
                        danger: true,
                      })
                      if (!ok) return
                      const res = await clearSessions().catch(() => null)
                      if (res) {
                        setMessage(`${res.deleted}`)
                        onRefresh?.()
                      }
                    }}
                  >
                    {t('settings.clear')}
                  </button>
                </div>
              ) : (
                <p className="hint">{t('settings.guestHint')}</p>
              )}
              {message && <p className="hint">{message}</p>}
            </section>
          )}

          {section === 'about' && (<>
            <section>
              <h2>{t('settings.shortcuts')}</h2>
              <dl className="kv shortcut-kv">
                <dt><kbd>Enter</kbd></dt><dd>{t('help.send')}</dd>
                <dt><kbd>Shift+Enter</kbd></dt><dd>{t('help.newline')}</dd>
                <dt><kbd>Esc</kbd></dt><dd>{t('help.stop')}</dd>
                <dt>{t('settings.dblclick')}</dt><dd>{t('help.rename')}</dd>
                <dt>{t('settings.rightclick')}</dt><dd>{t('help.menu')}</dd>
              </dl>
            </section>

            <section>
              <h2>{t('settings.about')}</h2>
              <dl className="kv">
                <dt>{t('settings.version')}</dt><dd>0.3.0</dd>
                <dt>{t('settings.kb')}</dt><dd>CMeIE KG · PubMed 500</dd>
                <dt>{t('settings.model')}</dt><dd>DeepSeek chat / flash</dd>
              </dl>
              <p className="hint">{t('settings.aboutHint')}</p>
            </section>
            </>
          )}
            </div>
        </div>
    </div>
  )
}
