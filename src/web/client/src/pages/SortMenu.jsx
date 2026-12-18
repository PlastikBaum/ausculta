import { useEffect, useRef, useState } from 'react'
import { t, useLang } from '../i18n'
import Icon from '../Icon.jsx'

const OPTIONS = [
  { value: 'active', labelKey: 'sort.active' },
  { value: 'created', labelKey: 'sort.created' },
  { value: 'title', labelKey: 'sort.title' },
]

/** 排序：维度可选，方向按维度记忆；弹层方向按可用空间决定。 */
export default function SortMenu({ value, dirs, onChange, onToggleDir }) {
  useLang()
  const [open, setOpen] = useState(false)
  const [dir, setDir] = useState('down')
  const boxRef = useRef(null)
  const btnRef = useRef(null)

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

  const toggle = () => {
    if (!open && btnRef.current) {
      const rect = btnRef.current.getBoundingClientRect()
      setDir(window.innerHeight - rect.bottom < 190 ? 'up' : 'down')
    }
    setOpen((v) => !v)
  }

  const current = OPTIONS.find((o) => o.value === value) || OPTIONS[0]
  const desc = dirs[value]

  return (
    <div className="model-menu" ref={boxRef}>
      <button
        ref={btnRef}
        type="button"
        className={`model-trigger${open ? ' open' : ''}`}
        onClick={toggle}
        title={`${t('toolbar.sort')}：${t(current.labelKey)} ${desc ? '↓' : '↑'}`}
        aria-haspopup="listbox"
        aria-expanded={open}
      >
        <Icon name="sliders" size={14} />
        <svg className="chev" width="10" height="10" viewBox="0 0 24 24" fill="none"
             stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M6 15l6-6 6 6" />
        </svg>
      </button>

      {open && (
        <ul className={`model-list ${dir} left`} role="listbox">
          {OPTIONS.map((o) => (
            <li
              key={o.value}
              role="option"
              aria-selected={o.value === value}
              className={`model-item${o.value === value ? ' active' : ''}`}
              onClick={() => { onChange(o.value); setOpen(false) }}
            >
              <span className="mi-label">{t(o.labelKey)}</span>
              <span className="mi-desc">{dirs[o.value] ? '↓' : '↑'}</span>
            </li>
          ))}
          <li className="model-item model-sep" role="none" />
          <li className="model-item" onClick={() => onToggleDir(value)}>
            <span className="mi-label">{desc ? t('sort.desc') : t('sort.asc')}</span>
            <span className="mi-desc">{t('sort.toggleHint')}</span>
          </li>
        </ul>
      )}
    </div>
  )
}
