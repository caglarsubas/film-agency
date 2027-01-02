import { useState } from 'react'
import { ArrowClockwiseIcon, CaretDownIcon, CheckCircleIcon, ClockIcon, LockKeyIcon, MagnifyingGlassIcon } from '@phosphor-icons/react'
import { useResource } from './api'
import { useLanguage } from './language'
import { Loading } from './shared'
import harbour from './art/harbour.svg'
import englishRules from './rules.en.json'
import { PilotPreview } from './Review'
import { ChatGPTReview, type Correction } from './ChatGPTReview'

interface Decision {id: string; title: string; answer: string; ref: string}
interface Submission {
  state: 'available'
  allowed: false
  work: string
  plan: string
  revision: string
  submitted_at: string
  verdict: string
  stage: string
  release_state: string
  active: number
  excluded: number
  issues: number
  prompt: string
  decisions: Decision[]
}
const titles = new Map(englishRules.map(rule => [rule.id, rule.title]))

type Billing = 'no_trial' | 'recorded' | 'reconcile' | 'settled'
interface Binding {
  revision: string
  state: string
  allowed: boolean
  requires_director: boolean
  takes: {take:string;provider:string;billing:Billing}[]
}

function PilotWorker() {
  const {t} = useLanguage()
  const {data} = useResource<Binding>('/api/pilot/worker')
  const providers = ['Higgsfield', 'Brioi', 'Loopling']
  const labels = {
    no_trial: t('No submission', 'Gönderim yok'),
    recorded: t('Trial recorded', 'Deneme kayıtlı'),
    reconcile: t('Check charge', 'Tutarı doğrula'),
    settled: t('Charge reconciled', 'Tutar doğrulandı'),
  }
  if (data?.revision !== 'v3' || data.state !== 'bound' || data.allowed !== false ||
      data.requires_director !== true || !Array.isArray(data.takes) || data.takes.length !== 3 ||
      !providers.every((name, i) => data.takes[i]?.provider === name.toLowerCase() &&
        data.takes[i].take === `T0${i+1}` && Object.hasOwn(labels, data.takes[i].billing))) return null
  return <section data-pilot-worker className="mt-6 border-y border-silver py-5">
    <div className="row flex-wrap justify-between gap-3">
      <h2>{t('v3 · Local pilot', 'v3 · Yerel pilot')}</h2>
      <p className="row text-sm"><LockKeyIcon size={17}/>{t('Submission locked','Gönderim kapalı')}</p>
    </div>
    <p className="note mt-2">{t(
      'Studio matched the shooting release when v3 was linked. Each new take needs your approval and a fresh panel check.',
      'Studio, v3 bağlandığında çekim iznini doğruladı. Her yeni çekim için onayınız ve güncel panel denetimi gerekir.')}</p>
    <dl className="mt-4 grid gap-3 sm:grid-cols-3">
      {data.takes.map(({take, billing}, i) => <div key={take} className="border-l-2 border-accent pl-3">
        <dt className="text-sm"><span className="numbers mr-2 text-accent">{take}</span>{providers[i]}</dt>
        <dd className="note mt-1">{labels[billing]}</dd>
      </div>)}
    </dl>
  </section>
}

interface DesktopContext {
  context_id: string
  synthetic: boolean
  project: string
  work: string
  shot: string
  revision: string
  allowed: boolean
  proposals_enabled: boolean
  proposal_version: number
  proposals: {version: number; correction: Correction; status: 'pending'}[]
}

