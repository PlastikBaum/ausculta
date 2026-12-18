// 自动化演示 v2：登出 → 登录 → 3 个真实场景会话（等生成结束，等标题生成）→ 截图
import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'

const origin = process.argv[2] || 'http://localhost:8090'
const outDir = process.argv[3] || 'D:\\学习资料\\实验课\\大数据分析\\experiment2\\reports\\figures'
mkdirSync(outDir, { recursive: true })

const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
const port = 9362
const proc = spawn(chrome, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars',
  `--remote-debugging-port=${port}`,
  '--user-data-dir=D:\\dshWorkspace\\_shot\\profDemo-' + Date.now(),
  '--window-size=1440,900',
  'about:blank',
], { stdio: 'ignore' })

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let id = 0
const pending = new Map()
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
const call = (ws, method, params = {}) => new Promise((resolve, reject) => {
  const mid = ++id
  pending.set(mid, { resolve, reject })
  ws.send(JSON.stringify({ id: mid, method, params }))
})
const evaluate = async (ws, expression) => {
  const r = await call(ws, 'Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.text)
  return r.result.value
}
async function shot(ws, name) {
  const { data } = await call(ws, 'Page.captureScreenshot', { format: 'png' })
  writeFileSync(`${outDir}\\${name}`, Buffer.from(data, 'base64'))
  console.log('截图:', name)
}

const QUESTIONS = [
  '65 岁男性，高血压合并 2 型糖尿病，血压 150/95 mmHg，起始降压方案怎么选？',
  '房颤患者 CHA2DS2-VASc 评分 3 分，抗凝治疗如何选择？',
  '射血分数降低的心衰患者，四联疗法包括哪些药物？',
]

try {
  const ws = new WebSocket(await wsUrl())
  await new Promise((r) => ws.addEventListener('open', r, { once: true }))
  ws.addEventListener('message', (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id)
      pending.delete(m.id)
      m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result)
    }
  })
  await call(ws, 'Page.enable')
  await call(ws, 'Runtime.enable')

  // 1) 打开站点（新 profile → 访客态），截图登录页
  await call(ws, 'Page.navigate', { url: origin })
  await sleep(3000)
  await evaluate(ws, `(async () => {
    const entry = document.querySelector('.sidebar-login')
    if (entry) entry.click()
    await new Promise(r => setTimeout(r, 700))
  })()`)
  await shot(ws, 'ui_login.png')

  // 2) 登录 doctor01
  const logged = await evaluate(ws, `(async () => {
    const inputs = document.querySelectorAll('.login-card input')
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
    setter.call(inputs[0], 'doctor01'); inputs[0].dispatchEvent(new Event('input', { bubbles: true }))
    setter.call(inputs[1], 'Doctor@1234'); inputs[1].dispatchEvent(new Event('input', { bubbles: true }))
    await new Promise(r => setTimeout(r, 300))
    document.querySelector('.login-card button[type=submit]').click()
    await new Promise(r => setTimeout(r, 3500))
    return !!document.querySelector('.composer textarea')
  })()`)
  console.log('登录成功:', logged)

  // 3) 逐题新建会话 → 提问 → 等生成结束 → 等标题生成
  for (let i = 0; i < QUESTIONS.length; i++) {
    const q = QUESTIONS[i]
    const res = await evaluate(ws, `(async () => {
      const btn = [...document.querySelectorAll('button')].find(b => (b.innerText || '').includes('新建会话'))
      if (btn) btn.click()
      await new Promise(r => setTimeout(r, 1500))
      const ta = document.querySelector('.composer textarea')
      if (!ta) return { why: 'no textarea' }
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set
      setter.call(ta, ${JSON.stringify(q)})
      ta.dispatchEvent(new Event('input', { bubbles: true }))
      await new Promise(r => setTimeout(r, 500))
      ta.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', bubbles: true }))
      // 等“停止生成”消失
      let lastLen = -1, stable = 0
      for (let k = 0; k < 120; k++) {
        await new Promise(r => setTimeout(r, 1000))
        const busy = [...document.querySelectorAll('button')].some(b => (b.innerText || '').includes('停止生成'))
        const ans = [...document.querySelectorAll('.answer')].map(x => x.innerText).join('')
        if (!busy && ans.length > 0 && ans.length === lastLen) { stable++; if (stable >= 2) break }
        else { stable = 0; lastLen = ans.length }
      }
      await new Promise(r => setTimeout(r, 5000))   // 等标题生成
      return {
        answers: document.querySelectorAll('.answer').length,
        title: document.querySelector('.session-item.active .title')?.innerText || '',
      }
    })()`)
    console.log(`第 ${i + 1} 题:`, JSON.stringify(res))
    if (i === 0) await shot(ws, 'ui_chat_evidence.png')
  }

  // 4) 刷新让标题落位，截会话列表与整体
  await call(ws, 'Page.navigate', { url: origin })
  await sleep(4000)
  await shot(ws, 'ui_sessions.png')
  const titles = await evaluate(ws, `[...document.querySelectorAll('.session-item .title')].map(x => x.innerText.trim())`)
  console.log('会话标题:', JSON.stringify(titles))

  ws.close()
} finally {
  proc.kill()
}
