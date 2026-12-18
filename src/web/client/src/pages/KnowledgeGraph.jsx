import { useEffect, useMemo, useRef, useState } from 'react'
import { kgNeighbors, kgSearch } from '../api'
import { t, useLang } from '../i18n'

const CATS = [
  { id: 'treatment', labelKey: 'kg.catTreatment', color: '#0f9d8a' },
  { id: 'diagnostic', labelKey: 'kg.catDiagnostic', color: '#4a6fd4' },
  { id: 'etiology', labelKey: 'kg.catEtiology', color: '#d14b4b' },
  { id: 'symptom', labelKey: 'kg.catSymptom', color: '#d9822b' },
  { id: 'other', labelKey: 'kg.catOther', color: '#6b7a8c' },
]

function classifyRelation(rel = '') {
  const s = String(rel)
  if (/治疗|药物|用药|手术|预防/.test(s)) return 'treatment'
  if (/检查|诊断|鉴别/.test(s)) return 'diagnostic'
  if (/病因|导致|转化|并发|分型|因素|机制/.test(s)) return 'etiology'
  if (/表现|症状|体征/.test(s)) return 'symptom'
  return 'other'
}

function catColor(catId) {
  return CATS.find((c) => c.id === catId)?.color || '#6b7a8c'
}

function buildGraphOption({ data, center, catFilter, layoutMode, expanded, dark }) {
  const rawNodes = data?.nodes || []
  const rawEdges = data?.edges || []

  // Compute degree fallback in case backend didn't supply it
  const degMap = new Map()
  rawEdges.forEach((e) => {
    degMap.set(e.source, (degMap.get(e.source) || 0) + 1)
    degMap.set(e.target, (degMap.get(e.target) || 0) + 1)
  })

  const filteredEdges = rawEdges.filter((e) => {
    if (catFilter === 'all') return true
    return classifyRelation(e.label || e.relation) === catFilter
  })

  const activeIds = new Set([center])
  filteredEdges.forEach((e) => {
    activeIds.add(e.source)
    activeIds.add(e.target)
  })

  // Primary category for each neighbor (used for node color & radial sector sorting)
  const nodeCat = new Map()
  filteredEdges.forEach((e) => {
    const cat = classifyRelation(e.label || e.relation)
    const other = e.source === center ? e.target : (e.target === center ? e.source : null)
    if (other && !nodeCat.has(other)) nodeCat.set(other, cat)
  })

  const catOrder = new Map(CATS.map((c, idx) => [c.id, idx]))
  const visibleNodesRaw = rawNodes
    .filter((n) => activeIds.has(n.id))
    .sort((a, b) => {
      if (a.id === center) return -1
      if (b.id === center) return 1
      const ca = catOrder.get(nodeCat.get(a.id) || 'other') ?? 9
      const cb = catOrder.get(nodeCat.get(b.id) || 'other') ?? 9
      if (ca !== cb) return ca - cb
      return (b.degree ?? degMap.get(b.id) ?? 1) - (a.degree ?? degMap.get(a.id) ?? 1)
    })

  const neighbors = visibleNodesRaw.filter((n) => n.id !== center)
  const count = neighbors.length
  const twoRings = count > 14
  const rInner = expanded ? 195 : 135
  const rOuter = expanded ? 305 : 215
  const rSingle = expanded ? 235 : 160

  const borderCol = dark ? '#171f27' : '#ffffff'
  const labelCol = dark ? '#dce5ee' : '#1f2933'
  const labelBg = dark ? 'rgba(23, 31, 39, 0.85)' : 'rgba(255, 255, 255, 0.88)'
  const centerColor = dark ? '#4c9fc0' : '#1f5f78'

  const posMap = new Map()
  posMap.set(center, { x: 0, y: 0 })
  neighbors.forEach((n, idx) => {
    const angle = (2 * Math.PI * idx) / Math.max(1, count) - Math.PI / 2
    const r = twoRings ? (idx % 2 === 0 ? rInner : rOuter) : rSingle
    posMap.set(n.id, { x: Math.cos(angle) * r, y: Math.sin(angle) * r })
  })

  const showAllLabels = count <= 35 || expanded

  const nodes = visibleNodesRaw.map((n) => {
    const isCenter = n.id === center || n.category === 'center'
    const deg = Number(n.degree ?? degMap.get(n.id) ?? 1)
    const cat = nodeCat.get(n.id) || 'other'
    const color = isCenter ? centerColor : catColor(cat)
    const size = isCenter
      ? (expanded ? 42 : 34)
      : Math.max(14, Math.min(26, 12 + Math.sqrt(Math.max(1, deg)) * 1.4))
    const pos = posMap.get(n.id) || { x: 0, y: 0 }

    return {
      id: n.id,
      name: n.id,
      value: deg,
      nameEn: n.name_en || '',
      ...(layoutMode === 'radial' ? { x: pos.x, y: pos.y } : {}),
      symbolSize: size,
      itemStyle: {
        color,
        borderColor: borderCol,
        borderWidth: isCenter ? 3 : 1.5,
        shadowBlur: isCenter ? 10 : 0,
        shadowColor: isCenter ? 'rgba(42, 127, 158, 0.35)' : 'transparent',
      },
      label: {
        show: isCenter || showAllLabels || deg >= 8,
        position: isCenter ? 'inside' : 'top',
        distance: 4,
        fontSize: isCenter ? 12.5 : (expanded ? 11.5 : 10.5),
        fontWeight: isCenter ? 700 : 500,
        color: isCenter ? '#ffffff' : labelCol,
        backgroundColor: isCenter ? 'transparent' : labelBg,
        padding: isCenter ? 0 : [1, 4],
        borderRadius: 3,
        formatter: (p) => {
          const s = String(p.name || '')
          return !isCenter && s.length > 10 && !expanded ? `${s.slice(0, 9)}…` : s
        },
      },
    }
  })

  // Curve parallel edges between identical node pairs so they don't overlap
  const pairCount = new Map()
  const pairSeen = new Map()
  filteredEdges.forEach((e) => {
    const k = [e.source, e.target].sort().join('||')
    pairCount.set(k, (pairCount.get(k) || 0) + 1)
  })

  const showEdgeLabels = filteredEdges.length <= (expanded ? 24 : 14)

  const links = filteredEdges.map((e) => {
    const rel = e.label || e.relation || ''
    const cat = classifyRelation(rel)
    const k = [e.source, e.target].sort().join('||')
    const totalSame = pairCount.get(k) || 1
    const idxSame = pairSeen.get(k) || 0
    pairSeen.set(k, idxSame + 1)
    const curveness = totalSame > 1 ? (idxSame - (totalSame - 1) / 2) * 0.22 : (layoutMode === 'radial' ? 0.06 : 0.1)

    return {
      source: e.source,
      target: e.target,
      value: rel,
      lineStyle: {
        width: 1.4,
        opacity: dark ? 0.65 : 0.55,
        color: catColor(cat),
        curveness,
      },
      label: {
        show: showEdgeLabels && !!rel,
        formatter: rel,
        fontSize: 9.5,
        color: dark ? '#9fb0c0' : '#556575',
        backgroundColor: labelBg,
        padding: [1, 3],
        borderRadius: 2,
      },
    }
  })

  return {
    tooltip: {
      confine: true,
      formatter: (p) => {
        if (p.dataType === 'edge') {
          return `<strong>${p.data.source}</strong> —[${p.data.value || '关联'}]→ <strong>${p.data.target}</strong>`
        }
        const en = p.data?.nameEn ? `<br/><span style="opacity:.75">${p.data.nameEn}</span>` : ''
        const deg = p.data?.value ? `<br/>关联度: ${p.data.value}` : ''
        return `<strong>${p.name}</strong>${en}${deg}`
      },
    },
    series: [{
      type: 'graph',
      layout: layoutMode === 'radial' ? 'none' : 'force',
      roam: true,
      draggable: layoutMode === 'force',
      edgeSymbol: ['none', 'arrow'],
      edgeSymbolSize: [4, 7],
      data: nodes,
      links,
      ...(layoutMode === 'force'
        ? { force: { repulsion: expanded ? 420 : 280, edgeLength: [85, 165], gravity: 0.08 } }
        : {}),
      labelLayout: { hideOverlap: true },
      emphasis: {
        focus: 'adjacency',
        lineStyle: { width: 2.6, opacity: 1 },
        edgeLabel: { show: true, fontSize: 10.5 },
      },
    }],
  }
}

