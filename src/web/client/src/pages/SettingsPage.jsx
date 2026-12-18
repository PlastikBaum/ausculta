import { useState } from 'react'
import { changePassword, clearSessions, exportSessions, logout, logoutAll } from '../api'

const ROLE_TEXT = { admin: '管理员', clinician: '医生', pharmacist: '药师', researcher: '科研' }

export default function SettingsPage({ user, sessions, onBack, confirm, onRefresh }) {
  const [oldPwd, setOldPwd] = useState('')
  const [newPwd, setNewPwd] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const turns = sessions.reduce((sum, s) => sum + (s.turn_count || 0), 0)

  const submitPassword = async (event) => {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    try {
      await changePassword(oldPwd, newPwd)
      setMessage('已修改，下次登录请使用新密码')
      setOldPwd('')
      setNewPwd('')
    } catch (err) {
      setMessage(err.message)
    } finally {
      setBusy(false)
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

  const doClear = async () => {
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
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>账号设置</h1>
        <button type="button" className="link-btn" onClick={onBack}>返回对话</button>
      </header>

      <section className="card">
        <h2>账号信息</h2>
        <dl className="kv">
          <dt>姓名</dt><dd>{user.name}</dd>
          <dt>工号</dt><dd>{user.employee_no}</dd>
          <dt>角色</dt><dd>{ROLE_TEXT[user.role] || user.role}</dd>
          <dt>状态</dt><dd>{user.must_change ? '待修改初始密码' : '正常'}</dd>
        </dl>
        <p className="hint">姓名、角色、科室由管理员维护，需要变更请联系科室管理员。</p>
      </section>

      <section className="card">
        <h2>安全</h2>
        <form className="inline-form" onSubmit={submitPassword}>
          <label>原密码<input type="password" value={oldPwd} onChange={(e) => setOldPwd(e.target.value)} /></label>
          <label>新密码（≥8 位）<input type="password" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} /></label>
          <button type="submit" className="primary" disabled={busy || !oldPwd || newPwd.length < 8}>
            {busy ? '提交中…' : '修改密码'}
          </button>
        </form>
        <p className="hint">
          登录有效期：勾选「记住我」为 30 天，否则 8 小时，活跃时自动续期。
          <button
            type="button"
            className="link-btn"
            style={{ marginLeft: 8 }}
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
        </p>
      </section>

      <section className="card">
        <h2>我的数据</h2>
        <dl className="kv">
          <dt>会话数</dt><dd>{sessions.length}</dd>
          <dt>总轮次</dt><dd>{turns}</dd>
        </dl>
        <div className="page-actions">
          <button type="button" onClick={doExport}>导出我的会话（JSON）</button>
          <button type="button" className="danger" onClick={doClear}>清空我的全部会话</button>
        </div>
        {message && <p className="hint">{message}</p>}
      </section>

      <section className="card">
        <h2>权限说明</h2>
        <p className="hint">
          你的角色是{ROLE_TEXT[user.role] || user.role}：可以提问、查看检索依据、管理自己的会话；
          只有管理员可以管理账号与查看审计日志。系统输出为证据汇总，不构成诊断建议。
        </p>
        <button
          type="button"
          className="link-btn"
          onClick={async () => { await logout().catch(() => {}); window.location.reload() }}
        >
          退出登录
        </button>
      </section>
    </div>
  )
}
