import { Activity, Droplets, HeartPulse } from 'lucide-react'
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { fmtDate } from '../utils/format'

const TONE = {
  low: 'border-emerald-200 bg-emerald-50/70 text-emerald-800', moderate: 'border-amber-200 bg-amber-50/70 text-amber-800',
  high: 'border-rose-200 bg-rose-50/70 text-rose-800', insufficient: 'border-slate-200 bg-slate-50 text-slate-600',
}
const PARAM = { normal: 'text-slate-700', borderline: 'font-semibold text-amber-700', high: 'font-semibold text-rose-700', low: 'font-semibold text-rose-700', info: 'text-slate-500' }

function Explain({ set }) {
  const data = set.items.map((i) => ({ ...i, name: i.value ? `${i.label} (${i.value})` : i.label }))
  const fmt = (v) => (set.unit === 'points' ? `${v > 0 ? '+' : ''}${v.toFixed(1)} points` : `risk × ${Math.exp(v).toFixed(2)}`)
  return (
    <div className="mt-4 rounded-xl bg-white/80 p-3 text-slate-700">
      <div className="text-xs font-semibold">{set.title}</div>
      <div style={{ height: 34 + data.length * 30 }} className="mt-1">
        <ResponsiveContainer>
          <BarChart data={data} layout="vertical" margin={{ left: 0, right: 12, top: 4, bottom: 4 }}>
            <XAxis type="number" hide domain={['dataMin', 'dataMax']} />
            <YAxis type="category" dataKey="name" width={150} tick={{ fontSize: 11 }} axisLine={false} tickLine={false} />
            <ReferenceLine x={0} stroke="#94a3b8" />
            <Tooltip formatter={(v) => [fmt(v), 'Effect']} labelStyle={{ fontSize: 12 }} />
            <Bar dataKey="effect" radius={3} barSize={14}>{data.map((d) => <Cell key={d.key} fill={d.effect >= 0 ? '#e11d48' : '#0d9488'} />)}</Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-[11px] leading-snug text-slate-500"><span className="font-semibold text-rose-600">Red</span> raises risk, <span className="font-semibold text-teal-600">teal</span> lowers it. {set.note}</p>
    </div>
  )
}

function Card({ title, icon: Icon, r }) {
  return (
    <div className={`rounded-2xl border p-4 ${TONE[r.level]}`}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm font-semibold"><Icon size={16} />{title}</div>
        <span className="rounded-full bg-white/80 px-2.5 py-0.5 text-xs font-bold">{r.label}</span>
      </div>
      {r.probabilities.length > 0 && (
        <div className="mt-3 flex gap-6">
          {r.probabilities.map((p) => (
            <div key={p.label}><div className="text-3xl font-bold leading-none">{p.value}%</div><div className="mt-1 text-xs opacity-80">{p.label} risk</div></div>
          ))}
        </div>
      )}
      {r.scores.length > 0 && (
        <ul className="mt-3 space-y-1.5 text-xs">
          {r.scores.map((s) => <li key={s.label} className="rounded-lg bg-white/70 px-2.5 py-1.5"><span className="font-semibold">{s.label}: {s.value}</span><span className="block opacity-80">{s.band}</span></li>)}
        </ul>
      )}
      {r.model && <p className="mt-2 text-[11px] opacity-80">{r.model}</p>}
      {r.message && <p className="mt-2 text-xs leading-relaxed">{r.message}</p>}
      {r.parameters.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs">
          {r.parameters.map((p) => (
            <li key={p.key} className="flex justify-between gap-2 rounded-lg bg-white/60 px-2 py-1">
              <span className="text-slate-600">{p.label}</span>
              <span className={PARAM[p.status]}>{p.value} {p.unit}{p.reference ? <span className="ml-1 font-normal text-slate-400">({p.reference})</span> : null}</span>
            </li>
          ))}
        </ul>
      )}
      {r.explain.map((e) => <Explain key={e.title} set={e} />)}
      {r.source_date && <p className="mt-2 text-[11px] opacity-80">Source report: {fmtDate(r.source_date)}</p>}
    </div>
  )
}

export default function RiskCards({ risk }) {
  return (
    <div>
      <div className="grid gap-3 xl:grid-cols-3">
        <Card title="Kidney" icon={Droplets} r={risk.kidney} />
        <Card title="Heart" icon={HeartPulse} r={risk.heart} />
        <Card title="Liver" icon={Activity} r={risk.liver} />
      </div>
      <p className="mt-3 text-xs text-slate-500">{risk.method} · Calculated {fmtDate(risk.prediction_date)} · {risk.disclaimer}</p>
    </div>
  )
}
