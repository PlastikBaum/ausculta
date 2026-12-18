import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { getShared } from '../api'
import { t, useLang } from '../i18n'
import { initTheme } from '../theme'

/** 只读分享页：无输入框、无侧栏，只有标题与问答。 */
export default function ShareView({ token }) {
  useLang()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    initTheme()
    getShared(token)
      .then(setData)
      .catch((e) => setError(e.message))
  }, [token])

  if (error) {
    return (
      <div className="share-page">
        <div className="share-empty">
          <h1>{t('share.invalid')}</h1>
          <p className="hint">{error}</p>
        </div>
      </div>
    )
  }
  if (!data) {
    return <div className="share-page"><div className="share-empty">{t('share.loading')}</div></div>
  }

  return (
    <div className="share-page">
      <header className="share-head">
        <div className="share-head-row">
          <div className="share-brand">{t('app.name')}</div>
          <button type="button" className="link-btn no-print" onClick={() => window.print()}>
            {t('share.print')}
          </button>
        </div>
        <h1>{data.title}</h1>
        <p className="share-meta">
          {t('share.readonly')} · {t('share.expires')} {String(data.expires_at).slice(0, 10)}
        </p>
      </header>

      <main className="share-body">
        {data.messages.map((m, i) => (
          m.type === 'user' ? (
            <div key={i} className="share-q">{m.payload?.text}</div>
          ) : (
            <div key={i} className="share-a answer markdown">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{String(m.payload?.answer || '')}</ReactMarkdown>
              {m.payload?.risk?.triggered && (
                <div className={`risk-card ${m.payload.risk.band === '高风险' ? 'high' : m.payload.risk.band === '中风险' ? 'mid' : 'low'}`}>
                  <span className="risk-title">{t('risk.title')}</span>
                  <span className="risk-value">{Math.round(m.payload.risk.prob * 100)}%</span>
                  <span className="risk-band">{m.payload.risk.band}</span>
                  <span className="risk-note">{t('risk.note')}</span>
                </div>
              )}
            </div>
          )
        ))}
      </main>

      <footer className="share-foot">{t('print.footer')}</footer>
    </div>
  )
}
