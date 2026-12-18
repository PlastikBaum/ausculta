import { useCallback, useEffect, useRef, useState } from 'react'
import { ask, askStream, cancelAsk, claimSessions, createSession, createShare, deleteSession, getEvents, getStats, guestAsk, guestAskStream, kgSearch, listSessions, listShares, listTrash, login, logout, me, paperSearch, patchSession, purgeSession, register, renameSession, restoreSession, revokeShare } from './api'
import { clearLocalSessions, listLocalSessions, newLocalId, removeLocalSession, saveLocalSession } from './localStore'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useRoute } from './useRoute'
import Icon from './Icon.jsx'
import { t, useLang } from './i18n.js'
import { initTheme } from './theme'
import SettingsDialog from './pages/SettingsDialog.jsx'
import KnowledgeGraph from './pages/KnowledgeGraph.jsx'
import PatientDialog from './pages/PatientDialog.jsx'
import PrintView from './pages/PrintView.jsx'
import ShareView from './pages/ShareView.jsx'
import { Hero } from './pages/Welcome.jsx'
import SortMenu from './pages/SortMenu.jsx'
import ModelMenu from './pages/ModelMenu.jsx'
import AdminShell from './pages/AdminShell.jsx'
import UsersPage from './pages/UsersPage.jsx'
import AuditPage from './pages/AuditPage.jsx'

const SUGGESTION_KEYS = ['empty.ex1', 'empty.ex2', 'empty.ex3']

const AVATAR_COLORS = [
  '#2a7f9e', '#3d7d6b', '#7a6bb0', '#b0764a', '#4a6fb0', '#8a5a70',
]

function ConfirmDialog({ title, message, confirmText = '确定', danger = false, onCancel, onConfirm }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onCancel()
      if (e.key === 'Enter') onConfirm()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onCancel, onConfirm])

  return (
    <div className="modal-mask" onClick={onCancel}>
      <div className="modal confirm" onClick={(e) => e.stopPropagation()}>
        <h2>{title}</h2>
        <p className="confirm-text">{message}</p>
        <div className="modal-actions">
          <button type="button" onClick={onCancel}>{t('dlg.cancel')}</button>
          <button type="button" className={danger ? 'danger' : 'primary'} onClick={onConfirm}>
            {confirmText}
          </button>
        </div>
      </div>
    </div>
  )
}

function Avatar({ name, size = 26 }) {
  const text = String(name || '?').trim()
  const ch = text.slice(0, 1) || '?'
  let hash = 0
  for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) % 997
  const color = AVATAR_COLORS[hash % AVATAR_COLORS.length]
  return (
    <span className="avatar" style={{ width: size, height: size, background: color, fontSize: size * 0.45 }}>
      {ch}
    </span>
  )
}

function LoginScreen({ onLogin, onClose }) {
  const [employeeNo, setEmployeeNo] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [mode, setMode] = useState('login')
  const [remember, setRemember] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event) => {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const data = mode === 'register'
        ? await register(employeeNo.trim(), name.trim(), password)
        : await login(employeeNo.trim(), password, remember)
      onLogin(data.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={submit}>
        <h1>{t('login.title')}</h1>
        <p className="login-sub">{t('login.sub')}</p>
        <div className="login-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            className={`login-tab${mode === 'login' ? ' active' : ''}`}
            onClick={() => { setMode('login'); setError('') }}
          >{t('login.tabLogin')}</button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            className={`login-tab${mode === 'register' ? ' active' : ''}`}
            onClick={() => { setMode('register'); setError('') }}
          >{t('login.tabRegister')}</button>
        </div>
        <label>
          {t('login.staffId')}
          <input
            value={employeeNo}
            autoFocus
            autoComplete="username"
            onChange={(e) => setEmployeeNo(e.target.value)}
          />
        </label>
        {mode === 'register' && (
          <label>
            {t('login.name')}
            <input
              value={name}
              autoComplete="name"
              onChange={(e) => setName(e.target.value)}
            />
          </label>
        )}
        <label>
          {t('login.password')}
          <input
            type="password"
            value={password}
            autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
            onChange={(e) => setPassword(e.target.value)}
          />
          {mode === 'register' && <span className="login-rule">{t('login.passwordRule')}</span>}
        </label>
        {mode === 'login' && (
          <label className="remember">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            {t('login.remember')}
          </label>
        )}
        {error && <p className="login-error">{error}</p>}
        <button type="submit" className="primary login-btn" disabled={busy || !employeeNo || !password}>
          {busy ? t('login.busy') : (mode === 'register' ? t('login.submitRegister') : t('login.submit'))}
        </button>
        <p className="login-hint">{t('login.hint')}</p>
        {onClose && (
          <button type="button" className="link-btn login-skip" onClick={onClose}>
            {t('login.guest')}
          </button>
        )}
      </form>
    </div>
  )
}

function TurnNav({ turns, activeTurn, onJump }) {
  const [open, setOpen] = useState(false)
  if (turns.length < 2) return null
  return (
    <div className={`turn-nav${open ? ' open' : ''}`}>
      {open && (
        <ol className="turn-nav-list">
          {turns.map((turn, i) => (
            <li key={turn.id}>
              <button
                type="button"
                className={activeTurn === i ? 'on' : ''}
                onClick={() => { onJump(turn.id); setOpen(false) }}
              >
                <span className="idx">{i + 1}</span>
                <span className="q">{turn.question.slice(0, 22) || t('nav.question')}</span>
              </button>
            </li>
          ))}
        </ol>
      )}
      <button
        type="button"
        className="turn-nav-pill"
        onClick={() => setOpen((v) => !v)}
        aria-label={t('nav.turn')}
      >
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M4 6h16M4 12h16M4 18h10" />
        </svg>
        <span>{activeTurn + 1}/{turns.length}</span>
      </button>
    </div>
  )
}

