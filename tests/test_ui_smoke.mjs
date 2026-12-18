// UI 冒烟测试：真实 Chrome 渲染 + 模拟点击，检查控制台无错误与关键元素存在
// 用法: node tests/test_ui_smoke.mjs http://localhost:8090
import { spawn } from 'node:child_process'

const origin = process.argv[2] || 'http://localhost:8090'
const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
const port = 9340

const results = []
const record = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`)
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const proc = spawn(chrome, [
  '--headless=new', '--disable-gpu', '--no-first-run',
  `--remote-debugging-port=${port}`,
  '--user-data-dir=D:\\dshWorkspace\\_shot\\profUiTest',
  'about:blank',
], { stdio: 'ignore' })

async function wsUrl() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
      const p = list.find((t) => t.type === 'page')
      if (p) return p.webSocketDebuggerUrl
    } catch { /* 等待启动 */ }
    await sleep(250)
  }
  throw new Error('CDP 未就绪')
}

let msgId = 0
const pending = new Map()
const consoleErrors = []

function call(ws, method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++msgId
    pending.set(id, { resolve, reject })
    ws.send(JSON.stringify({ id, method, params }))
  })
}

const evaluate = async (ws, expression) => {
  const r = await call(ws, 'Runtime.evaluate', {
    expression, awaitPromise: true, returnByValue: true,
  })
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
      return
    }
    if (m.method === 'Runtime.exceptionThrown') {
      consoleErrors.push(m.params.exceptionDetails?.exception?.description || 'exception')
    }
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
      consoleErrors.push(m.params.args.map((a) => a.value ?? a.description).join(' '))
    }
  })

  await call(ws, 'Page.enable')
  await call(ws, 'Runtime.enable')

  // 登录
  await call(ws, 'Page.navigate', { url: origin })
  await sleep(2500)
  const loginStatus = await evaluate(ws, `fetch('/api/v1/auth/login',{
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({employee_no:'admin', password:'Admin@1234', remember:true})
  }).then(r => r.status)`)
  record('登录接口 200', loginStatus === 200, `status=${loginStatus}`)

  await call(ws, 'Page.navigate', { url: origin })
  await sleep(5000)

  const shell = await evaluate(ws, `({
    sidebar: !!document.querySelector('.sidebar'),
    messages: document.querySelectorAll('.turn').length,
    composer: !!document.querySelector('.composer textarea'),
    panel: !!document.querySelector('.right-panel'),
  })`)
  record('主界面渲染（侧栏/消息/输入区/依据面板）',
    shell.sidebar && shell.messages > 0 && shell.composer && shell.panel,
    JSON.stringify(shell))

  // 证据面板默认显示
  const evidence = await evaluate(ws, `({
    entity: document.querySelector('.panel-body')?.innerText.includes('实体'),
    cits: document.querySelectorAll('.cite-inline').length,
  })`)
  record('检索依据默认展示 + 引用角标', evidence.entity && evidence.cits > 0,
    `cites=${evidence.cits}`)

  // 模型菜单
  const menu = await evaluate(ws, `(async () => {
    const b = document.querySelector('.model-trigger')
    if (!b) return { ok: false, why: 'no trigger' }
    b.click()
    await new Promise(r => setTimeout(r, 500))
    return { ok: !!document.querySelector('.model-list'), items: document.querySelectorAll('.model-item').length }
  })()`)
  record('模型菜单可展开', menu.ok === true, JSON.stringify(menu))

  // 分享按钮
  const share = await evaluate(ws, `(async () => {
    const b = [...document.querySelectorAll('.icon-btn')].find(x => (x.title||'').includes('分享'))
    if (!b) return { ok:false, why:'no share btn' }
    b.click()
    await new Promise(r => setTimeout(r, 1500))
    const inp = document.querySelector('.share-url')
    return { ok: !!inp, url: inp ? inp.value : null }
  })()`)
  record('分享链接可生成', share.ok === true, share.url || JSON.stringify(share))

  // 只读分享页
  if (share.url) {
    await call(ws, 'Page.navigate', { url: share.url })
    await sleep(3000)
    const pub = await evaluate(ws, `({
      title: document.querySelector('.share-head h1')?.innerText || '',
      q: document.querySelectorAll('.share-q').length,
      composer: !!document.querySelector('.composer'),
    })`)
    record('只读分享页渲染且无输入框', pub.q > 0 && !pub.composer,
      `title=${pub.title} q=${pub.q}`)
  }

  // 打印预览
  await call(ws, 'Page.navigate', { url: `${origin}/?print=1` })
  await sleep(3000)
  const print = await evaluate(ws, `({
    sheet: !!document.querySelector('.print-sheet'),
    evidence: !!document.querySelector('.print-evidence'),
    app: getComputedStyle(document.querySelector('.app')).display,
  })`)
  record('打印视图（含证据清单、隐藏主界面）',
    print.sheet && print.evidence && print.app === 'none', JSON.stringify(print))

  // 设置弹窗
  await call(ws, 'Page.navigate', { url: origin })
  await sleep(4000)
  const settings = await evaluate(ws, `(async () => {
    const userBtn = document.querySelector('.sidebar-user-btn')
    if (!userBtn) return { ok:false, why:'no user menu' }
    userBtn.click()
    await new Promise(r => setTimeout(r, 400))
    const item = [...document.querySelectorAll('.menu button')]
      .find(x => x.innerText.trim().startsWith('设置'))
    if (!item) return { ok:false, why:'menu=' + [...document.querySelectorAll('.menu button')].map(x=>x.innerText.trim()).join('|') }
    item.click()
    await new Promise(r => setTimeout(r, 900))
    const items = [...document.querySelectorAll('.settings-nav-item')].map(x => x.innerText.trim())
    return { ok: items.length > 0, items }
  })()`)
  record('设置弹窗可打开', settings.ok === true, (settings.items || []).join('/'))

  // 管理后台
  await call(ws, 'Page.navigate', { url: `${origin}/#/admin/overview` })
  await sleep(4000)
  const admin = await evaluate(ws, `({
    trend: document.querySelectorAll('.trend-col').length,
    stats: document.querySelectorAll('.stat-card').length,
    audit: !!document.querySelector('.data'),
  })`)
  record('管理概览（趋势柱 + 统计卡）', admin.trend >= 7 && admin.stats >= 4,
    JSON.stringify(admin))

  // 控制台错误
  record('无未捕获异常', consoleErrors.length === 0,
    consoleErrors.slice(0, 2).join(' | '))

  ws.close()
} finally {
  proc.kill()
}

const passed = results.filter((r) => r.ok).length
console.log(`\n合计 ${results.length} 项，通过 ${passed}，失败 ${results.length - passed}`)
process.exit(passed === results.length ? 0 : 1)
