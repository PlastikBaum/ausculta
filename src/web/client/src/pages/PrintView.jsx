import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { t } from '../i18n'

function fmt(ts) {
  if (!ts) return '—'
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ts
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// 把各轮的引用收集成唯一清单：同一文献/同一路径只列一次，注记用到它的轮次
function collectEvidence(messages) {
  const map = new Map()
  let turn = 0
  for (const m of messages) {
    if (m.type === 'user') turn += 1
    if (m.type !== 'assistant') continue
    for (const c of m.payload?.citations || []) {
      const key = c.type === 'kg' ? `kg:${c.path}` : `${c.type}:${c.paper_id || c.id || c.title}`
      const item = map.get(key) || { label: '', turns: new Set(), kind: c.type }
      if (c.type === 'kg') item.label = c.path
      else item.label = `${c.title}${c.bm25 ? `（BM25 ${c.bm25}）` : ''}`
      item.turns.add(turn)
      map.set(key, item)
    }
  }
  return [...map.values()]
}

export default function PrintView({ sessionTitle, messages, user, created }) {
  const model = [...messages].reverse().find((m) => m.type === 'assistant')?.payload?.meta?.model_version
  const evidence = collectEvidence(messages)

  return (
    <div className="print-sheet">
      <header className="print-head">
        <div className="print-brand">{t('app.name')} · {t('print.record')}</div>
        <h1>{sessionTitle || t('shell.untitled')}</h1>
        <div className="print-meta">
          <span>{t('print.account')}：{user?.name || t('print.guest')}</span>
          <span>{t('print.created')}：{fmt(created)}</span>
          <span>{t('print.model')}：{model || '—'}</span>
          <span>{t('print.turns')}：{Math.ceil(messages.filter((m) => m.type === 'user').length)}</span>
        </div>
      </header>

      <main className="print-body">
        {messages.map((m, i) => {
          if (m.type === 'user') {
            return (
              <section key={m.id || i} className="print-turn">
                <div className="print-q">{m.payload?.text}</div>
              </section>
            )
          }
          if (m.type !== 'assistant') return null
          const answer = String(m.payload?.answer || '')
          const risk = m.payload?.risk
          return (
            <section key={m.id || i} className="print-a">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{answer}</ReactMarkdown>
              {risk?.triggered && (
                <div className="print-risk">
                  <strong>{t('risk.title')}</strong>：{Math.round(risk.prob * 100)}%（{risk.band}） · {t('risk.note')}
                </div>
              )}
              {m.payload?.meta?.stopped && <p className="print-note">{t('print.stopped')}</p>}
            </section>
          )
        })}
      </main>

      {evidence.length > 0 && (
        <section className="print-evidence">
          <h2>{t('print.evidence')}</h2>
          <ol>
            {evidence.map((e) => (
              <li key={e.label}>
                {e.label}
                <span className="print-turns">
                  {t('print.usedIn')} {[...e.turns].map((n) => `${t('print.turn')}${n}`).join('、')}
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}

      <footer className="print-foot">
        {t('print.footer')}
      </footer>
    </div>
  )
}
