import { useEffect, useRef, useState } from 'react'
import { t, useLang } from '../i18n'

const OPTIONS = [
  { value: 'deepseek-flash', labelKey: 'model.flash', descKey: 'model.flashDesc' },
  { value: 'deepseek-v4-pro', labelKey: 'model.pro', descKey: 'model.proDesc' },
]

/**
 * 自封装模型菜单：向上弹出，选中项背景加深，宽度自定。
 * 用原生 select 做不到向上弹、也控不了项宽度与选中底色。
 */
export default function ModelMenu({ value, onChange }) {
  useLang()
  const [open, setOpen] = useState(false)
  const boxRef = useRef(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false)
    }
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const current = OPTIONS.find((o) => o.value === value) || OPTIONS[0]
  const isDefault = current.value === 'deepseek-flash'

  return (
    <div className="model-menu" ref={boxRef}>
      <button
        type="button"
        className={`model-trigger${open ? ' open' : ''}${isDefault ? '' : ' strong'}`}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={t('model.title')}
      >
        {t(current.labelKey)}
        <svg className="chev" width="10" height="10" viewBox="0 0 24 24" fill="none"
             stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M6 15l6-6 6 6" />
        </svg>
      </button>

      {open && (
        <ul className="model-list" role="listbox">
          {OPTIONS.map((o) => {
            const active = o.value === value
            return (
              <li
                key={o.value}
                role="option"
                aria-selected={active}
                className={`model-item${active ? ' active' : ''}`}
                onClick={() => { onChange(o.value); setOpen(false) }}
              >
                <span className="mi-label">{t(o.labelKey)}</span>
                <span className="mi-desc">{t(o.descKey)}</span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
