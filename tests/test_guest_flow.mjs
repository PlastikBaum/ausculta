// 访客链路：直接进入对话页（无门户），空态 → 点示例 → 出答案，且无异常
import { spawn } from 'node:child_process'

const origin = process.argv[2] || 'http://localhost:8090'
const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
const port = 9350

const proc = spawn(chrome, [
  '--headless=new', '--disable-gpu', '--no-first-run',
  `--remote-debugging-port=${port}`,
  '--user-data-dir=D:\\dshWorkspace\\_shot\\profGuest-' + Date.now(),
  'about:blank',
], { stdio: 'ignore' })

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const errors = []
const results = []
const record = (name, ok, detail = '') => {
  results.push(ok)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

async function wsUrl() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
      const p = list.find((t) => t.type === 'page')
      if (p) return p.webSocketDebuggerUrl
    } catch { /* wait */ }
    await sleep(250)
  }
  throw new Error('CDP 未就绪')
}

let id = 0
const pending = new Map()
function call(ws, method, params = {}) {
  return new Promise((resolve, reject) => {
    const mid = ++id
    pending.set(mid, { resolve, reject })
    ws.send(JSON.stringify({ id: mid, method, params }))
  })
}
const evaluate = async (ws, expression) => {
  const r = await call(ws, 'Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.text)
  return r.result.value
}

try {
  const ws = new WebSocket(await wsUrl())
  await new Promise((r) => ws.addEventListener('open', r, { once: true }))
  ws.addEventListener('message', (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id)
      pending.delete(m.id)
      m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result)
    } else if (m.method === 'Runtime.exceptionThrown') {
      errors.push(m.params.exceptionDetails?.exception?.description || 'exception')
    }
  })
  await call(ws, 'Page.enable')
  await call(ws, 'Runtime.enable')

  await call(ws, 'Page.navigate', { url: origin })
  await sleep(4000)

  const shell = await evaluate(ws, `({
    sidebar: !!document.querySelector('.sidebar'),
    overlay: !!document.querySelector('.welcome'),
    inline: !!document.querySelector('.hero-inline'),
    composer: !!document.querySelector('.composer textarea'),
  })`)
  record('刷新后直接进入对话页（侧栏可见、无门户覆盖层）',
    shell.sidebar && !shell.overlay && shell.inline && shell.composer, JSON.stringify(shell))

  const asked = await evaluate(ws, `(async () => {
    const chip = document.querySelector('.hero-chips button')
    if (!chip) return { why: 'no chip' }
    chip.click()
    await new Promise(r => setTimeout(r, 22000))
    return {
      turns: document.querySelectorAll('.messages .turn').length,
      answer: document.querySelectorAll('.answer').length,
      error: document.querySelector('.error')?.innerText || null,
    }
  })()`)
  record('点示例后直接提问并出答案',
    asked.turns >= 2 && asked.answer >= 1 && !asked.error, JSON.stringify(asked))

  record('无未捕获异常', errors.length === 0, errors[0] || '')

  ws.close()
} finally {
  proc.kill()
}

const passed = results.filter(Boolean).length
console.log(`\n合计 ${results.length} 项，通过 ${passed}，失败 ${results.length - passed}`)
process.exit(passed === results.length ? 0 : 1)
