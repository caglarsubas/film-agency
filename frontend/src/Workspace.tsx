import { useState } from 'react'
import { BookOpenIcon, CaretDownIcon, ChatCircleDotsIcon, ClockCounterClockwiseIcon,
  ColumnsIcon, FilesIcon, LockKeyIcon, PathIcon, ArrowUpRightIcon } from '@phosphor-icons/react'
import { motion } from 'framer-motion'
import { type Application, type Detail, type Panel, type Project, type Work, useResource } from './api'
import { useLanguage } from './language'
import { Loading, Result } from './shared'
import { Editor, Questions } from './Editor'
import { Routes, Rules } from './Review'

export function Workspace({project, work}: {project: Project; work: Work}) {
  const {t} = useLanguage()
  const base = `/api/projects/${encodeURIComponent(project.project_id)}/works/${encodeURIComponent(work.work_id)}`
  const detail = useResource<Detail>(base + '?scenario=normal')
  if (!detail.data) return <div className="mt-8"><Loading {...detail}/></div>
  const data = detail.data
  const current = data.applications.find(a => a.attempt === data.current_attempt)
  if (!current || data.project_id !== project.project_id || data.work_id !== work.work_id)
    return <p role="alert" className="surface mt-6">{t('This submission belongs to a different scene. Refresh the page.', 'Başvuru seçilen sahneyle eşleşmiyor. Sayfayı yenileyin.')}</p>
  return <Desk base={base} data={data} current={current}/>
}

const tabs = [
  ['application', 'Submission', 'Başvuru', FilesIcon], ['route', 'Route test', 'Rota provası', PathIcon],
  ['rules', 'Rules', 'Kurallar', BookOpenIcon], ['questions', 'Questions', 'Sorular', ChatCircleDotsIcon],
] as const

