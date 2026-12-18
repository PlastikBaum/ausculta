import { useEffect, useState } from 'react'
import { changePassword, clearSessions, exportSessions, logoutAll } from '../api'
import AdminOverview from './AdminOverview.jsx'
import UsersPage from './UsersPage.jsx'
import AuditPage from './AuditPage.jsx'

const ROLE_TEXT = { admin: '管理员', clinician: '医生', pharmacist: '药师', researcher: '科研' }

const PERSONAL = [
  { id: 'general', label: '通用' },
  { id: 'account', label: '账号' },
  { id: 'security', label: '安全' },
  { id: 'data', label: '数据管理' },
  { id: 'about', label: '关于' },
]

const ADMIN = [
  { id: 'admin-overview', label: '概览' },
  { id: 'admin-users', label: '用户管理' },
  { id: 'admin-audit', label: '审计日志' },
]

export default function SettingsShell({ user, sessions, section, onSection, onBack, confirm, onRefresh, onLogout }) {
  const [oldPwd, setOldPwd] = useState('')
  const [newPwd, setNewPwd] = useState('')
  const [density, setDensity] = useState(() => localStorage.getItem('qa.density') || 'comfortable')
  const [fontSize, setFontSize] = useState(() => localStorage.getItem('qa.font') || '14')
  const [message, setMessage] = useState('')

  const isAdmin = user?.role === 'admin'
  const tabs = isAdmin ? [...PERSONAL, ...ADMIN] : PERSONAL

  useEffect(() => {
    if (isAdmin && section.startsWith('admin-')) return
    if (!tabs.some((t) => t.id === section)) onSection('general')
  }, [section, isAdmin])

  const turns = sessions.reduce((sum, s) => sum + (s.turn_count || 0), 0)

  const savePrefs = (nextDensity, nextFont) => {
    if (nextDensity) {
      localStorage.setItem('qa.density', nextDensity)
      document.documentElement.dataset.density = nextDensity
    }
    if (nextFont) {
      localStorage.setItem('qa.font', nextFont)
      document.documentElement.style.setProperty('--font-base', `${nextFont}px`)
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
      setMessage('已导出')
    } catch (err) {
      setMessage(err.message)
    }
  }

  return (
    <div className="settings-shell">
      <aside className="shell-nav">
        <button type="button" className="back-chat" onClick={onBack}>← 返回对话</button>

        <div className="shell-group">个人设置</div>
        {PERSONAL.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`shell-nav-item${section === item.id ? ' on' : ''}`}
            onClick={() => { onSection(item.id); setMessage('') }}
          >
            {item.label}
          </button>
        ))}

        {isAdmin && (
          <>
            <div className="shell-group">管理</div>
            {ADMIN.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`shell-nav-item${section === item.id ? ' on' : ''}`}
                onClick={() => { onSection(item.id); setMessage('') }}
              >
                {item.label}
              </button>
            ))}
          </>
        )}

        <div className="shell-user">
          <span className="shell-user-name">{user.name}</span>
          <span className="shell-user-role">{ROLE_TEXT[user.role] || user.role}</span>
        </div>
      </aside>

      <main className="shell-body">
        <h1 className="shell-title">{tabs.find((t) => t.id === section)?.label || '设置'}</h1>

        {section === 'general' && (
          <section className="card">
            <div className="setting-row">
              <div>
                <div className="setting-label">对话密度</div>
                <div className="setting-desc">影响消息之间的间距</div>
              </div>
              <select value={density} onChange={(e) => { setDensity(e.target.value); savePrefs(e.target.value, null) }}>
                <option value="comfortable">舒适</option>
                <option value="compact">紧凑</option>
              </select>
            </div>
            <div className="setting-row">
              <div>
                <div className="setting-label">正文字号</div>
                <div className="setting-desc">仅影响回答正文</div>
              </div>
              <select value={fontSize} onChange={(e) => { setFontSize(e.target.value); savePrefs(null, e.target.value) }}>
                <option value="13">13 px</option>
                <option value="14">14 px</option>
                <option value="15">15 px</option>
                <option value="16">16 px</option>
              </select>
            </div>
            <p className="hint">偏好保存在本机浏览器，不随账号同步。</p>
          </section>
        )}

        {section === 'account' && (
          <section className="card">
            <dl className="kv">
              <dt>姓名</dt><dd>{user.name}</dd>
              <dt>工号</dt><dd>{user.employee_no}</dd>
              <dt>角色</dt><dd>{ROLE_TEXT[user.role] || user.role}</dd>
              <dt>状态</dt><dd>{user.must_change ? '待修改初始密码' : '正常'}</dd>
            </dl>
            <p className="hint">姓名、角色、科室由管理员维护，需要变更请联系科室管理员。</p>
            <button type="button" className="link-btn" onClick={onLogout}>退出登录</button>
          </section>
        )}

        {section === 'security' && (
          <section className="card">
            <form
              className="setting-form"
              onSubmit={async (event) => {
                event.preventDefault()
                try {
                  await changePassword(oldPwd, newPwd)
                  setMessage('已修改，下次登录请使用新密码')
                  setOldPwd('')
                  setNewPwd('')
                } catch (err) {
                  setMessage(err.message)
                }
              }}
            >
              <label>原密码<input type="password" value={oldPwd} onChange={(e) => setOldPwd(e.target.value)} /></label>
              <label>新密码（≥8 位）<input type="password" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} /></label>
              <button type="submit" className="primary" disabled={!oldPwd || newPwd.length < 8}>修改密码</button>
            </form>
            <div className="setting-row">
              <div>
                <div className="setting-label">登录有效期</div>
                <div className="setting-desc">记住我为 30 天，否则 8 小时；活跃时自动续期</div>
              </div>
              <button
                type="button"
                onClick={async () => {
                  const ok = await confirm({
                    title: '退出所有设备',
                    message: '当前账号的全部登录凭证会立即失效，需要重新登录。',
                    confirmText: '全部退出',
                    danger: true,
                  })
                  if (!ok) return
                  await logoutAll().catch(() => {})
                  window.location.reload()
                }}
              >
                退出所有设备
              </button>
            </div>
            {message && <p className="hint">{message}</p>}
          </section>
        )}

        {section === 'data' && (
          <section className="card">
            <dl className="kv">
              <dt>会话数</dt><dd>{sessions.length}</dd>
              <dt>总轮次</dt><dd>{turns}</dd>
            </dl>
            <div className="page-actions">
              <button type="button" onClick={doExport}>导出我的会话（JSON）</button>
              <button
                type="button"
                className="danger"
                onClick={async () => {
                  const ok = await confirm({
                    title: '清空全部会话',
                    message: '你的所有会话与事件将被永久删除，此操作不可撤销。',
                    confirmText: '清空',
                    danger: true,
                  })
                  if (!ok) return
                  const res = await clearSessions().catch(() => null)
                  if (res) {
                    setMessage(`已删除 ${res.deleted} 个会话`)
                    onRefresh?.()
                  }
                }}
              >
                清空我的全部会话
              </button>
            </div>
            {message && <p className="hint">{message}</p>}
          </section>
        )}

        {section === 'about' && (
          <section className="card">
            <dl className="kv">
              <dt>版本</dt><dd>0.3.0</dd>
              <dt>知识底座</dt><dd>CMeIE 知识图谱 + PubMed 心血管文献 500 篇</dd>
              <dt>模型</dt><dd>DeepSeek（deepseek-chat / flash）</dd>
            </dl>
            <p className="hint">系统输出为基于证据的汇总分析，不构成诊断或处方建议；脱敏后的内容才提交给模型。</p>
          </section>
        )}

        {section === 'admin-overview' && isAdmin && <AdminOverview />}
        {section === 'admin-users' && isAdmin && <UsersPage confirm={confirm} />}
        {section === 'admin-audit' && isAdmin && <AuditPage />}
      </main>
    </div>
  )
}