export default function KnowledgeGraph({ initialNode = '高血压', focusKey }) {
  useLang()
  const boxRef = useRef(null)
  const modalBoxRef = useRef(null)
  const chartRef = useRef(null)
  const modalChartRef = useRef(null)
  const echartsRef = useRef(null)

  const [center, setCenter] = useState(initialNode)
  const [crumbs, setCrumbs] = useState([initialNode])
  const [limit, setLimit] = useState(24)
  const [layoutMode, setLayoutMode] = useState('radial')
  const [catFilter, setCatFilter] = useState('all')
  const [expanded, setExpanded] = useState(false)
  const [rawData, setRawData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [searchText, setSearchText] = useState('')
  const [suggestions, setSuggestions] = useState([])

  const jumpTo = (nextNode) => {
    const target = String(nextNode || '').trim()
    if (!target) return
    setCatFilter('all')
    setSuggestions([])
    setSearchText('')
    setCenter(target)
    setCrumbs((prev) => {
      const idx = prev.indexOf(target)
      if (idx >= 0) return prev.slice(0, idx + 1)
      return [...prev.slice(-4), target]
    })
  }

  useEffect(() => {
    if (initialNode) {
      setCenter(initialNode)
      setCrumbs([initialNode])
      setCatFilter('all')
    }
  }, [initialNode, focusKey])

  useEffect(() => {
    if (!expanded) return
    const onKey = (e) => { if (e.key === 'Escape') setExpanded(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [expanded])

  const ensureEcharts = async () => {
    if (!echartsRef.current) {
      echartsRef.current = await import('echarts')
    }
    return echartsRef.current
  }

  // Fetch subgraph whenever center or limit changes
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    Promise.all([ensureEcharts(), kgNeighbors(center, 1, limit)])
      .then(([, data]) => {
        if (cancelled) return
        if (!data.nodes?.length) {
          setRawData(null)
          setError(data.error || t('kg.empty'))
        } else {
          setRawData(data)
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [center, limit])

  // Render into side-panel canvas and (when open) fullscreen modal canvas
  useEffect(() => {
    if (!rawData || !echartsRef.current) return
    const dark = document.documentElement.dataset.theme === 'dark'

    const bind = (el, ref, isExpanded) => {
      if (!el) return
      if (!ref.current) ref.current = echartsRef.current.init(el, null, { renderer: 'canvas' })
      ref.current.setOption(buildGraphOption({
        data: rawData,
        center,
        catFilter,
        layoutMode,
        expanded: isExpanded,
        dark,
      }), true)
      ref.current.off('click')
      ref.current.on('click', (params) => {
        if (params.dataType === 'node' && params.name && params.name !== center) {
          jumpTo(params.name)
        }
      })
    }

    bind(boxRef.current, chartRef, false)
    if (expanded) bind(modalBoxRef.current, modalChartRef, true)
  }, [rawData, center, catFilter, layoutMode, expanded])

  // Cleanup / resize
  useEffect(() => {
    const onResize = () => {
      chartRef.current?.resize()
      modalChartRef.current?.resize()
    }
    window.addEventListener('resize', onResize)
    let observer
    if (typeof ResizeObserver !== 'undefined' && boxRef.current) {
      observer = new ResizeObserver(onResize)
      observer.observe(boxRef.current)
    }
    return () => {
      window.removeEventListener('resize', onResize)
      observer?.disconnect()
      chartRef.current?.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    if (!expanded && modalChartRef.current) {
      modalChartRef.current.dispose()
      modalChartRef.current = null
    }
  }, [expanded])

  // Compute relation category counts and grouped neighbor list
  const { catCounts, groupedNeighbors } = useMemo(() => {
    const counts = { all: 0, treatment: 0, diagnostic: 0, etiology: 0, symptom: 0, other: 0 }
    const groups = new Map(CATS.map((c) => [c.id, []]))
    const seen = new Set()

    for (const e of rawData?.edges || []) {
      const rel = e.label || e.relation || ''
      const cat = classifyRelation(rel)
      counts.all += 1
      counts[cat] += 1
      if (catFilter !== 'all' && cat !== catFilter) continue
      const nbr = e.source === center ? e.target : (e.target === center ? e.source : null)
      if (!nbr) continue
      const key = `${cat}:${nbr}:${rel}`
      if (seen.has(key)) continue
      seen.add(key)
      groups.get(cat)?.push({ node: nbr, rel })
    }
    return { catCounts: counts, groupedNeighbors: groups }
  }, [rawData, center, catFilter])

  const handleJumpSearch = async (e) => {
    e.preventDefault()
    const q = searchText.trim()
    if (!q) return
    const res = await kgSearch(q, 8).catch(() => ({ items: [] }))
    const items = res.items || []
    if (items.length === 1) jumpTo(items[0].node)
    else setSuggestions(items)
  }

  const controls = (isModal) => (
    <>
      <div className="kg-controls">
        <form className="kg-jump" onSubmit={handleJumpSearch}>
          <input
            value={searchText}
            onChange={(e) => {
              setSearchText(e.target.value)
              if (!e.target.value.trim()) setSuggestions([])
            }}
            placeholder={t('kg.searchPlaceholder')}
          />
          {suggestions.length > 0 && (
            <ul className="kg-suggest">
              {suggestions.map((s) => (
                <li key={s.node}>
                  <button type="button" onClick={() => jumpTo(s.node)}>
                    <span>{s.node}</span>
                    {s.name_en && <span className="term-en"> ({s.name_en})</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </form>

        <div className="kg-btn-group">
          <button
            type="button"
            className={`kg-chip-btn${layoutMode === 'radial' ? ' on' : ''}`}
            onClick={() => setLayoutMode('radial')}
          >
            {t('kg.layoutRadial')}
          </button>
          <button
            type="button"
            className={`kg-chip-btn${layoutMode === 'force' ? ' on' : ''}`}
            onClick={() => setLayoutMode('force')}
          >
            {t('kg.layoutForce')}
          </button>
          <select
            className="kg-limit"
            aria-label={t('kg.limit')}
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
          >
            <option value={20}>20</option>
            <option value={24}>24</option>
            <option value={35}>35</option>
            <option value={60}>60</option>
          </select>
          <button
            type="button"
            className="kg-chip-btn"
            onClick={() => setExpanded(!isModal)}
          >
            {isModal ? t('kg.collapse') : t('kg.expand')}
          </button>
        </div>
      </div>

      <div className="kg-toolbar">
        <div className="kg-crumbs">
          {crumbs.map((c, i) => (
            <span key={`${c}-${i}`}>
              {i > 0 && <span className="kg-sep">›</span>}
              <button
                type="button"
                className={`kg-crumb${c === center ? ' on' : ''}`}
                onClick={() => jumpTo(c)}
              >
                {c}
              </button>
            </span>
          ))}
        </div>
        <span className="kg-stat">
          {loading ? t('kg.loading') : `${rawData?.nodes?.length || 0} / ${rawData?.edges?.length || 0}`}
          {rawData?.truncated ? t('kg.truncated').replace('{n}', rawData.total) : ''}
        </span>
      </div>

      <div className="kg-filters">
        <button
          type="button"
          className={`kg-filter${catFilter === 'all' ? ' on' : ''}`}
          onClick={() => setCatFilter('all')}
        >
          {t('kg.allRels')} ({catCounts.all})
        </button>
        {CATS.map((cat) => (
          catCounts[cat.id] > 0 && (
            <button
              key={cat.id}
              type="button"
              className={`kg-filter${catFilter === cat.id ? ' on' : ''}`}
              onClick={() => setCatFilter(catFilter === cat.id ? 'all' : cat.id)}
            >
              <span className="kg-dot" style={{ background: cat.color }} />
              {t(cat.labelKey)} ({catCounts[cat.id]})
            </button>
          )
        ))}
      </div>
    </>
  )

  const structuredList = (
    <div className="kg-index">
      <div className="kg-index-head">{t('kg.groupedList')}</div>
      {CATS.map((cat) => {
        const items = groupedNeighbors.get(cat.id) || []
        if (!items.length) return null
        return (
          <div key={cat.id} className="kg-index-group">
            <div className="kg-index-cat">
              <span className="kg-dot" style={{ background: cat.color }} />
              <span>{t(cat.labelKey)}</span>
              <span className="group-count">{items.length}</span>
            </div>
            <div className="kg-index-pills">
              {items.map((it, idx) => (
                <button
                  key={`${it.node}-${it.rel}-${idx}`}
                  type="button"
                  className="kg-node-pill"
                  onClick={() => jumpTo(it.node)}
                  title={`${center} —[${it.rel}]→ ${it.node}`}
                >
                  <span className="kn-name">{it.node}</span>
                  {it.rel && <span className="kn-rel">{it.rel}</span>}
                </button>
              ))}
            </div>
          </div>
        )
      })}
      {catCounts.all > 0 && [...groupedNeighbors.values()].every((arr) => arr.length === 0) && (
        <p className="hint">{t('kg.noFiltered')}</p>
      )}
    </div>
  )

  return (
    <div className="kg-interactive">
      {controls(false)}
      <div ref={boxRef} className="kg-canvas" />
      <div className="kg-foot-hint">{t('kg.hint')}</div>
      {error && <p className="hint">{error}</p>}
      {structuredList}

      {expanded && (
        <div className="modal-mask" onClick={() => setExpanded(false)}>
          <div className="modal kg-modal" onClick={(e) => e.stopPropagation()}>
            {controls(true)}
            <div ref={modalBoxRef} className="kg-canvas kg-canvas-lg" />
          </div>
        </div>
      )}
    </div>
  )
}