function Desk({base, data, current}: {base: string; data: Detail; current: Application}) {
  const {t, attemptLabel, example} = useLanguage()
  const [tab, setTab] = useState<typeof tabs[number][0]>('application')
  const [attempt, setAttempt] = useState(current.attempt)
  const [questions, setQuestions] = useState(data.questions)
  const selected = data.applications.find(a => a.attempt === attempt) ?? current
  const latest = selected.attempt === current.attempt
  const showRules = () => setTab('rules')
  const showAttempt = (n: number) => { setAttempt(n); setTab('application') }
  return <>
    <nav aria-label={t('Scene sections', 'Çalışma bölümleri')} className="tabs mb-6 sm:mb-8">
      {tabs.map(([id, en, tr, Icon]) => <button key={id} aria-pressed={tab === id}
        onClick={() => setTab(id)}>
        <Icon size={20} weight={tab === id ? 'fill' : 'regular'}/>
        {t(en, tr)}
        {id === 'questions' && questions.length > 0 &&
          <span className="numbers hidden rounded bg-silver/25 px-1.5 sm:inline">{questions.length}</span>}
        {tab === id && <motion.span layoutId="tab" className="tab-line" transition={{type: 'spring', stiffness: 340, damping: 33}}/>}
      </button>)}
    </nav>
    <div className="grid items-start gap-8 md:grid-cols-[minmax(0,1fr)_273px] xl:grid-cols-[minmax(0,1fr)_326px] xl:gap-10">
      <div className="min-w-0">
        <div hidden={tab !== 'application'}>
          <section className="surface">
            <Summary item={selected} text={example(data.project_id, selected.summary, data.work_id)}
              latest={latest} onRules={showRules} back={() => setAttempt(current.attempt)}/>
            <div hidden={!latest}><Editor base={base} attempt={current.attempt} initial={data.draft}/></div>
          </section>
        </div>
        <div hidden={tab !== 'route'}><Routes base={base} attempt={current.attempt} initial={data.trials}/></div>
        {tab === 'rules' && <Rules application={selected}/>}
        <div hidden={tab !== 'questions'}><Questions base={base} attempt={current.attempt}
          questions={questions} update={setQuestions}/></div>
      </div>
      <div className="min-w-0 space-y-6 border-t border-silver pt-6 md:border-l md:border-t-0 md:pl-6 md:pt-0 xl:pl-9">
        {data.project_id === 'D01' && data.work_id === 'D01-S04' &&
          <div className="row flex-wrap gap-x-5 font-medium text-accent">
            <a href="#work=demo-D01-S04" target="_blank" rel="noopener" className="row hover:underline">
              <FilesIcon size={18}/>{t('Pilot submission', 'Pilot başvurusu')}
            </a>
            <a href="#pilot-videos" target="_blank" rel="noopener" className="row hover:underline">
              <ColumnsIcon size={18}/>{t('Pilot videos','Pilot videoları')}
            </a>
          </div>}
        <Permission base={base} normal={data.panel} attempt={current.attempt}/>
        <section className="border-t border-silver pt-5">
          <h3 className="row mb-2"><ClockCounterClockwiseIcon size={20}/>{t('Submission history','Başvuru geçmişi')}</h3>
          <ul className="divide-y divide-silver/60">
            {[...data.applications].sort((a,b) => b.attempt - a.attempt).map(a =>
              <li key={a.attempt}>
                <button className="row w-full flex-wrap justify-between py-3 text-left hover:text-carriage"
                  onClick={() => showAttempt(a.attempt)} aria-pressed={tab === 'application' && a.attempt === attempt}>
                  <span className="row">
                    <span className={`numbers rounded px-1.5 py-0.5 ${tab === 'application' && a.attempt === attempt ? 'bg-ink text-paper' : 'bg-silver/30'}`}>{a.revision}</span>
                    {attemptLabel(a.attempt)}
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

function Summary({item, text, latest, onRules, back}: {item: Application; text: string; latest: boolean; onRules: () => void; back: () => void}) {
  const {t, submission} = useLanguage()
  return <div className="space-y-3">
    <div className="row flex-wrap justify-between">
      <h2>{submission(item.attempt)}</h2>
      <Result value={item.result}/>
    </div>
    <p className="text-ink/85">{text}</p>
    <div className="row flex-wrap items-start justify-between gap-x-4">
      <button onClick={onRules} className="row gap-1 py-1 font-medium text-carriage hover:underline">
        {item.active.length} {t('active rules', 'etkin kural')} <ArrowUpRightIcon size={17}/>
      </button>
      <details className="ml-auto flex-1 text-right open:basis-full">
        <summary className="inline-flex items-center gap-1 whitespace-nowrap py-1 text-ink/75 hover:text-ink">
          {t('Versions','Sürümler')}<CaretDownIcon size={15} className="caret transition-transform"/>
        </summary>
        <dl className="note mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-md bg-silver/20 p-3 text-left">
          <dt>{t('Script','Senaryo')}</dt><dd>{item.revision}</dd>
          <dt>{t('Decision','Karar')}</dt><dd className="break-all">{item.epoch}</dd>
          <dt>{t('Rulebook','Kural kitabı')}</dt><dd className="numbers break-all">{item.edition}</dd>
        </dl>
      </details>
    </div>
    {!latest && <div className="border-t border-silver pt-4">
      <p className="note mb-3">{t('This submission is archived. Open the latest submission to edit the draft.', 'Bu başvuru arşivde. Taslak yalnız güncel başvuruda düzenlenir.')}</p>
      <button className="secondary" onClick={back}>{t('Open latest submission','Güncel başvuruya dön')}</button>
    </div>}
  </div>
}

const scenarios = {
  normal: ['Normal response', 'Normal yanıt'], missing: ['Missing details', 'Eksik bilgi'],
  disconnected: ['Connection lost', 'Bağlantı hatası'], stale: ['Old submission', 'Eski deneme'],
  wrong_work: ['Different scene', 'Başka çalışma'], expired: ['Expired permission', 'Süresi geçmiş izin'],
} as const
const panelText: Record<string, string> = {
  normal: 'A passing submission still needs a live decision and a check for this action.',
  missing: 'The decision is incomplete. Shooting permission could not be verified.',
  disconnected: 'The panel is unavailable. Previous permissions cannot be reused.',
  stale: 'The response refers to an earlier submission or version.',
  wrong_work: 'The response belongs to a different scene.',
  expired: 'Permission for this action has expired.',
}

function PanelMessage({panel}: {panel: Panel}) {
  const {t} = useLanguage()
  return <p className="note" role="status">{t(panelText[panel.state] ?? 'Permission could not be verified.', panel.message)}</p>
}

function Scenario({url}: {url: string}) {
  const resource = useResource<Detail>(url)
  if (!resource.data) return <Loading {...resource}/>
  return <PanelMessage panel={resource.data.panel}/>
}

function Permission({base, normal, attempt}: {base: string; normal: Panel; attempt: number}) {
  const {t, attemptLabel} = useLanguage()
  const [value, setValue] = useState('normal')
  return <section className="surface">
    <div className="row flex-wrap justify-between">
      <h3>{t('Shooting permission','Çekim izni')}</h3>
      <span className="row gap-1.5 font-medium"><LockKeyIcon size={18} weight="fill"/>{t('Locked','Kapalı')}</span>
    </div>
    <p className="note mt-1">{t('Current submission','Güncel başvuru')} · {attemptLabel(attempt)}</p>
    <div className="mt-5 space-y-2">
      <label htmlFor="scenario">{t('Simulated panel response','Örnek panel yanıtı')}</label>
      <select id="scenario" value={value} onChange={e => setValue(e.target.value)}>
        {Object.entries(scenarios).map(([id, [en, tr]]) => <option value={id} key={id}>{t(en, tr)}</option>)}
      </select>
      {value === 'normal' ? <PanelMessage panel={normal}/> : <Scenario url={base + '?scenario=' + encodeURIComponent(value)}/>}
    </div>
  </section>
}
