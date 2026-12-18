const BASE = '/api/v1'

async function jsonFetch(url, options = {}) {
  const response = await fetch(`${BASE}${url}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const text = await response.text()
  let data
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    throw new Error(`接口返回的不是 JSON（HTTP ${response.status}）`)
  }
  if (!response.ok) {
    const err = new Error(data?.error?.message || `请求失败（HTTP ${response.status}）`)
    err.code = data?.error?.code
    err.detail = data?.error?.detail
    throw err
  }
  return data
}

export const getHealth = () => jsonFetch('/health')
export const getStats = () => jsonFetch('/stats')
export const listSessions = () => jsonFetch('/sessions')
export const createSession = (title) =>
  jsonFetch('/sessions', { method: 'POST', body: JSON.stringify({ title }) })
export const getEvents = (id, since = 0) =>
  jsonFetch(`/sessions/${id}/events${since ? `?since=${since}` : ''}`)
export const renameSession = (id, title) =>
  jsonFetch(`/sessions/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) })
export const deleteSession = (id) => jsonFetch(`/sessions/${id}`, { method: 'DELETE' })
export const ask = (id, question, deidConfirmed, model, maxTokens) =>
  jsonFetch(`/sessions/${id}/ask`, {
    method: 'POST',
    body: JSON.stringify({ question, deid_confirmed: deidConfirmed, model, max_tokens: maxTokens }),
  })
export const scanDeid = (text) =>
  jsonFetch('/deidentify/scan', { method: 'POST', body: JSON.stringify({ text }) })

