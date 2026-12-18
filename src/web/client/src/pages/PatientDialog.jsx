import { useEffect, useState } from 'react'
import { useLang, t } from '../i18n'

const RISK_KEYS = ['age', 'sys', 'dia', 'bmi', 'chol', 'glucose', 'hr']

const VITAL_FIELDS = [
  { key: 'age', labelKey: 'patient.age', unit: '岁', ref: '18–100', type: 'number', min: 1, max: 120, required: true },
  {
    key: 'gender',
    labelKey: 'patient.gender',
    type: 'select',
    options: [['', 'patient.unset'], ['male', 'patient.male'], ['female', 'patient.female']],
  },
  {
    key: 'smoker',
    labelKey: 'patient.smoker',
    type: 'select',
    options: [['', 'patient.unset'], ['yes', 'patient.yes'], ['no', 'patient.no']],
  },
  { key: 'sys', labelKey: 'patient.sys', unit: 'mmHg', ref: '90–120', type: 'number', min: 50, max: 260, required: true },
  { key: 'dia', labelKey: 'patient.dia', unit: 'mmHg', ref: '60–80', type: 'number', min: 30, max: 160, required: true },
  { key: 'hr', labelKey: 'patient.hr', unit: 'bpm', ref: '60–100', type: 'number', min: 25, max: 220, required: true },
  { key: 'bmi', labelKey: 'patient.bmi', unit: 'kg/m²', ref: '18.5–23.9', type: 'number', step: '0.1', min: 10, max: 70, required: true },
]

const LAB_FIELDS = [
  { key: 'chol', labelKey: 'patient.chol', unit: 'mmol/L', ref: '< 5.2', type: 'number', step: '0.1', min: 1, max: 20, required: true },
  { key: 'glucose', labelKey: 'patient.glucose', unit: 'mmol/L', ref: '3.9–6.1', type: 'number', step: '0.1', min: 1, max: 40, required: true },
]

const SAMPLE_CASE = {
  age: '65',
  gender: 'male',
  smoker: 'yes',
  sys: '162',
  dia: '96',
  hr: '84',
  bmi: '27.4',
  chol: '6.1',
  glucose: '7.2',
}

export default function PatientDialog({ value, onSave, onClose }) {
  useLang()
  const [draft, setDraft] = useState(value || {})

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }))

  const filledRiskCount = RISK_KEYS.filter((k) => {
    const v = draft[k]
    return v !== '' && v !== undefined && v !== null
  }).length

  const save = () => {
    const cleaned = Object.fromEntries(
      Object.entries(draft).filter(([, v]) => v !== '' && v !== undefined && v !== null),
    )
    onSave(Object.keys(cleaned).length ? cleaned : null)
  }

  const renderField = (f) => (
    <label key={f.key} className="patient-field">
      <span className="pf-label">
        <span>{t(f.labelKey)}{f.required && <em className="pf-req" title="CHD risk">*</em>}</span>
        {f.unit && <span className="pf-unit">{f.unit}</span>}
      </span>
      {f.type === 'select' ? (
        <select value={draft[f.key] || ''} onChange={(e) => set(f.key, e.target.value)}>
          {f.options.map(([v, key]) => <option key={v} value={v}>{t(key)}</option>)}
        </select>
      ) : (
        <input
          type="number"
          step={f.step || '1'}
          min={f.min}
          max={f.max}
          value={draft[f.key] ?? ''}
          onChange={(e) => set(f.key, e.target.value)}
          placeholder={f.ref || ''}
        />
      )}
    </label>
  )

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal patient-modal" onClick={(e) => e.stopPropagation()}>
        <div className="patient-head">
          <h3>{t('patient.title')}</h3>
          <span className={`risk-readiness${filledRiskCount === 7 ? ' ready' : ''}`}>
            {t('patient.riskReady').replace('{n}', filledRiskCount)}
          </span>
        </div>
        <p className="hint">{t('patient.hint')}</p>
        <p className="patient-req-note">{t('patient.riskMissingHint').replace('{n}', filledRiskCount)}</p>

        <div className="patient-group-title">{t('patient.groupVitals')}</div>
        <div className="patient-grid">{VITAL_FIELDS.map(renderField)}</div>

        <div className="patient-group-title">{t('patient.groupLabs')}</div>
        <div className="patient-grid patient-grid-labs">{LAB_FIELDS.map(renderField)}</div>

        <div className="modal-actions patient-actions">
          <button type="button" className="ghost" onClick={() => setDraft(SAMPLE_CASE)}>
            {t('patient.sample')}
          </button>
          <span className="toolbar-spacer" />
          <button type="button" className="ghost" onClick={() => { setDraft({}); onSave(null) }}>
            {t('patient.clear')}
          </button>
          <button type="button" className="primary" onClick={save}>{t('common.save')}</button>
        </div>
      </div>
    </div>
  )
}
