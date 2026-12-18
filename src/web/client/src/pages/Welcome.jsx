import { useState } from 'react'
import { t } from '../i18n'

/**
 * 开场区：门户页与空会话共用同一套版式。
 * variant='overlay' 全屏入口页；variant='inline' 嵌在消息区。
 */
export function Hero({ variant = 'inline', onAsk, onLogin }) {
  const [q, setQ] = useState('')
  const inline = variant === 'inline'
  const examples = [t('empty.ex1'), t('empty.ex2'), t('empty.ex3')]

  const submit = (text) => {
    const value = (text || '').trim()
    if (!value) return
    onAsk(value)
  }

  return (
    <div className={`hero${inline ? ' hero-inline' : ''}`}>
      <div className="hero-eyebrow">{t('welcome.eyebrow')}</div>
      <h1>{inline ? t('empty.title') : t('app.name')}</h1>

      {/* 内嵌形态不放第二个输入框：底部已有标准输入区，
          两个输入框会让人分不清该用哪个，也说不清模型/患者特征属于哪一键 */}
      {!inline && (
      <form className="hero-search" onSubmit={(e) => { e.preventDefault(); submit(q) }}>
        <input
          autoFocus={!inline}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t('welcome.placeholder')}
          aria-label={t('welcome.placeholder')}
        />
        <button type="submit" className="hero-go" aria-label={t('welcome.start')}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
               stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </button>
      </form>
      )}

      {inline && <p className="hero-hint">{t('welcome.typeBelow')}</p>}

      <div className="hero-chips">
        {examples.map((ex) => (
          <button key={ex} type="button" onClick={() => submit(ex)}>{ex}</button>
        ))}
      </div>

      <svg className="hero-pulse" viewBox="0 0 320 24" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 12h96l8-8 8 16 8-8h96l8-6 8 12 8-6h80" />
      </svg>

      <ul className="hero-points">
        <li><span className="hp-k">{t('welcome.kb')}</span>{t('welcome.p1')}</li>
        <li><span className="hp-k">{t('welcome.corpus')}</span>{t('welcome.p2')}</li>
        <li><span className="hp-k">{t('welcome.trace')}</span>{t('welcome.p3')}</li>
      </ul>

      <div className="hero-foot">
        <span>{t('welcome.foot')}</span>
        {!inline && onLogin && (
          <button type="button" className="hero-login" onClick={onLogin}>{t('welcome.loginEntry')}</button>
        )}
      </div>
    </div>
  )
}
