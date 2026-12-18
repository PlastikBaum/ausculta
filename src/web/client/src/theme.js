// 主题与界面偏好：localStorage 存偏好，实际生效值写到 <html>。
const KEY = 'qa.theme'

export function resolvedTheme(pref) {
  if (pref === 'light' || pref === 'dark') return pref
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function applyTheme(pref = localStorage.getItem(KEY) || 'system') {
  document.documentElement.dataset.theme = resolvedTheme(pref)
}

export function applyDensity(density = localStorage.getItem('qa.density') || 'comfortable') {
  document.documentElement.dataset.density = density
}

export function applyFontSize(fontSize = localStorage.getItem('qa.font') || '14') {
  const px = Number(fontSize)
  document.documentElement.style.setProperty('--font-base', `${Number.isFinite(px) && px >= 12 && px <= 20 ? px : 14}px`)
}

export function initTheme() {
  applyTheme()
  applyDensity()
  applyFontSize()
  const mq = window.matchMedia?.('(prefers-color-scheme: dark)')
  mq?.addEventListener?.('change', () => {
    if ((localStorage.getItem(KEY) || 'system') === 'system') applyTheme()
  })
}
