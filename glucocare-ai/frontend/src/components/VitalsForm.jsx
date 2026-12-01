import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import api, { errMsg } from '../services/api'
import { fmtDate } from '../utils/format'
import { Field, Spinner } from './ui'

/** Blood pressure and risk-factor answers (not found in lab reports). Used by the patient and by the doctor. */
export default function VitalsForm({ url, onSaved }) {
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm({ defaultValues: { on_bp_treatment: 'false', smoker: 'false' } })
  const [msg, setMsg] = useState({ text: '', ok: false })
  const [saved, setSaved] = useState(null)
  useEffect(() => {
    api.get(url).then((r) => {
      const v = r.data.vitals
      if (v) { setSaved(v); reset({ systolic: v.systolic, diastolic: v.diastolic, on_bp_treatment: String(v.on_bp_treatment), smoker: String(v.smoker) }) }
    }).catch(() => {})
  }, [url, reset])
  const submit = async (v) => {
    setMsg({ text: '' })
    try {
      const r = await api.put(url, { systolic: Number(v.systolic), diastolic: Number(v.diastolic), on_bp_treatment: v.on_bp_treatment === 'true', smoker: v.smoker === 'true' })
      setSaved(r.data.vitals); setMsg({ text: 'Saved.', ok: true }); onSaved?.()
    } catch (e) { setMsg({ text: errMsg(e) }) }
  }
  const yn = (name) => <select className="input" {...register(name)}><option value="false">No</option><option value="true">Yes</option></select>
  return (
    <form onSubmit={handleSubmit(submit)} className="space-y-4" noValidate>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Systolic BP (mmHg)" error={errors.systolic?.message}><input type="number" className="input" {...register('systolic', { required: 'Required', min: { value: 70, message: '70–250' }, max: { value: 250, message: '70–250' } })} /></Field>
        <Field label="Diastolic BP (mmHg)" error={errors.diastolic?.message}><input type="number" className="input" {...register('diastolic', { required: 'Required', min: { value: 40, message: '40–150' }, max: { value: 150, message: '40–150' } })} /></Field>
        <Field label="Taking BP medicine?">{yn('on_bp_treatment')}</Field>
        <Field label="Smoker?">{yn('smoker')}</Field>
      </div>
      {msg.text && <div role="status" className={`rounded-xl px-3 py-2.5 text-sm ${msg.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-700'}`}>{msg.text}</div>}
      {saved && <p className="text-xs text-slate-500">Last saved {fmtDate(saved.recorded_on)}</p>}
      <button className="btn-primary w-full" disabled={isSubmitting}>{isSubmitting && <Spinner size={16} />}Save</button>
    </form>
  )
}