export default function App() {
  const shareToken = new URLSearchParams(window.location.search).get('share')
  if (shareToken) return <ShareView token={shareToken} />

  const [user, setUser] = useState(null)
  const [authChecked, setAuthChecked] = useState(false)
  const [showLogin, setShowLogin] = useState(false)
  const [localId, setLocalId] = useState(null)
  const [menuOpen, setMenuOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [editingTitle, setEditingTitle] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(null)
  const [route, navigate] = useRoute()
  const [lang] = useLang()
  const [titleDraft, setTitleDraft] = useState('')
  const [sessions, setSessions] = useState([])
  const [currentId, setCurrentId] = useState(null)
  const [messages, setMessages] = useState([])
  const sessionTitle = (() => {
    const raw = sessions.find((s) => s.id === currentId)?.title
    return !raw || raw === '新对话' ? '' : raw
  })()
  const [dialog, setDialog] = useState(null)
  const [navOpen, setNavOpen] = useState(() => localStorage.getItem('qa.nav') !== '0')
  const [sortBy, setSortBy] = useState(() => localStorage.getItem('qa.sort') || 'active')
  // 方向按维度记忆：时间默认新在前，标题默认 A→Z
  const maxTokensRef = useRef(Number(localStorage.getItem('qa.maxTokens') || 2000))
  const [sortDirs, setSortDirs] = useState(() => {
    const fallback = { active: true, created: true, title: false }
    try {
      return { ...fallback, ...JSON.parse(localStorage.getItem('qa.sortDirs') || '{}') }
    } catch {
      return fallback
    }
  })
  const [helpOpen, setHelpOpen] = useState(false)
  const [helpPos, setHelpPos] = useState({ top: 90, left: 16 })
  const [shareInfo, setShareInfo] = useState(null)
  const [shareList, setShareList] = useState([])
  const [shareCopied, setShareCopied] = useState(false)
  const [copiedId, setCopiedId] = useState(null)
  const [kgFocus, setKgFocus] = useState(null)
  const [trash, setTrash] = useState([])
  const [trashOpen, setTrashOpen] = useState(false)
  const userMenuRef = useRef(null)
  const helpRef = useRef(null)
  const helpPopRef = useRef(null)
  const ctxMenuRef = useRef(null)

  const loadTrash = useCallback(async () => {
    if (!user) { setTrash([]); return }
    const data = await listTrash().catch(() => ({ items: [] }))
    setTrash(data.items || [])
  }, [user])

  // 置顶 / 归档
  const toggleFlag = useCallback(async (s, key) => {
    const next = !s[key]
    await patchSession(s.id, { [key]: next }).catch(() => {})
    setSessions((list) => list.map((x) => (x.id === s.id ? { ...x, [key]: next } : x)))
    setCtxMenu(null)
  }, [])

  const doRestore = useCallback(async (s) => {
    await restoreSession(s.id).catch(() => {})
    setCtxMenu(null)
    const data = await listSessions().catch(() => ({ items: [] }))
    setSessions(data.items || [])
    loadTrash()
  }, [loadTrash])

  const doPurge = useCallback(async (s) => {
    await purgeSession(s.id).catch(() => {})
    setCtxMenu(null)
    loadTrash()
  }, [loadTrash])
  useEffect(() => {
    initTheme()
    if (new URLSearchParams(window.location.search).get('print') === '1') {
      document.body.classList.add('print-preview')
    }
  }, [])
  const [ctxMenu, setCtxMenu] = useState(null)   // {x, y, session}
  const [panelOpen, setPanelOpen] = useState(() => localStorage.getItem('qa.panel') !== '0')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [patient, setPatient] = useState(() => {
    try { return JSON.parse(localStorage.getItem('qa.patient') || 'null') }
    catch { return null }
  })
  const [patientOpen, setPatientOpen] = useState(false)
  const [model, setModel] = useState(() => localStorage.getItem('qa.model') || 'deepseek-flash')
  const seqRef = useRef(new Map())   // sessionId → 已拿到的最大 seq
  const abortRef = useRef(null)
  const stoppedRef = useRef(false)
  const lastQuestionRef = useRef('')
  const inputRef = useRef(null)
  const [kbQuery, setKbQuery] = useState('')
  const [kbNodes, setKbNodes] = useState([])
  const [kbPapers, setKbPapers] = useState([])
  const [kbBusy, setKbBusy] = useState(false)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [streaming, setStreaming] = useState(null)
  const [error, setError] = useState('')
  const [pendingDeid, setPendingDeid] = useState(null)
  const [evidence, setEvidence] = useState(null)
  const [activeCite, setActiveCite] = useState(null)
  const [activeTurn, setActiveTurn] = useState(0)
  const [scrollTop, setScrollTop] = useState(0)
  const [viewportH, setViewportH] = useState(800)
  const heightsRef = useRef({})
  const messagesRef = useRef(null)
  const [stats, setStats] = useState(null)
  const [statsLoading, setStatsLoading] = useState(false)
  const initialTab = new URLSearchParams(window.location.search).get('tab')
  const [tab, setTab] = useState(['evidence', 'source'].includes(initialTab) ? initialTab : 'evidence')
  const [searchOpen, setSearchOpen] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [width, setWidth] = useState(() => Number(localStorage.getItem('qa.sidebar') || 250))
  const dragging = useRef(false)
  const bottomRef = useRef(null)

  useEffect(() => {
    me()
      .then((data) => setUser(data.user))
      .catch(() => setUser(null))
      .finally(() => setAuthChecked(true))
  }, [])

  useEffect(() => {
    if (!authChecked) return
    let cancelled = false
    ;(async () => {
      // 访客：读浏览器本地会话，不碰服务端
      if (!user) {
        const local = await listLocalSessions().catch(() => [])
        if (cancelled) return
        if (local.length === 0) {
          const now = Date.now()
          const iso = new Date(now).toISOString()
          const id = newLocalId()
          const fresh = { id, title: '新对话', events: [], updatedAt: now, created_at: iso, last_active: iso }
          await saveLocalSession(fresh).catch(() => {})
          setSessions([{ id, title: '新对话', turn_count: 0, created_at: iso, last_active: iso }])
          setLocalId(id)
          setCurrentId(id)
          setMessages([])
        } else {
          const sorted = local.sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0))
          // 启动清理：除当前会话外，其余空会话直接删掉
          for (const item of sorted.slice(1)) {
            const turns = (item.events || []).filter((e) => e.type === 'user').length
            if (turns === 0) await removeLocalSession(item.id).catch(() => {})
          }
          let alive = sorted.filter((item, idx) => idx === 0
            || (item.events || []).filter((e) => e.type === 'user').length > 0)
          // 去重：同标题且轮次相同的本地会话只留最新一条
          const seen = new Set()
          alive = alive.filter((item) => {
            const turns = (item.events || []).filter((e) => e.type === 'user').length
            const key = `${item.title || ''}|${turns}`
            if (seen.has(key)) {
              removeLocalSession(item.id).catch(() => {})
              return false
            }
            seen.add(key)
            return true
          })
          // 上限：只保留最近 30 条
          for (const item of alive.slice(30)) removeLocalSession(item.id).catch(() => {})
          alive = alive.slice(0, 30)
          const pick = alive[0]
          setSessions(alive.map((s) => {
            const fallbackIso = s.updatedAt ? new Date(s.updatedAt).toISOString() : new Date().toISOString()
            return {
              id: s.id,
              title: s.title || '新对话',
              turn_count: (s.events || []).filter((e) => e.type === 'user').length,
              created_at: s.created_at || fallbackIso,
              last_active: s.last_active || fallbackIso,
            }
          }))
          setLocalId(pick.id)
          setCurrentId(pick.id)
          setMessages((pick.events || []).filter((e) => e.type !== 'session'))
        }
        return
      }
      try {
        const data = await listSessions()
        if (cancelled) return
        let items = data.items || []
        if (items.length === 0) items = [await createSession('新对话')]
        // 启动清理：除最近一条外，0 轮的会话全部删除
        const stale = items.filter((s, idx) => idx > 0 && (s.turn_count || 0) === 0)
        for (const item of stale) {
          await purgeSession(item.id).catch(() => {})
        }
        const alive = items.filter((s) => !stale.some((x) => x.id === s.id))
        setSessions(alive)
        setCurrentId(alive[0]?.id || null)
      } catch (err) {
        if (!cancelled) setError(err.message)
      }
    })()
    return () => { cancelled = true }
  }, [user, authChecked])

  useEffect(() => {
    if (!currentId) return
    let cancelled = false
    ;(async () => {
      if (!user) {
        const local = await listLocalSessions().catch(() => [])
        if (cancelled) return
        const hit = local.find((s) => s.id === currentId)
        setMessages((hit?.events || []).filter((e) => e.type !== 'session'))
        setEvidence(null)
        return
      }
      try {
        await loadSessionMessages(currentId)
        if (cancelled) return
      } catch (err) {
        if (!cancelled) setError(err.message)
      }
    })()
    return () => { cancelled = true }
  }, [currentId])

  useEffect(() => { localStorage.setItem('qa.sortDirs', JSON.stringify(sortDirs)) }, [sortDirs])
  useEffect(() => { localStorage.setItem('qa.panel', panelOpen ? '1' : '0') }, [panelOpen])


  useEffect(() => { loadTrash() }, [loadTrash])

  // 检索依据用派生值：用户显式点过就用那个，否则永远跟随最近一条回答。
  // 这样无论从哪个页签进入、是否点过「对话」，都能看到依据。
  const lastAssistant = [...messages].reverse().find((m) => m.type === 'assistant')
  const shownEvidence = evidence ?? lastAssistant?.payload ?? null
  // 交互图谱默认中心：当前会话最近一条回答的首个实体，没有则用高血压
  const kgCenter = lastAssistant?.payload?.entities?.[0]?.node || '高血压'

  // 切到「数据源」时按需加载
  useEffect(() => {
    if (tab !== 'source' || stats || statsLoading) return
    setStatsLoading(true)
    getStats().then(setStats).catch((err) => setError(err.message)).finally(() => setStatsLoading(false))
  }, [tab, stats, statsLoading])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    const timer = setTimeout(() => onMessagesScroll(), 320)
    return () => clearTimeout(timer)
  }, [messages.length, busy])

  useEffect(() => {
    const onMove = (e) => {
      if (!dragging.current) return
      setWidth(Math.min(420, Math.max(190, e.clientX)))
    }
    const onUp = () => {
      if (dragging.current) {
        dragging.current = false
        localStorage.setItem('qa.sidebar', String(width))
      }
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [width])

  // 点击外部或按 Esc 关闭弹出菜单
  useEffect(() => {
    if (!menuOpen && !helpOpen && !ctxMenu) return
    const onDown = (e) => {
      if (menuOpen && userMenuRef.current && !userMenuRef.current.contains(e.target)) setMenuOpen(false)
      if (helpOpen && helpRef.current && !helpRef.current.contains(e.target)
        && (!helpPopRef.current || !helpPopRef.current.contains(e.target))) setHelpOpen(false)
      if (ctxMenu && ctxMenuRef.current && !ctxMenuRef.current.contains(e.target)) setCtxMenu(null)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setMenuOpen(false)
        setHelpOpen(false)
        setCtxMenu(null)
      }
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [menuOpen, helpOpen, ctxMenu])

  // 停止生成：服务端 cancel + 断开前端流 + 保留半截
  const stopGeneration = useCallback(() => {
    if (!busy) return
    stoppedRef.current = true
    if (user && currentId) cancelAsk(currentId).catch(() => {})
    abortRef.current?.abort()
    setStreaming((prev) => {
      if (prev?.text) {
        setMessages((list) => [...list, {
          id: `stopped_${Date.now()}`,
          type: 'assistant',
          payload: {
            answer: prev.text,
            citations: prev.retrieval?.citations || [],
            entities: prev.retrieval?.entities || [],
            graph_paths: prev.retrieval?.graph_paths || [],
            papers: prev.retrieval?.papers || [],
            meta: { model_version: 'stopped', stopped: true, partial: true },
          },
        }])
      } else {
        // 尚无输出时撤回临时提问并还原到输入框，方便修改
        setMessages((list) => (list.length && String(list[list.length - 1].id).startsWith('tmp_u_') ? list.slice(0, -1) : list))
        if (lastQuestionRef.current) {
          setInput(lastQuestionRef.current)
          requestAnimationFrame(() => inputRef.current?.focus())
        }
      }
      return null
    })
    setBusy(false)
  }, [busy, user, currentId])

  // Esc 停止
  useEffect(() => {
    if (!busy) return
    const onKey = (e) => { if (e.key === 'Escape') stopGeneration() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, stopGeneration])

  const send = useCallback(async (text, deidConfirmed = false) => {
    const question = (text ?? input).trim()
    if (!question || !currentId || busy) return

    stoppedRef.current = false
    lastQuestionRef.current = question

    // 先落 UI：清空输入框、立刻显示提问气泡，再开始请求
    const baseMessages = messages
    const optimisticUser = {
      id: `tmp_u_${Date.now()}`,
      type: 'user',
      payload: { text: question },
    }
    setInput('')
    if (inputRef.current) inputRef.current.style.height = 'auto'
    setMessages((prev) => [...prev, optimisticUser])
    setBusy(true)
    setError('')

    // 患者特征拼进发送文本（界面仍显示原问题）
    const apiQuestion = withPatientPrefix(question, patient)
    const controller = new AbortController()
    abortRef.current = controller

    // 访客：调用无状态接口，事件写入浏览器本地，服务端不留痕
    if (!user) {
      try {
        const history = baseMessages
          .filter((e) => e.type === 'user' || e.type === 'assistant')
          .map((e) => (e.type === 'user'
            ? { role: 'user', text: e.payload?.text || '' }
            : { role: 'assistant', text: e.payload?.answer || '',
                entities: (e.payload?.entities || []).map((x) => x.node) }))
        setStreaming({ text: '', retrieval: null })
        let result = null
        let streamErr = null
        await guestAskStream(
          { question: apiQuestion, history, summary: '', deid_confirmed: deidConfirmed, model, max_tokens: maxTokensRef.current },
          {
            signal: controller.signal,
            model,
            onRetrieval: (payload) => setStreaming((prev) => ({ ...(prev || {}), retrieval: payload })),
            onDelta: (chunk) => setStreaming((prev) => ({ ...(prev || { text: '' }), text: (prev?.text || '') + chunk })),
            onDone: (payload) => { result = payload },
            onFailed: (payload) => { streamErr = new Error(payload?.message || '生成失败') },
          },
        )
        if (streamErr) throw streamErr
        if (!result) throw new Error('未收到完整回答')
        setStreaming(null)
        const now = Date.now()
        const iso = new Date(now).toISOString()
        const events = [
          ...baseMessages,
          { id: `ev_u_${now}`, type: 'user', payload: { text: question } },
          { id: `ev_a_${now}`, type: 'assistant', payload: result },
        ]
        setMessages(events)
        const curSession = sessions.find((s) => s.id === currentId)
        const title = baseMessages.length === 0 ? question.slice(0, 18) : (curSession?.title || '新对话')
        await saveLocalSession({
          id: currentId,
          title,
          events,
          updatedAt: now,
          created_at: curSession?.created_at || iso,
          last_active: iso,
        }).catch(() => {})
        setSessions((prev) => prev.map((s) => (s.id === currentId
          ? {
            ...s,
            title,
            turn_count: (s.turn_count || 0) + 1,
            created_at: s.created_at || iso,
            last_active: iso,
          }
          : s)))
        setInput('')
        setPendingDeid(null)
      } catch (err) {
        if (stoppedRef.current || err.name === 'AbortError') {
          // 用户主动停止：什么都不做，已生成内容已由按钮逻辑保留
        } else if (err.code === 'DEID_REQUIRED') {
          setMessages(baseMessages)
          setInput(question)
          setPendingDeid({ question, spans: err.detail?.spans || [] })
        } else {
          try {
            const fallback = await guestAsk(apiQuestion, baseMessages
              .filter((e) => e.type === 'user' || e.type === 'assistant')
              .map((e) => (e.type === 'user'
                ? { role: 'user', text: e.payload?.text || '' }
                : { role: 'assistant', text: e.payload?.answer || '',
                    entities: (e.payload?.entities || []).map((x) => x.node) })), '', deidConfirmed)
            const now = Date.now()
            const iso = new Date(now).toISOString()
            const events = [
              ...baseMessages,
              { id: `ev_u_${now}`, type: 'user', payload: { text: question } },
              { id: `ev_a_${now}`, type: 'assistant', payload: fallback },
            ]
            setMessages(events)
            const curSession = sessions.find((s) => s.id === currentId)
            const title = baseMessages.length === 0 ? question.slice(0, 18) : (curSession?.title || '新对话')
            await saveLocalSession({
              id: currentId, title, events, updatedAt: now,
              created_at: curSession?.created_at || iso, last_active: iso,
            }).catch(() => {})
            setSessions((prev) => prev.map((s) => (s.id === currentId
              ? { ...s, title, turn_count: (s.turn_count || 0) + 1, last_active: iso }
              : s)))
          } catch (fallbackErr) {
            setMessages(baseMessages)
            setInput(question)
            setError(fallbackErr.message || err.message)
          }
        }
      } finally {
        abortRef.current = null
        setStreaming(null)
        setBusy(false)
      }
      return
    }

    setStreaming({ text: '', retrieval: null })
    let streamErr = null
    try {
      await askStream(currentId, apiQuestion, deidConfirmed, {
        signal: controller.signal,
        model,
        maxTokens: maxTokensRef.current,
        onRetrieval: (payload) => setStreaming((prev) => ({ ...(prev || {}), retrieval: payload })),
        onDelta: (chunk) => setStreaming((prev) => ({ ...(prev || { text: '' }), text: (prev?.text || '') + chunk })),
        onFailed: (payload) => { streamErr = new Error(payload?.message || '生成失败') },
      })
      if (streamErr) throw streamErr
      await loadSessionMessages(currentId)
      listSessions().then((res) => setSessions(res.items || [])).catch(() => {})
      setInput('')
      setPendingDeid(null)
    } catch (err) {
      if (stoppedRef.current || err.name === 'AbortError') {
        // 用户主动停止：不回退重问，也不报错
      } else if (err.code === 'DEID_REQUIRED') {
        setMessages(baseMessages)
        setInput(question)
        setPendingDeid({ question, spans: err.detail?.spans || [] })
      } else {
        // 流式失败时退回一次性接口，保证功能可用
        try {
          await ask(currentId, apiQuestion, deidConfirmed, model, maxTokensRef.current)
          await loadSessionMessages(currentId)
          listSessions().then((res) => setSessions(res.items || [])).catch(() => {})
          setInput('')
        } catch (fallbackErr) {
          setMessages(baseMessages)
          setInput(question)
          setError(fallbackErr.message || err.message)
        }
      }
    } finally {
      abortRef.current = null
      setStreaming(null)
      setBusy(false)
    }
  }, [input, currentId, busy, user, messages, patient, model, sessions])

  const isLastAssistant = (ev) => {
    const last = [...messages].reverse().find((m) => m.type === 'assistant')
    return last?.id === ev.id
  }

  // 重新生成：用上一条用户提问再请求一次（追加新的一轮，保留原记录）
  const regenerate = () => {
    const lastUser = [...messages].reverse().find((m) => m.type === 'user')
    if (lastUser?.payload?.text) send(lastUser.payload.text, true)
  }

  // 空会话（0 轮且无消息）在切走时直接回收，避免堆积
  // 自绘确认框的 Promise 包装
  const askConfirm = (options) => new Promise((resolve) => {
    setDialog({ ...options, resolve })
  })

  const discardEmptySession = async (id, list = sessions) => {
    if (!id) return
    const target = list.find((s) => s.id === id)
    if (!target || (target.turn_count || 0) > 0) return
      // 空会话不清进回收站：没有内容可恢复
      if (user) await purgeSession(id).catch(() => {})
    else await removeLocalSession(id).catch(() => {})
    setSessions((prev) => prev.filter((s) => s.id !== id))
  }

  const switchSession = async (id) => {
    setSidebarOpen(false)
    if (id === currentId) return
    await discardEmptySession(currentId)
    setCurrentId(id)
    setEvidence(null)
    setActiveCite(null)
    setEditingTitle(false)
  }

  // 保存标题：登录用户走接口，访客写本地
  const saveTitle = async (next) => {
    const value = (next || '').trim()
    setEditingTitle(false)
    if (!value) return
    const current = sessions.find((s) => s.id === currentId)
    if (!current || value === current.title) return
    if (user) {
      await renameSession(currentId, value).catch(() => {})
    } else {
      const local = await listLocalSessions().catch(() => [])
      const hit = local.find((s) => s.id === currentId)
      if (hit) await saveLocalSession({ ...hit, title: value, updatedAt: Date.now() }).catch(() => {})
    }
    setSessions((prev) => prev.map((s) => (s.id === currentId ? { ...s, title: value } : s)))
  }

  // 拉取会话消息：首次全量，之后按 seq 增量；任何异常都退回全量，保证不出错。
  const loadSessionMessages = useCallback(async (id) => {
    const known = seqRef.current.get(id) || 0
    const data = await getEvents(id, known)
    const events = data.events || []
    const maxSeq = events.reduce((m, e) => Math.max(m, e.seq || 0), known)

    if (known > 0 && !data.gap && events.every((e) => (e.seq || 0) > known)) {
      // 增量：按 seq 去重后追加
      setMessages((prev) => {
        const seen = new Set(prev.map((e) => e.id))
        const fresh = events
          .filter((e) => e.type !== 'session' && !seen.has(e.id))
          .filter((e) => e.type !== 'user' || e.payload?.text)
        return [...prev, ...fresh]
      })
    } else {
      setMessages(events.filter((e) => e.type !== 'session' && (e.type !== 'user' || e.payload?.text)))
      setEvidence(null)
    }
    seqRef.current.set(id, maxSeq)
  }, [])

  // 分享：生成只读链接
  const handleShare = async () => {
    if (!currentId) return
    try {
      const res = await createShare(currentId, 7)
      setShareInfo({ url: `${window.location.origin}${res.url}`, expires: res.expires_at, token: res.token })
      setShareList((await listShares(currentId).catch(() => ({ items: [] }))).items || [])
    } catch (e) {
      setError(e.message)
    }
  }

  // 导出 PDF：走浏览器打印，复用现有排版
  const handleExportPdf = () => {
    const original = document.title
    document.title = sessionTitle || t('shell.untitled')
    setTimeout(() => {
      window.print()
      document.title = original
    }, 60)
  }

  const newSession = async () => {
    setSidebarOpen(false)
    // 当前就是空会话时不再新建，避免产生一堆「新对话」
    const cur = sessions.find((s) => s.id === currentId)
    if (cur && (cur.turn_count || 0) === 0) {
      setTab('evidence')
      setInput('')
      return
    }
    if (!user) {
      const now = Date.now()
      const iso = new Date(now).toISOString()
      const id = newLocalId()
      const fresh = { id, title: '新对话', events: [], updatedAt: now, created_at: iso, last_active: iso }
      await saveLocalSession(fresh).catch(() => {})
      setSessions((prev) => [{ id, title: '新对话', turn_count: 0, created_at: iso, last_active: iso }, ...prev])
      setLocalId(id)
      setCurrentId(id)
      setMessages([])
      setEvidence(null)
      setTab('evidence')
      return
    }
    try {
      const created = await createSession('新对话')
      setSessions((prev) => [created, ...prev])
      setCurrentId(created.id)
      setMessages([])
      setEvidence(null)
      setTab('evidence')
    } catch (err) {
      setError(err.message)
    }
  }

  // 把回答里的 [n] 变成可点击角标：携带该轮的完整证据，跳到「检索依据」并高亮第 n 条
const RISK_SLOT_LABEL_KEYS = {
  age: 'patient.age',
  BMI: 'patient.bmi',
  sysBP: 'patient.sys',
  diaBP: 'patient.dia',
  totChol: 'patient.chol',
  glucose: 'patient.glucose',
  heartRate: 'patient.hr',
}

function patientBadges(p) {
  if (!p) return []
  const items = []
  if (p.age) items.push(`${p.age}${t('patient.age') === 'Age' ? 'y' : '岁'}`)
  if (p.gender === 'male') items.push(t('patient.male'))
  if (p.gender === 'female') items.push(t('patient.female'))
  if (p.sys && p.dia) items.push(`BP ${p.sys}/${p.dia}`)
  else if (p.sys) items.push(`SBP ${p.sys}`)
  else if (p.dia) items.push(`DBP ${p.dia}`)
  if (p.bmi) items.push(`BMI ${p.bmi}`)
  if (p.chol) items.push(`TC ${p.chol}`)
  if (p.glucose) items.push(`FBG ${p.glucose}`)
  if (p.hr) items.push(`HR ${p.hr}`)
  if (p.smoker === 'yes') items.push(t('patient.smoker'))
  return items
}

// 把患者特征拼成一句结构化描述，放在问题前面。
// 与 src/risk_caller.py 的抽取规则对齐：岁/男/血压 x/y/BMI/总胆固醇/空腹血糖/心率/吸烟。
function withPatientPrefix(question, p) {
  if (!p) return question
  const parts = []
  if (p.age) parts.push(`${p.age} 岁`)
  if (p.gender === 'male') parts.push('男性')
  if (p.gender === 'female') parts.push('女性')
  if (p.sys && p.dia) parts.push(`血压 ${p.sys}/${p.dia} mmHg`)
  if (p.bmi) parts.push(`BMI ${p.bmi}`)
  if (p.chol) parts.push(`总胆固醇 ${p.chol} mmol/L`)
  if (p.glucose) parts.push(`空腹血糖 ${p.glucose} mmol/L`)
  if (p.hr) parts.push(`心率 ${p.hr} 次/分`)
  if (p.smoker === 'yes') parts.push('吸烟')
  if (!parts.length) return question
  return `患者：${parts.join('，')}。${question}`
}

// 回收站剩余天数（保留 30 天）
function daysLeft(deletedAt) {
  if (!deletedAt) return null
  const used = (Date.now() - new Date(deletedAt).getTime()) / 86400000
  const left = Math.ceil(30 - used)
  return Number.isFinite(left) ? Math.max(left, 0) : null
}

// 排序：最近活跃 / 创建时间 / 标题
const SORT_KEYS = ['active', 'created', 'title']

function sortSessions(list, sortBy, desc = true) {
  const arr = [...list]
  if (sortBy === 'created') {
    arr.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))
  } else if (sortBy === 'title') {
    arr.sort((a, b) => String(a.title).localeCompare(String(b.title), 'zh'))
  } else {
    arr.sort((a, b) => String(b.last_active).localeCompare(String(a.last_active)))
  }
  return desc ? arr : arr.reverse()
}

// 会话按最近活跃时间分组：今天 / 昨天 / 本周 / 更早
function groupSessions(list) {
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const day = 86400000
  const buckets = { pinned: [], today: [], yesterday: [], week: [], older: [], archived: [] }
  for (const s of list) {
    if (s.archived) { buckets.archived.push(s); continue }
    if (s.pinned) { buckets.pinned.push(s); continue }
    const ts = new Date(s.last_active || s.created_at || 0).getTime()
    if (ts >= startOfToday) buckets.today.push(s)
    else if (ts >= startOfToday - day) buckets.yesterday.push(s)
    else if (ts >= startOfToday - 7 * day) buckets.week.push(s)
    else buckets.older.push(s)
  }
  return buckets
}

// 旧回答是纯文本：把小节标题行（短、无标点）补成 Markdown 二级标题，
// 让历史会话也能和新回答一样有层级。
function normalizePlainAnswer(text) {
  const raw = String(text || '')
  if (/^#{1,6}\s|^[-*]\s|^\d+\.\s|\|.*\|/.test(raw)) return raw
  const lines = raw.split('\n')
  const out = []
  for (const line of lines) {
    const s = line.trim()
    const isHeading = s.length > 0 && s.length <= 16
      && !/[。，、；：？！,.;:?!（）()]/.test(s)
      && !/^[\d\-*#]/.test(s)
    out.push(isHeading ? `## ${s}` : line)
  }
  return out.join('\n')
}

  // 回答渲染：Markdown + 可点击引用角标 + 悬停预览
  const renderAnswer = (result) => {
    const raw = normalizePlainAnswer(result?.answer || '')
    const citations = result?.citations || []
    // 把 [n] 变成 markdown 链接，交给下面的 a 组件接管
    const withCites = raw.replace(/\[(\d+)\]/g, (_, n) => `[[${n}]](#cite-${n})`)

    const citeTitle = (index) => {
      const c = citations[index - 1]
      if (!c) return t('cite.view').replace('{n}', index)
      if (c.type === 'kg') return c.path || t('cite.kgPath')
      const score = c.bm25 ?? c.score
      return score ? `${c.title}（BM25 ${score}）` : c.title
    }

    return (
      <div className="answer markdown">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) => {
              const m = /^#cite-(\d+)$/.exec(href || '')
              if (!m) {
                return <a href={href} target="_blank" rel="noreferrer">{children}</a>
              }
              const index = Number(m[1])
              return (
                <button
                  type="button"
                  className={`cite-inline${activeCite === index ? ' on' : ''}`}
                  data-tip={citeTitle(index)}
                  onClick={() => {
                    setEvidence(result)
                    setActiveCite(index)
                    setTab('evidence')
                    setPanelOpen(true)
                  }}
                >
                  [{index}]
                </button>
              )
            },
          }}
        >
          {withCites}
        </ReactMarkdown>
      </div>
    )
  }

  // 每轮提问（问题 + 对应的提问元素 id），供右侧导轨定位
  const turnList = messages
    .filter((m) => m.type === 'user')
    .map((m) => ({ id: m.id, question: m.payload?.text || '' }))

  const jumpTo = (id) => {
    const el = document.getElementById(`turn-${id}`)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  // 判定「当前正在看第几轮」：以可视区 40% 高度为基准线，
  // 最后一个越过基准线的提问即为当前轮；滚到底时强制取最后一轮。
  const onMessagesScroll = () => {
    const box = messagesRef.current
    if (!box) return
    setScrollTop(box.scrollTop)
    setViewportH(box.clientHeight)
    if (turnList.length === 0) return

    const boxRect = box.getBoundingClientRect()
    const baseline = boxRect.top + boxRect.height * 0.4
    let current = 0
    turnList.forEach((turn, i) => {
      const el = document.getElementById(`turn-${turn.id}`)
      if (!el) return
      if (el.getBoundingClientRect().top <= baseline) current = i
    })

    const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 80
    if (atBottom) current = turnList.length - 1

    setActiveTurn(current)
  }

  const filtered = sessions.filter((s) => !keyword || s.title.includes(keyword))
  const degraded = messages.some((m) => m.type === 'assistant' && m.payload?.meta?.degraded)

  // 右栏页签：加新面板只需在这里加一项，并在下方 panel-body 里加对应分支
const PANEL_TABS = [
  { id: 'evidence', icon: 'book', labelKey: 'shell.evidence' },
  { id: 'source', icon: 'database', labelKey: 'shell.source' },
]

const TABS = [
    { id: 'chat', labelKey: 'shell.chat', icon: 'chat' },
    { id: 'evidence', labelKey: 'shell.evidence', icon: 'book' },
    { id: 'source', labelKey: 'shell.source', icon: 'layers' },
  ]

  if (!authChecked) {
    return <div className="boot">{t('boot.checking')}</div>
  }
  if (showLogin) {
    return (
      <LoginScreen
        onLogin={async (u) => {
          // 登录前先把本地匿名会话迁移到账号
          const local = await listLocalSessions().catch(() => [])
          if (local.length > 0) {
            await claimSessions(local).catch(() => {})
            await clearLocalSessions().catch(() => {})
          }
          setUser(u)
          setShowLogin(false)
          const data = await listSessions().catch(() => ({ items: [] }))
          const items = data.items || []
          setSessions(items)
          setCurrentId(items[0]?.id || null)
          // 登录后回到对话页：避免上次停留在 #/admin 时直接进后台
          navigate('chat')
        }}
        onClose={() => setShowLogin(false)}
      />
    )
  }

  const doLogout = async () => {
    await logout().catch(() => {})
    setUser(null)
    setSessions([])
    setMessages([])
    navigate('chat')
  }

  const renderDialog = () => (dialog ? (
    <ConfirmDialog
      title={dialog.title}
      message={dialog.message}
      confirmText={dialog.confirmText}
      danger={dialog.danger}
      onCancel={() => { dialog.resolve(false); setDialog(null) }}
      onConfirm={() => { dialog.resolve(true); setDialog(null) }}
    />
  ) : null)

  const back = () => navigate('chat')

  if (route.startsWith('admin') && user?.role === 'admin') {
    const section = route.split('/')[1] || 'overview'
    return (
      <>
        <AdminShell
          user={user}
          section={section}
          onSection={(next) => navigate(`admin/${next}`)}
          onBack={() => navigate('chat')}
          confirm={askConfirm}
        />
        {renderDialog()}
      </>
    )
  }

  return (
      <>
      <div
        className={`app${sidebarOpen ? ' sidebar-open' : ''}`}
        style={{
          gridTemplateColumns: `${navOpen ? width : 46}px minmax(0, 1fr) ${panelOpen ? 420 : 46}px`,
        }}
      >
        <aside className={`sidebar${navOpen ? '' : ' collapsed'}`}>

        <div className="sidebar-head">
          <div className="brand">
            <img className="brand-logo" src="/logo-64.png" alt="" width="18" height="18" />
            {t('app.name')}
          </div>
          <button
            type="button"
            className="collapse-btn"
            onClick={() => setNavOpen((v) => !v)}
            title={t('panel.toggleNav')}
            aria-label={t('panel.toggleNav')}
          >
            <Icon name={navOpen ? 'panelLeft' : 'panelRight'} size={16} />
          </button>
        </div>
        {navOpen && (<>



        {/* 主操作：显眼的新建按钮 */}
        <button type="button" className="new-chat" onClick={newSession}>
          <Icon name="plus" size={15} />
          {t('shell.newChat')}
        </button>

        {/* 次级工具栏：目前只有搜索，其余留空待扩展 */}
        <div className="toolbar">
          <button
            type="button"
            className={`icon-btn${searchOpen ? ' on' : ''}`}
            title={t('shell.search')}
            aria-label={t('shell.search')}
            onClick={() => setSearchOpen((v) => !v)}
          >
            <Icon name="search" />
          </button>
          <SortMenu
            value={sortBy}
            dirs={sortDirs}
            onChange={(next) => {
              setSortBy(next)
              localStorage.setItem('qa.sort', next)
            }}
            onToggleDir={(dim) => {
              setSortDirs((prev) => {
                const next = { ...prev, [dim]: !prev[dim] }
                localStorage.setItem('qa.sortDirs', JSON.stringify(next))
                return next
              })
            }}
          />
          {user && (
            <button
              type="button"
              className={`icon-btn${trashOpen ? ' on' : ''}`}
              title={t('trash.title')}
              aria-label={t('trash.title')}
              onClick={() => setTrashOpen((v) => !v)}
            >
              <Icon name="trash" />
              {trash.length > 0 && <span className="toolbar-badge">{trash.length}</span>}
            </button>
          )}
          <span className="toolbar-spacer" />
          <div className="help-wrap" ref={helpRef}>
            <button
              type="button"
              className={`icon-btn${helpOpen ? ' on' : ''}`}
              title={t('toolbar.help')}
              aria-label={t('toolbar.help')}
              onClick={() => {
                if (!helpOpen && helpRef.current) {
                  const r = helpRef.current.getBoundingClientRect()
                  setHelpPos({
                    top: Math.min(r.bottom + 8, window.innerHeight - 210),
                    left: Math.max(12, Math.min(r.right - 252, window.innerWidth - 264)),
                  })
                }
                setHelpOpen((v) => !v)
              }}
            >
              <Icon name="info" />
            </button>
          </div>
        </div>

        {searchOpen && (
          <input
            className="search-input"
            autoFocus
            placeholder={t('shell.search')}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
        )}

        <ul className="session-list">
          {Object.entries(groupSessions(sortSessions(filtered, sortBy, sortDirs[sortBy]))).map(([key, items]) => (
            items.length > 0 && (
              <li key={key} className="session-group">
                <div className="group-label">
                  {t(`group.${key}`)}
                  <span className="group-count">{items.length}</span>
                </div>
                <ul className="group-items">
                  {items.map((s) => (
                    <li key={s.id}>
                      <div
                        className={`session-row${s.id === currentId ? ' active' : ''}`}
                        onContextMenu={(e) => {
                          e.preventDefault()
                          setCtxMenu({
                            x: Math.min(e.clientX, window.innerWidth - 170),
                            y: Math.min(e.clientY, window.innerHeight - 190),
                            session: s,
                          })
                        }}
                      >
                        <button
                          type="button"
                          className="session-item"
                          onClick={() => switchSession(s.id)}
                          onDoubleClick={() => {
                            switchSession(s.id)
                            setTitleDraft(s.title)
                            setEditingTitle(true)
                          }}
                          title={t('chat.dblClickRename')}
                        >
                          <span className="title">{s.title}</span>
                          <span className="meta">{s.turn_count}</span>
                        </button>
                        <div className="sess-actions">
                          <button
                            type="button"
                            className={`mini-btn${s.pinned ? ' on' : ''}`}
                            title={s.pinned ? t('menu.unpin') : t('menu.pin')}
                            onClick={() => toggleFlag(s, 'pinned')}
                          >
                            <Icon name="pin" size={13} />
                          </button>
                          <button
                            type="button"
                            className={`mini-btn${s.archived ? ' on' : ''}`}
                            title={s.archived ? t('menu.unarchive') : t('menu.archive')}
                            onClick={() => toggleFlag(s, 'archived')}
                          >
                            <Icon name="archive" size={13} />
                          </button>
                          <button
                            type="button"
                            className="mini-btn del"
                            title={t('menu.delete')}
                            onClick={() => setConfirmDelete(s)}
                          >
                            <Icon name="trash" size={13} />
                          </button>
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              </li>
            )
          ))}
          {filtered.length === 0 && <li className="empty-tip">{t('shell.empty')}</li>}
        </ul>

        {user && (
          <div className="trash-box">
            <button
              type="button"
              className="trash-toggle"
              onClick={() => setTrashOpen((v) => !v)}
            >
              <Icon name="archive" size={13} />
              {t('trash.title')}
              <span className="group-count">{trash.length}</span>
              <Icon name={trashOpen ? 'chevronUp' : 'chevronDown'} size={12} className="caret-icon" />
            </button>
            {trashOpen && trash.length === 0 && (
              <p className="trash-empty">{t('trash.empty')}</p>
            )}
            {trashOpen && trash.length > 0 && (
              <ul className="group-items">
                {trash.map((s) => (
                  <li key={s.id}>
                    <div className="session-row trash-row">
                      <span className="title">{s.title}</span>
                      {daysLeft(s.deleted_at) !== null && (
                        <span className="trash-days">{t('trash.daysLeft').replace('{n}', daysLeft(s.deleted_at))}</span>
                      )}
                      <div className="sess-actions always">
                        <button
                          type="button"
                          className="mini-btn"
                          title={t('trash.restore')}
                          onClick={() => doRestore(s)}
                        >
                          <Icon name="refresh" size={13} />
                        </button>
                        <button
                          type="button"
                          className="mini-btn del"
                          title={t('trash.purge')}
                          onClick={() => doPurge(s)}
                        >
                          <Icon name="trash" size={13} />
                        </button>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="sidebar-user">
          {user ? (
            <div className="user-menu up" ref={userMenuRef}>
              <button
                type="button"
                className="sidebar-user-btn"
                onClick={() => setMenuOpen((v) => !v)}
              >
                <Avatar name={user.name} size={26} />
                <span className="sidebar-user-name">{user.name}</span>
                <Icon name="chevronUp" size={13} className="caret-icon" />
              </button>
              {menuOpen && (
                <div className="menu up">
                  <div className="menu-head">
                    <Avatar name={user.name} size={34} />
                    <div>
                      <div className="menu-name">{user.name}</div>
                      <div className="menu-sub">{user.employee_no} · {user.role === 'admin' ? t('settings.roleAdmin') : user.role}</div>
                    </div>
                  </div>
                  <button type="button" className="menu-item" onClick={() => { setSettingsOpen(true); setMenuOpen(false) }}>
                    <Icon name="settings" size={15} />
                    <span>{t('shell.settings')}</span>
                  </button>
                  {user.role === 'admin' && (
                    <button type="button" className="menu-item" onClick={() => { navigate('admin/overview'); setMenuOpen(false) }}>
                      <Icon name="shield" size={15} />
                      <span>{t('shell.admin')}</span>
                    </button>
                  )}
                  <button type="button" className="menu-item danger" onClick={doLogout}>
                    <Icon name="logout" size={15} />
                    <span>{t('shell.logout')}</span>
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="guest-bar">
              <button type="button" className="sidebar-login" onClick={() => setShowLogin(true)}>
                {t('shell.login')}
              </button>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setSettingsOpen(true)}
                title={t('shell.settings')}
                aria-label={t('shell.settings')}
              >
                <Icon name="settings" size={15} />
              </button>
            </div>
          )}
        </div>

        </>)}

        </aside>

        {sidebarOpen && <div className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} />}
        <button
          type="button"
          className="sidebar-toggle"
          onClick={() => setSidebarOpen((v) => !v)}
          aria-label={t('panel.toggleNav')}
          title={t('panel.toggleNav')}
        >
          <Icon name={sidebarOpen ? 'close' : 'panelLeft'} size={16} />
        </button>

        <div className="resizer" style={{ left: width - 3 }} onMouseDown={() => { dragging.current = true }} />

      <main className="main">
        <div className="chat-header">
          {editingTitle ? (
            <input
              className="title-input"
              autoFocus
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={() => saveTitle(titleDraft)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') saveTitle(titleDraft)
                if (e.key === 'Escape') setEditingTitle(false)
              }}
            />
          ) : (
            <h1
              className="chat-title"
              title={t('chat.clickRename')}
              onClick={() => {
                setTitleDraft(sessionTitle || t('shell.untitled'))
                setEditingTitle(true)
              }}
            >
              {sessionTitle || t('shell.untitled')}
            </h1>
          )}
          <span className="chat-meta">
            {sessions.find((s) => s.id === currentId)?.turn_count ?? 0} {t('shell.turns')}
            {user ? '' : ` · ${t('shell.guest')}`}
          </span>
          <div className="chat-header-right">
            <span className="clinical-badge">{t('chat.clinicalRef')}</span>
            <button
              type="button"
              className="icon-btn"
              onClick={handleExportPdf}
              title={t('chat.exportPdf')}
              disabled={!messages.length}
            >
              <Icon name="printer" size={16} />
            </button>
            <button
              type="button"
              className="icon-btn"
              onClick={handleShare}
              title={t('chat.share')}
              disabled={!messages.length}
            >
              <Icon name="share" size={16} />
            </button>
          </div>
        </div>


        {degraded && (
          <div className="banner">{t('chat.degradedBanner')}</div>
        )}

        {true && (
          <>
            <div className="messages" ref={messagesRef} onScroll={onMessagesScroll}>
              {messages.length === 0 && (
                <Hero variant="inline" onAsk={(q) => send(q)} />
              )}

              {messages.map((ev, idx) => {
                // 摘要事件：渲染成一条轻量分隔线，而不是当成回答
                if (ev.type === 'summary') {
                  return (
                    <div className="summary-divider" key={ev.id}>
                      <span>{t('summary.compressed').replace('{n}', ev.payload?.turns ?? '')}</span>
                    </div>
                  )
                }
                if (ev.type === 'user') {
                  return (
                    <div
                      className="turn user"
                      key={ev.id}
                      id={`turn-${ev.id}`}
                      data-index={idx}
                      ref={(node) => { if (node) heightsRef.current[ev.id] = node.offsetHeight }}
                    >
                      <span className="who">{t('chat.you')}</span>
                      <div className="bubble">{ev.payload?.text}</div>
                    </div>
                  )
                }
                const result = ev.payload || {}
                const meta = result.meta || {}

                return (
                  <div className="turn assistant" key={ev.id} id={`turn-${ev.id}`} data-index={idx}>
                    <span className="who">{t('chat.assistant')} · {meta.model_version}</span>
                    <div className="bubble">
                      {renderAnswer(result)}
                      {result.risk?.triggered && (
                        <div className={`risk-card ${result.risk.band === '高风险' ? 'high' : result.risk.band === '中风险' ? 'mid' : 'low'}`}>
                          <span className="risk-title">{t('risk.title')}</span>
                          <span className="risk-value">{Math.round(result.risk.prob * 100)}%</span>
                          <span className="risk-band">{result.risk.band}</span>
                          <span className="risk-note">{t('risk.note')}</span>
                        </div>
                      )}

                      <div className="msg-actions">
                        <button
                          type="button"
                          className="link-btn"
                          onClick={() => { setEvidence(result); setTab('evidence'); setPanelOpen(true) }}
                        >
                          {t('chat.evidenceBtn')} {result.citations?.length ?? 0}
                        </button>
                        <button
                          type="button"
                          className={`icon-action${copiedId === ev.id ? ' ok' : ''}`}
                          title={copiedId === ev.id ? t('msg.copied') : t('msg.copy')}
                          aria-label={t('msg.copy')}
                          onClick={() => {
                            navigator.clipboard?.writeText(result.answer || '')
                            setCopiedId(ev.id)
                            setTimeout(() => setCopiedId((c) => (c === ev.id ? null : c)), 1600)
                          }}
                        >
                          <Icon name={copiedId === ev.id ? 'check' : 'copy'} size={14} />
                        </button>
                        {isLastAssistant(ev) && (
                          <button
                            type="button"
                            className="icon-action"
                            title={t('msg.regenerate')}
                            aria-label={t('msg.regenerate')}
                            disabled={busy}
                            onClick={() => regenerate()}
                          >
                            <Icon name="refresh" size={14} />
                          </button>
                        )}
                        {meta.stopped && (
                          <>
                            <span className="stopped-tag">
                              {meta.partial ? t('msg.stoppedPartial') : t('msg.stopped')}
                            </span>
                            <button
                              type="button"
                              className="link-btn"
                              onClick={() => {
                                const q = messages.filter((m) => m.type === 'user').slice(-1)[0]
                                setInput(q?.payload?.text || '')
                                requestAnimationFrame(() => {
                                  inputRef.current?.focus()
                                  inputRef.current?.select()
                                })
                              }}
                            >
                              {t('msg.editQuestion')}
                            </button>
                          </>
                        )}
                        <span className="latency">
                          {meta.latency_ms ? `${(meta.latency_ms / 1000).toFixed(1)} s` : '—'}
                          {meta.usage?.total_tokens ? ` · ${meta.usage.total_tokens} tokens` : ''}
                        </span>
                      </div>
                    </div>
                  </div>
                )
              })}

              {busy && (
                <div className="turn assistant">
                  <span className="who">{t('chat.assistant')} · {t('chat.generating')}</span>
                  <div className="bubble">
                    {streaming?.retrieval && (
                      <p className="stream-meta">
                        {t('chat.retrievedMeta')
                          .replace('{e}', streaming.retrieval.entities?.length || 0)
                          .replace('{g}', streaming.retrieval.graph_paths?.length || 0)
                          .replace('{p}', streaming.retrieval.papers?.length || 0)}
                      </p>
                    )}
                    <div className="answer markdown">
                      {streaming?.text ? (
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{normalizePlainAnswer(streaming.text)}</ReactMarkdown>
                      ) : null}
                      <span className="caret">▍</span>
                    </div>
                  </div>
                </div>
              )}
              <div ref={bottomRef} />
              <TurnNav turns={turnList} activeTurn={activeTurn} onJump={jumpTo} />
            </div>

            {pendingDeid && (
              <div className="deid">
                <strong>{t('deid.title')}</strong>
                <ul>{pendingDeid.spans.map((s, i) => <li key={i}>{s.text} → {s.suggestion}</li>)}</ul>
                <div className="deid-actions">
                  <button type="button" onClick={() => setPendingDeid(null)}>{t('dlg.cancel')}</button>
                  <button type="button" className="primary" onClick={() => send(pendingDeid.question, true)}>
                    {t('deid.confirm')}
                  </button>
                </div>
              </div>
            )}

            {error && (
              <div className="error" role="alert">
                <span>{error}</span>
                <button
                  type="button"
                  className="error-close"
                  onClick={() => setError('')}
                  aria-label={t('chat.dismissError')}
                  title={t('chat.dismissError')}
                >
                  <Icon name="close" size={13} />
                </button>
              </div>
            )}

            <div className="composer-wrap">
              {patient && patientBadges(patient).length > 0 && (
                <div className="patient-bar">
                  <span className="pb-title">{t('patient.barLabel')}</span>
                  <div className="pb-tags">
                    {patientBadges(patient).map((b) => <span key={b} className="pb-tag">{b}</span>)}
                  </div>
                  <div className="pb-actions">
                    <button type="button" className="link-btn" onClick={() => setPatientOpen(true)}>{t('patient.edit')}</button>
                    <button
                      type="button"
                      className="link-btn muted"
                      onClick={() => {
                        setPatient(null)
                        localStorage.removeItem('qa.patient')
                      }}
                    >
                      {t('patient.clear')}
                    </button>
                  </div>
                </div>
              )}
              <div className="composer">
                <button
                  type="button"
                  className={`patient-btn${patient ? ' on' : ''}`}
                  onClick={() => setPatientOpen(true)}
                  title={t('patient.title')}
                >
                  {t('patient.title')}
                  {patient && <span className="dot" />}
                </button>
                <textarea
                  ref={inputRef}
                  value={input}
                  rows={1}
                  placeholder={t('composer.placeholder')}
                  onChange={(e) => {
                    setInput(e.target.value)
                    e.target.style.height = 'auto'
                    e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() }
                  }}
                />
                <ModelMenu
                  value={model}
                  onChange={(v) => {
                    setModel(v)
                    localStorage.setItem('qa.model', v)
                  }}
                />
                {busy ? (
                  <button type="button" className="stop-btn" onClick={stopGeneration}>
                    <span className="stop-square" />
                    {t('composer.stop')}
                    <kbd>Esc</kbd>
                  </button>
                ) : (
                  <button
                    type="button"
                    className="send-btn"
                    disabled={!input.trim()}
                    onClick={() => send()}
                    aria-label={t('composer.send')}
                    title={t('composer.send')}
                  >
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
                         stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"
                         strokeLinejoin="round">
                      <path d="M12 19V5M6 11l6-6 6 6" />
                    </svg>
                  </button>
                )}
              </div>
              <p className="composer-hint">{t('composer.hint')}</p>
            <p className="composer-disclaimer" role="note">{t('composer.disclaimer')}</p>
            </div>
          </>
        )}

      </main>

      {!panelOpen && (
        <aside className="panel-rail">
          <button
            type="button"
            className="icon-btn"
            onClick={() => setPanelOpen(true)}
            title={t('panel.togglePanel')}
          >
            <Icon name="panelLeft" size={15} />
          </button>
        </aside>
      )}

      {panelOpen && (
        <aside className="right-panel">
          <div className="panel-head">
            {PANEL_TABS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`panel-tab${tab === item.id ? ' active' : ''}`}
                onClick={() => setTab(item.id)}
              >
                <Icon name={item.icon} size={14} />
                {t(item.labelKey)}
              </button>
            ))}
            <button
              type="button"
              className="icon-btn panel-close"
              onClick={() => setPanelOpen(false)}
              title={t('panel.hide')}
            >
              <Icon name="panelRight" size={15} />
            </button>
          </div>
          <div className="panel-body">
        {tab === 'evidence' && (
          <div className="panel">
            {!shownEvidence ? (
              <div className="panel-empty">
                <p>{t('ev.empty')}</p>
                <p className="hint">{t('ev.emptyHint')}</p>
              </div>
            ) : (
              <>
                <section>
                  <h3>{t('ev.entities')}</h3>
                  {shownEvidence.entities?.length
                    ? (
                      <div className="evidence-chips">
                        {shownEvidence.entities.map((e) => (
                          <button
                            key={e.text}
                            type="button"
                            className="entity-chip"
                            title={t('ev.inspectKg')}
                            onClick={() => {
                              setKgFocus({ node: e.node, ts: Date.now() })
                              setTab('source')
                            }}
                          >
                            <span>{e.text}{e.text !== e.node ? ` → ${e.node}` : ''}</span>
                            {lang === 'en' && e.name_en ? <span className="term-en">({e.name_en})</span> : null}
                          </button>
                        ))}
                      </div>
                    )
                    : <p className="hint">{t('ev.noEntity')}</p>}
                </section>
                {shownEvidence.risk && !shownEvidence.risk.triggered && shownEvidence.risk.missing_slots?.length > 0 && (
                  <section className="ev-risk-missing">
                    <div className="ev-risk-row">
                      <span>
                        {t('ev.riskMissing')}{' '}
                        <strong>
                          {shownEvidence.risk.missing_slots
                            .map((k) => (RISK_SLOT_LABEL_KEYS[k] ? t(RISK_SLOT_LABEL_KEYS[k]) : k))
                            .join('、')}
                        </strong>
                      </span>
                      <button type="button" className="link-btn" onClick={() => setPatientOpen(true)}>
                        {t('ev.fillPatient')}
                      </button>
                    </div>
                  </section>
                )}
                <section>
                  <h3>{t('ev.paths')}</h3>
                  {shownEvidence.graph_paths?.length
                    ? (
                      <ul>
                        {shownEvidence.graph_paths.map((p, i) => {
                          const index = (shownEvidence.papers?.length || 0) + i + 1
                          return (
                            <li key={i} className={activeCite === index ? 'cite-hit' : ''}>
                              <span className="cite">[{index}]</span>
                              {p.from}{lang === 'en' && p.from_en ? ` (${p.from_en})` : ''} —{lang === 'en' && p.relation_en ? p.relation_en : p.relation}→ {p.to}{lang === 'en' && p.to_en ? ` (${p.to_en})` : ''}
                            </li>
                          )
                        })}
                      </ul>
                    )
                    : <p className="hint">{t('ev.none')}</p>}
                </section>
                <section>
                  <h3>{t('ev.papers')}</h3>
                  {shownEvidence.papers?.length
                    ? (
                      <ul>
                        {shownEvidence.papers.map((p, i) => (
                          <li key={p.id}>
                            <span className="cite">[{i + 1}]</span>
                            <span className="score" title={t('ev.scoreHint')}>{p.score}</span>
                            {p.title}
                          </li>
                        ))}
                      </ul>
                    )
                    : <p className="hint">{t('ev.noPapers')}</p>}
                </section>
                <section>
                  <h3>{t('ev.coding')}</h3>
                  {(shownEvidence.icd10?.length || shownEvidence.icd11?.length || shownEvidence.snomed?.length) ? (
                    <ul className="coding-list">
                      {(shownEvidence.icd10 || []).map((m) => (
                        <li key={`10-${m.code}`}>
                          <span className="coding-sys">{m.system || 'ICD-10'}</span>
                          <code className="coding-code">{m.code}</code>
                          <span className="coding-term">{m.title}</span>
                        </li>
                      ))}
                      {(shownEvidence.icd11 || []).map((m) => (
                        <li key={`11-${m.code}-${m.term}`}>
                          <span className="coding-sys">ICD-11</span>
                          <code className="coding-code">{m.code}</code>
                          <span className="coding-term">{m.title}</span>
                        </li>
                      ))}
                      {(shownEvidence.snomed || []).map((s) => (
                        <li key={`sn-${s.concept_id}`}>
                          <span className="coding-sys">SNOMED</span>
                          <code className="coding-code">{s.concept_id}</code>
                          <span className="coding-term">{s.term} · {s.preferred}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="hint">{t('ev.noCoding')}</p>
                  )}
                </section>
                <section>
                  <h3>{t('ev.thisTurn')}</h3>
                  <ul>
                    <li>{t('ev.query')}：{shownEvidence.meta?.rewritten_query || t('ev.sameQuery')}</li>
                    <li>{t('ev.rewrite')}：{shownEvidence.meta?.rewrite_method || t('ev.notTriggered')}（{t('ev.confidence')} {shownEvidence.meta?.rewrite_confidence ?? '—'}）</li>
                    <li>{t('ev.kb')}：{shownEvidence.meta?.kb_version}</li>
                  </ul>
                </section>
              </>
            )}
          </div>
        )}

        {tab === 'source' && (
          <div className="panel">
            {statsLoading && <p className="hint">{t('src.loading')}</p>}
            {stats ? (
              <>
                <h3>{t('src.kb')}</h3>
                <dl className="kv">
                  <dt>{t('src.kg')}</dt>
                  <dd>{stats.kg_nodes} {t('src.nodes')} / {stats.kg_edges} {t('src.rels')}
                    {stats.kg_relation_types ? ` (${stats.kg_relation_types} ${t('src.relTypes')})` : ''}</dd>
                  <dt>{t('src.papers')}</dt><dd>{stats.papers} {t('src.abstracts')}</dd>
                  <dt>SNOMED</dt>
                  <dd>{stats.snomed ? `${stats.snomed}` : t('src.notConnectedGps')}</dd>
                  <dt>ICD-11</dt>
                  <dd>{stats.icd11 ? `${stats.icd11}` : t('src.notConnectedWho')}</dd>
                  <dt>{t('src.kbVersion')}</dt><dd>{stats.kb_version}</dd>
                  <dt>{t('src.sessions')}</dt><dd>{sessions.length}</dd>
                </dl>

                <h3>{t('kg.title')}</h3>
                <KnowledgeGraph initialNode={kgFocus?.node || kgCenter} focusKey={kgFocus?.ts} />
                <p className="hint">
                  <a href="/figures/kg.png" target="_blank" rel="noreferrer">{t('kg.static')}</a>
                </p>

                <h3>{t('kb.title')}</h3>
                <form
                  className="kb-search"
                  onSubmit={async (e) => {
                    e.preventDefault()
                    const q = kbQuery.trim()
                    if (!q || kbBusy) return
                    setKbBusy(true)
                    try {
                      const [nodes, papers] = await Promise.all([
                        kgSearch(q, 10).catch(() => ({ items: [] })),
                        paperSearch(q, 5).catch(() => ({ items: [] })),
                      ])
                      setKbNodes(nodes.items || [])
                      setKbPapers(papers.items || [])
                    } finally {
                      setKbBusy(false)
                    }
                  }}
                >
                  <input
                    value={kbQuery}
                    placeholder={t('kb.placeholder')}
                    onChange={(e) => setKbQuery(e.target.value)}
                  />
                  <button type="submit" className="primary" disabled={kbBusy || !kbQuery.trim()}>
                    {kbBusy ? '…' : t('kb.search')}
                  </button>
                </form>

                {kbNodes.length > 0 && (
                  <>
                    <h4 className="kb-sub">{t('kb.nodes')}</h4>
                    <ul className="kb-list">
                      {kbNodes.map((n) => (
                        <li key={n.node}>
                          <button
                            type="button"
                            className="entity-link"
                            title={t('ev.inspectKg')}
                            onClick={() => setKgFocus({ node: n.node, ts: Date.now() })}
                          >
                            <strong>{n.node}</strong>
                            {n.name_en ? <span className="term-en"> ({n.name_en})</span> : null}
                          </button>
                          <span className="kb-meta">{t('kb.degree')} {n.degree}</span>
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                {kbPapers.length > 0 && (
                  <>
                    <h4 className="kb-sub">{t('kb.papers')}</h4>
                    <ul className="kb-list">
                      {kbPapers.map((p) => (
                        <li key={p.id}>
                          <span className="score">{p.score}</span>
                          {p.title}
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                <h3>{t('src.sources')}</h3>
                <dl className="kv">
                  <dt>{t('src.kg')}</dt><dd>{t('src.kgDesc')}</dd>
                  <dt>{t('src.papers')}</dt><dd>{t('src.papersDesc')}</dd>
                  <dt>{t('src.generation')}</dt>
                  <dd>{stats.llm_available ? 'DeepSeek (deepseek-flash)' : t('src.extractive')}</dd>
                  <dt>ICD-11</dt>
                  <dd>{stats.icd11 ? `${stats.icd11}` : t('src.notConnectedWho')}</dd>
                  <dt>ICD-10</dt>
                  <dd>{stats.icd10 ? `${stats.icd10}` : '—'}</dd>
                </dl>
                <p className="hint">{stats.note}</p>
              </>
            ) : (!statsLoading && <p className="hint">{t('src.none')}</p>)}
          </div>
        )}
          </div>
        </aside>
      )}

      {confirmDelete && (
        <ConfirmDialog
          title={t('dlg.deleteTitle')}
          message={`「${confirmDelete.title}」${t('dlg.deleteMsg')}`}
          confirmText={t('dlg.delete')}
          danger
          onCancel={() => setConfirmDelete(null)}
          onConfirm={async () => {
            const target = confirmDelete
            setConfirmDelete(null)
            if (!user) {
              await removeLocalSession(target.id).catch(() => {})
            } else if ((target.turn_count || 0) === 0) {
              await purgeSession(target.id).catch(() => {})
            } else {
              await deleteSession(target.id).catch(() => {})
              await loadTrash()
            }
            const rest = sessions.filter((x) => x.id !== target.id)
            setSessions(rest)
            if (target.id === currentId) {
              if (rest.length > 0) {
                setCurrentId(rest[0].id)
                setMessages([])
              } else {
                setCurrentId(null)
                setMessages([])
                if (!user) {
                  const now = Date.now()
                  const iso = new Date(now).toISOString()
                  const id = newLocalId()
                  await saveLocalSession({ id, title: '新对话', events: [], updatedAt: now, created_at: iso, last_active: iso }).catch(() => {})
                  setSessions([{ id, title: '新对话', turn_count: 0, created_at: iso, last_active: iso }])
                  setLocalId(id)
                  setCurrentId(id)
                } else {
                  const created = await createSession('新对话').catch(() => null)
                  if (created) {
                    setSessions([created])
                    setCurrentId(created.id)
                  }
                }
              }
            }
          }}
        />
      )}

        {helpOpen && (
          <div
            ref={helpPopRef}
            className="shortcut-pop"
            style={{ top: helpPos.top, left: helpPos.left }}
          >
            <h4>{t('toolbar.help')}</h4>
            <dl>
              <dt><kbd>Enter</kbd></dt><dd>{t('help.send')}</dd>
              <dt><kbd>Shift+Enter</kbd></dt><dd>{t('help.newline')}</dd>
              <dt><kbd>Esc</kbd></dt><dd>{t('help.stop')}</dd>
              <dt><kbd>{t('settings.dblclick')}</kbd></dt><dd>{t('help.rename')}</dd>
              <dt><kbd>{t('settings.rightclick')}</kbd></dt><dd>{t('help.menu')}</dd>
            </dl>
          </div>
        )}

        {ctxMenu && (
        <div
          ref={ctxMenuRef}
          className="ctx-menu"
          style={{ left: ctxMenu.x, top: ctxMenu.y }}
        >
          {ctxMenu.session.deleted_at ? (
            <>
              <button type="button" onClick={() => doRestore(ctxMenu.session)}>
                <Icon name="refresh" size={14} />
                {t('trash.restore')}
              </button>
              <button type="button" className="danger" onClick={() => doPurge(ctxMenu.session)}>
                <Icon name="trash" size={14} />
                {t('trash.purge')}
              </button>
            </>
          ) : (
          <>
          <button type="button" onClick={() => toggleFlag(ctxMenu.session, 'pinned')}>
            <Icon name={ctxMenu.session.pinned ? 'unpin' : 'pin'} size={14} />
            {ctxMenu.session.pinned ? t('menu.unpin') : t('menu.pin')}
          </button>
          <button type="button" onClick={() => toggleFlag(ctxMenu.session, 'archived')}>
            <Icon name={ctxMenu.session.archived ? 'unarchive' : 'archive'} size={14} />
            {ctxMenu.session.archived ? t('menu.unarchive') : t('menu.archive')}
          </button>
          <button
            type="button"
            onClick={() => {
              switchSession(ctxMenu.session.id)
              setTitleDraft(ctxMenu.session.title)
              setEditingTitle(true)
              setCtxMenu(null)
            }}
          >
            <Icon name="sliders" size={14} />
            {t('menu.rename')}
          </button>
          <button
            type="button"
            className="danger"
            onClick={() => { setConfirmDelete(ctxMenu.session); setCtxMenu(null) }}
          >
            <Icon name="trash" size={14} />
            {t('menu.delete')}
          </button>
          </>
          )}
        </div>
      )}

      {shareInfo && (
        <div className="modal-mask" onClick={() => setShareInfo(null)}>
          <div className="modal share-modal" onClick={(e) => e.stopPropagation()}>
            <h3>{t('chat.share')}</h3>
            <p className="hint">{t('share.hint')}</p>
            <input className="share-url" readOnly value={shareInfo.url} onFocus={(e) => e.target.select()} />
            {shareList.length > 0 && (
              <ul className="share-list">
                {shareList.map((it) => (
                  <li key={it.token}>
                    <span className="sl-url">{it.url.slice(0, 24)}…</span>
                    <span className="sl-meta">{t('share.views')} {it.views}</span>
                    <button
                      type="button"
                      className="link-btn"
                      onClick={async () => {
                        await revokeShare(it.token).catch(() => {})
                        setShareList((prev) => prev.filter((x) => x.token !== it.token))
                      }}
                    >
                      {t('share.revoke')}
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="modal-actions">
              <button
                type="button"
                className="ghost"
                onClick={() => {
                  navigator.clipboard?.writeText(shareInfo.url)
                  setShareCopied(true)
                  setTimeout(() => setShareCopied(false), 1600)
                }}
              >
                {shareCopied ? t('share.copied') : t('share.copy')}
              </button>
              <button type="button" className="primary" onClick={() => setShareInfo(null)}>
                {t('share.done')}
              </button>
            </div>
          </div>
        </div>
      )}

      {patientOpen && (
        <PatientDialog
          value={patient}
          onClose={() => setPatientOpen(false)}
          onSave={(v) => {
            setPatient(v)
            if (v) localStorage.setItem('qa.patient', JSON.stringify(v))
            else localStorage.removeItem('qa.patient')
            setPatientOpen(false)
          }}
        />
      )}

      {settingsOpen && (
          <SettingsDialog
            user={user}
            sessions={sessions}
            onClose={() => setSettingsOpen(false)}
            confirm={askConfirm}
            onRefresh={() => { setSessions([]); setMessages([]) }}
            onLogout={doLogout}
            onModelChange={(m) => setModel(m)}
            onMaxTokensChange={(v) => { maxTokensRef.current = v }}
          />
        )}

    </div>

    <div className="print-only">
      <PrintView
        sessionTitle={sessionTitle}
        messages={messages}
        user={user}
        created={sessions.find((s) => s.id === currentId)?.created_at}
      />
    </div>
    </>
  )
}
