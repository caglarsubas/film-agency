import { useState } from 'react'
import { BookOpenIcon, CaretDownIcon, ChatCircleDotsIcon, ClockCounterClockwiseIcon,
  FilesIcon, LockKeyIcon, PathIcon, ArrowUpRightIcon } from '@phosphor-icons/react'
import { motion } from 'framer-motion'
import { type Application, type Detail, type Panel, type Project, type Work, useResource } from './api'
import { Loading, Result } from './shared'
import { Editor, Questions } from './Editor'
import { Routes, Rules } from './Review'

export function Workspace({project, work}: {project: Project; work: Work}) {
  const base = `/api/projects/${encodeURIComponent(project.project_id)}/works/${encodeURIComponent(work.work_id)}`
  const detail = useResource<Detail>(base + '?scenario=normal')
  if (!detail.data) return <div className="mt-8"><Loading {...detail}/></div>
  const data = detail.data
  const current = data.applications.find(a => a.attempt === data.current_attempt)
  if (!current || data.project_id !== project.project_id || data.work_id !== work.work_id)
    return <p role="alert" className="surface mt-6">Başvuru seçilen sahneyle eşleşmiyor. Sayfayı yenileyin.</p>
  return <Desk base={base} data={data} current={current}/>
}

const tabs = [
  ['application', 'Başvuru', FilesIcon], ['route', 'Rota provası', PathIcon],
  ['rules', 'Kurallar', BookOpenIcon], ['questions', 'Sorular', ChatCircleDotsIcon],
] as const

function Desk({base, data, current}: {base: string; data: Detail; current: Application}) {
  const [tab, setTab] = useState<typeof tabs[number][0]>('application')
  const [attempt, setAttempt] = useState(current.attempt)
  const [questions, setQuestions] = useState(data.questions)
  const selected = data.applications.find(a => a.attempt === attempt) ?? current
  const latest = selected.attempt === current.attempt
  const showRules = () => setTab('rules')
  const showAttempt = (n: number) => { setAttempt(n); setTab('application') }
  return <>
    <nav aria-label="Çalışma bölümleri" className="tabs mb-6">
      {tabs.map(([id, label, Icon]) => <button key={id} aria-pressed={tab === id}
        onClick={() => setTab(id)}>
        <Icon size={19} weight={tab === id ? 'duotone' : 'regular'}/>
        {label}
        {id === 'questions' && questions.length > 0 &&
          <span aria-label={`${questions.length} soru`} className="mono hidden rounded bg-wash px-1 text-sea sm:inline">{questions.length}</span>}
        {tab === id && <motion.span layoutId="tab" className="tab-line" transition={{type: 'spring', stiffness: 340, damping: 33}}/>}
      </button>)}
    </nav>
    <div className="grid items-start gap-6 md:grid-cols-[minmax(0,1fr)_258px] xl:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0">
        <div hidden={tab !== 'application'}>
          <section className="surface">
            <Summary item={selected} latest={latest} onRules={showRules} back={() => setAttempt(current.attempt)}/>
            <div hidden={!latest}><Editor base={base} attempt={current.attempt} initial={data.draft}/></div>
          </section>
        </div>
        <div hidden={tab !== 'route'}><Routes base={base} attempt={current.attempt} initial={data.trials}/></div>
        {tab === 'rules' && <Rules application={selected}/>}
        <div hidden={tab !== 'questions'}><Questions base={base} attempt={current.attempt}
          questions={questions} update={setQuestions}/></div>
      </div>
      <div className="space-y-6">
        <Permission base={base} normal={data.panel} attempt={current.attempt}/>
        <section className="px-1">
          <h3 className="row mb-2"><ClockCounterClockwiseIcon size={18}/>Başvuru geçmişi</h3>
          <ul className="divide-y divide-line">
            {[...data.applications].sort((a,b) => b.attempt - a.attempt).map(a =>
              <li key={a.attempt}>
                <button className="row w-full justify-between rounded-md py-3 text-left text-[13px] hover:text-sea"
                  onClick={() => showAttempt(a.attempt)} aria-pressed={tab === 'application' && a.attempt === attempt}>
                  <span className="row">
                    <span className={`mono rounded px-1.5 py-1 ${tab === 'application' && a.attempt === attempt ? 'bg-sea text-white' : 'bg-[#e4ebe7]'}`}>{a.revision}</span>
                    {a.attempt}. deneme
                  </span>
                  <Result value={a.result}/>
                </button>
              </li>)}
          </ul>
        </section>
      </div>
    </div>
  </>
}

function Summary({item, latest, onRules, back}: {item: Application; latest: boolean; onRules: () => void; back: () => void}) {
  return <div className="space-y-3">
    <div className="row flex-wrap justify-between">
      <h2>{item.attempt}. başvuru</h2>
      <Result value={item.result}/>
    </div>
    <p className="text-[15px] leading-relaxed text-[#364b46]">{item.summary}</p>
    <div className="row flex-wrap justify-between gap-x-4">
      <button onClick={onRules} className="row gap-1 py-1 text-[13px] font-medium text-sea hover:underline">
        {item.active.length} etkin kural <ArrowUpRightIcon size={15}/>
      </button>
      <details className="group ml-auto flex-1 text-right">
        <summary className="inline-flex items-center gap-1 whitespace-nowrap py-1 text-[13px] text-muted hover:text-ink">
          Sürümler<CaretDownIcon size={13} className="caret transition-transform"/>
        </summary>
        <dl className="note mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-lg bg-paper p-3 text-left">
          <dt>Senaryo</dt><dd>{item.revision}</dd>
          <dt>Karar</dt><dd className="break-all">{item.epoch}</dd>
          <dt>Kural kitabı</dt><dd className="mono break-all leading-relaxed">{item.edition}</dd>
        </dl>
      </details>
    </div>
    {!latest && <div className="border-t border-line pt-4">
      <p className="note mb-3">Bu başvuru arşivde. Taslak yalnız güncel başvuruda düzenlenir.</p>
      <button className="secondary" onClick={back}>Güncel başvuruya dön</button>
    </div>}
  </div>
}

const scenarios = {
  normal: 'Normal yanıt', missing: 'Eksik bilgi', disconnected: 'Bağlantı hatası',
  stale: 'Eski deneme', wrong_work: 'Başka çalışma', expired: 'Süresi geçmiş izin',
}
function Scenario({url}: {url: string}) {
  const resource = useResource<Detail>(url)
  if (!resource.data) return <Loading {...resource}/>
  return <p className="note" role="status">{resource.data.panel.message}</p>
}

function Permission({base, normal, attempt}: {base: string; normal: Panel; attempt: number}) {
  const [value, setValue] = useState('normal')
  return <section className="surface space-y-4">
    <div className="row flex-wrap justify-between">
      <h3>Çekim izni</h3>
      <span className="row gap-1.5 rounded-md bg-[#f7ecda] px-2 py-1 text-xs font-medium text-[#77491b]"><LockKeyIcon size={15} weight="fill"/>Kapalı</span>
    </div>
    <p className="note">Güncel başvuru · {attempt}. deneme</p>
    <div className="space-y-2 border-t border-line pt-4">
      <label htmlFor="scenario" className="text-[13px]">Panel yanıtı</label>
      <select id="scenario" value={value} onChange={e => setValue(e.target.value)}>
        {Object.entries(scenarios).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select>
      {value === 'normal' ? <p role="status" className="note">{normal.message}</p>
        : <Scenario url={base + '?scenario=' + encodeURIComponent(value)}/>}
    </div>
  </section>
}