// 流式问答：逐事件回调（retrieval / delta / done / failed）
export async function askStream(sessionId, question, deidConfirmed, handlers = {}) {
  const { signal, model, maxTokens } = handlers
  const resp = await fetch(`${BASE}/sessions/${sessionId}/ask/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, deid_confirmed: deidConfirmed, model, max_tokens: maxTokens }),
    signal,
  })
  if (!resp.ok) {
    const text = await resp.text()
    let data = {}
    try { data = JSON.parse(text) } catch { /* 忽略 */ }
    const err = new Error(data?.error?.message || `请求失败（HTTP ${resp.status}）`)
    err.code = data?.error?.code
    err.detail = data?.error?.detail
    throw err
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let done = null

  while (true) {
    const { value, done: finished } = await reader.read()
    if (finished) break
    buffer += decoder.decode(value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop() || ''
    for (const frame of frames) {
      const lines = frame.split('\n')
      let event = 'message'
      let data = ''
      for (const line of lines) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data += line.slice(5).trim()
      }
      if (!data) continue
      let payload
      try { payload = JSON.parse(data) } catch { continue }
      if (event === 'retrieval') handlers.onRetrieval?.(payload)
      else if (event === 'delta') handlers.onDelta?.(payload.text || '')
      else if (event === 'done') { done = payload; handlers.onDone?.(payload) }
      else if (event === 'failed') handlers.onFailed?.(payload)
    }
  }
  return done
}

// ---------------- 鉴权 ----------------
export const login = (employeeNo, password, remember = false) =>
  jsonFetch('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ employee_no: employeeNo, password, remember }),
  })

export const register = (employeeNo, name, password) =>
  jsonFetch('/auth/register', {
    method: 'POST',
    body: JSON.stringify({ employee_no: employeeNo, name, password }),
  })
export const logout = () => jsonFetch('/auth/logout', { method: 'POST' })
export const me = () => jsonFetch('/auth/me')
export const changePassword = (oldPassword, newPassword) =>
  jsonFetch('/auth/password', {
    method: 'POST',
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  })

// 匿名问答：不建服务端会话，历史由调用方保存
export const guestAsk = (question, history, summary, deidConfirmed) =>
  jsonFetch('/ask', {
    method: 'POST',
    body: JSON.stringify({ question, history, summary, deid_confirmed: deidConfirmed }),
  })

// 登录后把本地会话迁移到账号
export const claimSessions = (sessions) =>
  jsonFetch('/sessions/claim', {
    method: 'POST',
    body: JSON.stringify({
      sessions: sessions.map((s) => ({
        client_id: s.id, title: s.title || '访客会话', events: s.events || [],
      })),
    }),
  })

// 匿名的流式问答：与登录版同样的事件流，但不绑定会话
export async function guestAskStream(payload, handlers = {}) {
  const { signal } = handlers
  const resp = await fetch(`${BASE}/ask/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })
  if (!resp.ok) {
    const text = await resp.text()
    let data = {}
    try { data = JSON.parse(text) } catch { /* 忽略 */ }
    const err = new Error(data?.error?.message || `请求失败（HTTP ${resp.status}）`)
    err.code = data?.error?.code
    err.detail = data?.error?.detail
    throw err
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let done = null
  while (true) {
    const chunk = await reader.read()
    if (chunk.done) break
    buffer += decoder.decode(chunk.value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop() || ''
    for (const frame of frames) {
      let event = 'message'
      let data = ''
      for (const line of frame.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data += line.slice(5).trim()
      }
      if (!data) continue
      let parsed
      try { parsed = JSON.parse(data) } catch { continue }
      if (event === 'retrieval') handlers.onRetrieval?.(parsed)
      else if (event === 'delta') handlers.onDelta?.(parsed.text || '')
      else if (event === 'done') { done = parsed; handlers.onDone?.(parsed) }
      else if (event === 'failed') handlers.onFailed?.(parsed)
    }
  }
  return done
}

export const listUsers = () => jsonFetch('/users')
export const createUser = (payload) =>
  jsonFetch('/users', { method: 'POST', body: JSON.stringify(payload) })

export const disableUser = (id, disabled) =>
  jsonFetch(`/users/${id}/disable`, { method: 'POST', body: JSON.stringify({ disabled }) })

export const resetUserPassword = (id) =>
  jsonFetch(`/users/${id}/reset-password`, { method: 'POST' })

export const clearSessions = () => jsonFetch('/sessions', { method: 'DELETE' })
export const exportSessions = () => jsonFetch('/sessions/export')
export const logoutAll = () => jsonFetch('/auth/logout-all', { method: 'POST' })
export const getAudit = (params = '') => jsonFetch(`/audit${params}`)
export const getUsageStats = () => jsonFetch('/stats/usage')
export const getDeidStats = () => jsonFetch('/stats/deid')

export const kgSearch = (q, limit = 20) =>
  jsonFetch(`/kg/search?q=${encodeURIComponent(q)}&limit=${limit}`)

export const paperSearch = (q, topK = 5) =>
  jsonFetch(`/papers/search?q=${encodeURIComponent(q)}&top_k=${topK}`)

export const termLookup = (term) =>
  jsonFetch(`/term/lookup?term=${encodeURIComponent(term)}`)

export const kgNeighbors = (node, depth = 1, limit = 60) =>
  jsonFetch(`/kg/neighbors?node=${encodeURIComponent(node)}&depth=${depth}&limit=${limit}`)

export const cancelAsk = (sessionId) =>
  jsonFetch(`/sessions/${sessionId}/ask/cancel`, { method: 'POST' })

export const patchSession = (id, patch) =>
  jsonFetch(`/sessions/${id}`, { method: 'PATCH', body: JSON.stringify(patch) })

export const listTrash = () => jsonFetch('/sessions?trash=1')
export const restoreSession = (id) => jsonFetch(`/sessions/${id}/restore`, { method: 'POST' })
export const purgeSession = (id) => jsonFetch(`/sessions/${id}/purge`, { method: 'DELETE' })

export const createShare = (id, days = 7) =>
  jsonFetch(`/sessions/${id}/share`, { method: 'POST', body: JSON.stringify({ days }) })
export const getShared = (token) => jsonFetch(`/share/${token}`)

export const getTrend = (days = 7) => jsonFetch(`/stats/trend?days=${days}`)
export const getDevices = () => jsonFetch('/auth/devices')

export const listShares = (id) => jsonFetch(`/sessions/${id}/shares`)
export const revokeShare = (token) => jsonFetch(`/share/${token}`, { method: 'DELETE' })