function DesktopProposals() {
  const {t} = useLanguage()
  const {data, error, reload} = useResource<DesktopContext>('/api/v1/desktop/context')
  const loading = data === undefined && error === undefined
  const labels: Record<Correction,string> = {
    lock_wide: t('Hold one locked wide shot.', 'Geniş planı sabit tut.'),
    show_shoes: t('Keep both shoes in frame throughout.', 'Her iki ayakkabıyı da plan boyunca kadrajda tut.'),
    right_hand: t('Raise and lower the ticket with the right hand.', 'Bileti sağ elle kaldır ve indir.'),
    ferry_direction: t('Keep the ferry moving from left to right.', 'Vapur soldan sağa ilerlesin.'),
    hold_line: t('Keep the passenger behind the yellow line.', 'Yolcu sarı çizginin gerisinde kalsın.'),
  }
  // The archive above is v2. Only the separate, bounded context identifies the current shot.
  const current = data?.synthetic === true && data.allowed === false && data.project === 'D01' &&
    data.work === 'D01-S04' && data.shot === 'PILOT480' && typeof data.revision === 'string' &&
    /^v[1-9]\d{0,9}$/.test(data.revision) && typeof data.proposals_enabled === 'boolean' &&
    Array.isArray(data.proposals) && data.proposals.length <= 5 && data.proposal_version === data.proposals.length &&
    data.proposals.every((p, i) => p?.status === 'pending' && p.version === data.proposal_version - i &&
      typeof p.correction === 'string' && Object.hasOwn(labels, p.correction)) &&
    new Set(data.proposals.map(p => p.correction)).size === data.proposal_version
  return <><section data-desktop-proposals aria-labelledby="desktop-title" className="border-b border-silver py-5">
    <div className="row flex-wrap justify-between gap-2">
      <h2 id="desktop-title">{t('Desktop proposals', 'Masaüstü önerileri')}</h2>
      <button className="secondary text-sm" type="button" onClick={reload} disabled={loading}
        aria-label={t('Refresh Desktop proposals', 'Masaüstü önerilerini yenile')}>
        <ArrowClockwiseIcon size={17}/>{t('Refresh', 'Yenile')}
      </button>
    </div>
    <div aria-live="polite" aria-busy={loading}>
      {current ? <>
        <p className="note numbers mt-1 text-sm">
          <span className="text-accent">{data.shot} · {data.revision}</span>
          {' · '}{t('Synthetic shot', 'Örnek plan')}
          {!data.proposals_enabled && t(' · Read-only', ' · Salt okunur')}
        </p>
        {data.proposals.length ? <>
          <p className="note mt-3 text-sm">{t('Awaiting your review. The shot is unchanged.',
            'İncelemeniz bekleniyor. Planda değişiklik yapılmadı.')}</p>
          <ol className="mt-2 divide-y divide-silver">
            {data.proposals.map(p => <li key={p.version} className="flex items-baseline gap-3 py-2">
              <span className="numbers text-sm text-accent">#{p.version}</span>{labels[p.correction]}
            </li>)}
          </ol>
        </> : <p className="note mt-2">{t('No corrections proposed for this revision.',
          'Bu sürüm için düzeltme önerisi yok.')}</p>}
      </> : <p className="note mt-2">{loading ? t('Checking proposals…', 'Öneriler kontrol ediliyor…')
        : t('Studio could not verify the current proposals.', 'Stüdyo güncel önerileri doğrulayamadı.')}</p>}
    </div>
  </section>
    {current && <ChatGPTReview key={data.context_id} context={data} labels={labels} refreshContext={reload}/>}
  </>
}

