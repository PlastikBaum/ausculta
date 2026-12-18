import { useEffect, useState } from 'react'

function current() {
  const hash = window.location.hash.replace(/^#\/?/, '')
  return hash === '' ? 'chat' : hash
}

export function useRoute() {
  const [route, setRoute] = useState(current)

  useEffect(() => {
    const onHash = () => setRoute(current())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const navigate = (next) => {
    window.location.hash = next === 'chat' ? '' : `#/${next}`
    setRoute(next)
  }

  return [route, navigate]
}