export default function PilotSubmission() {
  const {t, language} = useLanguage()
  const snapshot = useResource<Submission | {state:'unavailable'}>('/api/pilot/submission')
  const [query, setQuery] = useState('')
  const data = snapshot.data
  if (!data) return <><Loading {...snapshot}/>{snapshot.error && <DesktopProposals/>}</>
  if (data.state !== 'available' || data.work !== 'demo-D01-S04' || data.revision !== 'v2' ||
      data.plan !== 'PILOT480' || data.allowed !== false || data.release_state !== 'no_release' ||
      data.stage !== 'AWAITING_HUMAN_REVIEW' || data.verdict !== 'GEÇER' || data.issues !== 0 ||
      typeof data.prompt !== 'string' || !data.prompt.trim() || data.active !== 70 || data.excluded !== 15 || !Array.isArray(data.decisions) ||
      data.decisions.length !== data.active || !Number.isFinite(Date.parse(data.submitted_at))) {
    return <><p role="alert">{t('No verified local copy of this submission is available.',
      'Bu başvurunun doğrulanmış yerel kopyası bulunamadı.')}</p><DesktopProposals/></>
  }
  const title = (rule: Decision) => language === 'en' ? titles.get(rule.id) ?? rule.title : rule.title
  const normalize = (s:string) => s.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('ı','i')
  const filter = normalize(query.trim())
  const results = data.decisions.filter(r => normalize([r.id,title(r),r.title,r.answer,r.ref].join(' ')).includes(filter))
  return <article data-pilot-submission>
    <div className="cover">
      <div className="flex min-w-0 flex-col justify-between gap-4 p-6 sm:p-8 md:min-h-[212px]">
        <div className="numbers text-sm">{data.work} · {data.plan} · {data.revision}</div>
        <h1 className="font-display text-[clamp(2.25rem,4.5vw,3.5rem)] leading-none">
          {t('Waiting at the pier', 'İskelede bekleyiş')}</h1>
        <p>{t('Pre-production Review · Local archive', 'Çekim Öncesi · Yerel arşiv')}</p>
      </div>
      <div className="relative order-first h-28 md:order-last md:h-auto"><img alt="" src={harbour}/></div>
    </div>
    <PilotWorker/>
    <DesktopProposals/>
    <div className="mt-6 grid items-start gap-6 md:grid-cols-[1fr_19rem] md:gap-10">
      <section>
        <h2>{t('Pilot prompt','Pilot istemi')}</h2>
        <p lang="en" className="mt-3 text-ink/90 leading-relaxed">{data.prompt}</p>
      </section>
      <section className="space-y-2 border-l-2 border-accent pl-4">
        <p className="note text-sm">{t('Submitted', 'Başvuru tarihi')} <time dateTime={data.submitted_at}>
          {new Date(data.submitted_at).toLocaleString(language, {dateStyle:'medium',timeStyle:'short'})}</time></p>
        <p className="row"><CheckCircleIcon size={18} className="text-accent"/>{t('v2 passed the document check','v2 belge kontrolünden geçti')}</p>
        <p className="row"><ClockIcon size={18}/>{t('Review pending when archived','Kayıt sırasında inceleme bekleniyordu')}</p>
        <p className="row"><LockKeyIcon size={18}/>{t('No shooting release for v2','v2 için çekim izni yok')}</p>
        <p className="note text-sm">{t('Check the latest revision and decision in Pre-production Review.',
          'Güncel sürümü ve kararı Çekim Öncesi panelinden kontrol edin.')}</p>
      </section>
    </div>
    <section className="mt-7" aria-label={t('Pilot readiness', 'Pilot hazırlığı')}>
      <PilotPreview submittedPrompt={data.prompt}/>
    </section>
    <section className="mt-7 border-t border-silver pt-5">
      <div className="row flex-wrap justify-between gap-4">
        <div>
          <h2>{t('Proposed decisions · v2', 'Önerilen kararlar · v2')}</h2>
          <p className="note numbers mt-1">{data.active} {t('active rules','etkin kural')} · {data.excluded} {t('excluded','kapsam dışı')} · {data.issues} {t('open issues','açık madde')}</p>
        </div>
        <label className="relative w-full sm:w-72">
          <MagnifyingGlassIcon size={19} className="absolute left-3 top-3.5 text-ink/70"/>
          <input type="search" className="pl-10" value={query} onChange={e => setQuery(e.target.value)}
            aria-label={t('Search decisions','Kararlarda ara')} placeholder={t('Search decisions','Kararlarda ara')}/>
        </label>
      </div>
      <p className="note my-3 text-sm">{t('Decisions and references appear in the original Turkish.',
        'Kararlar ve kaynaklar başvurudaki özgün metinle gösterilir.')}</p>
      {!results.length && <p role="status">{t('No matching decisions.', 'Eşleşen karar yok.')}</p>}
      {results.map(r => <details key={r.id} className="border-t border-silver" data-decision={r.id}>
        <summary className="row gap-3 py-3 font-medium">
          <span className="numbers w-10 shrink-0 text-accent">{r.id}</span>
          {title(r)}<CaretDownIcon size={18} className="caret ml-auto shrink-0"/>
        </summary>
        <div className="mb-5 max-w-[75ch] break-words sm:ml-[52px]" lang="tr">
          <p>{r.answer}</p><p className="note mt-2 text-sm">{r.ref}</p>
        </div>
      </details>)}
    </section>
  </article>
}
