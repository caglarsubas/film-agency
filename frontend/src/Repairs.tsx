import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRightIcon, CaretDownIcon, CaretLeftIcon, CaretRightIcon,
  CheckCircleIcon, LockKeyIcon, NotebookIcon } from '@phosphor-icons/react'
import { api, RequestError, useResource } from './api'
import { names, providers, type Provider } from './comparisonLabels'
import { expectedTextVariant, pilotRoutes } from './ComparisonDraft'
import { AgentReviewPanel, validAgentReview, type AgentReview, type Round } from './ReviewAgents'
import { useLanguage } from './language'
import { Loading } from './shared'

export type Work = {
  project:string; work:string; title:string; revision:string; clip:string; review_key:string; fps:number; frames:number
}
type Take = {id:string; title:string; take_key:string; frames:number; fps:number}
type Route = 'inspect'|'edit'|'alternate'|'regenerate'
type Outcome = 'improved'|'regressed'|'inconclusive'
type State = 'planned'|'feedback'|'stale'|Outcome
type Lesson = {id:string; title:string; source:string; feedback:string; fix:string; outcome:string; rule:string; number:number|null}
type Entry = {
  version:number; kind:'feedback'|'recheck'; frame:number; note:string; route:Route|null; outcome:Outcome|null
  take_id:string|null; take_frame:number|null; adjacent:boolean|null; preserved:boolean|null; earlier?:true
}
type Assessment = {
  result:'aligned'|'different'|'partial'|'decision'; expected:string; observed:string; next_step:string; points:number[]
}
type Brief = {
  key:string; revision:string; attempt:number; fps:number; frames:number
  shots:{code:string; start:number; end_exclusive:number; action:string}[]
  assessment:Assessment|null
}
type Coverage = {
  id:string; source:'take'|'cut'|'historical'|'rehearsal'; source_key:string; title:string; shot:string
  guide_frame:number; frames:number; fps:number; start:number; end_exclusive:number; cue:number
  use:'timing'|'partial'|'reference'|'exclude'; finding:string; next_step:string; fit:'short'|'exact'|'long'
}
const checkOwners = {action:'direction',continuity:'continuity',timing:'editing',joins:'qc'} as const
type Reference = {card:string;clip:string;frame:number;purpose:'keep'|'avoid'|'context';note:string}
export type CorrectionPlan = {
  key:string;shot:string;mode:'study'|'decision'|'preserve';rationale:string;prompt:string;probe:string|null
  references:Reference[]
  checks:{kind:keyof typeof checkOwners;owner:typeof checkOwners[keyof typeof checkOwners];observation:string;test:string;status:'unchecked'}[]
  variants:{provider:Provider;model:string;request_sha256:string}[]
}
export type Plan = {
  id:string; key:string; title:string; start:number; end_exclusive:number; marker:number; reference:string|null; candidate_ids:string[]
  focus:string; route:Route; reason:string; preserve:string; change:string; check:string
  lesson_ids:string[]; state:State; version:number; events:Entry[]; prompt_delta:string|null; review_only?:boolean; brief?:Brief
  coverage?:Coverage[]
  correction?:CorrectionPlan
  agent_review?:AgentReview
}
type Index = {version:1; allowed:false; network:false; submissions:0; works:Work[]}
type Board = Index & {
  lessons:Lesson[]; plans:Plan[]; takes:Take[]
  coverage_unavailable?:true; corrections_unavailable?:true; agents_unavailable?:true
}
type Receipt = {allowed:false; version:number; request_id:string}

const endpoint = '/api/v1/repair-plans'
const link = (w:Work) => '#repairs/'+w.project+'/'+w.work
const label = 'text-xs font-medium uppercase tracking-[.1em] text-ink/70'
const slug = /^[a-z0-9][a-z0-9_-]{0,63}$/
const digest = /^[a-f0-9]{64}$/
const routes:Route[] = ['inspect','edit','alternate','regenerate']
const outcomes:Outcome[] = ['inconclusive','regressed','improved']
const frameCount = (clip:{frames:number;fps:number}) => Number.isSafeInteger(clip.frames) && clip.frames>0 &&
  Number.isFinite(clip.fps) && clip.fps>0

function safeIndex(data:Index) {
  return data?.allowed === false && data.network === false && data.submissions === 0 && data.version === 1 &&
    Array.isArray(data.works) && data.works.every(w=>w && [w.project,w.work,w.clip].every(v=>typeof v==='string' && slug.test(v)) &&
      typeof w.review_key==='string' && digest.test(w.review_key) && typeof w.title==='string' && typeof w.revision==='string' && frameCount(w)) &&
    new Set(data.works.map(link)).size===data.works.length
}

const inPlan = (plan:Plan, frame:number) => frame>=plan.start && frame<plan.end_exclusive

function validBrief(plan:Plan,work:Work) {
  const b=plan.brief
  if (b===undefined) return true
  if (!b || typeof b.key!=='string' || !digest.test(b.key) || b.revision!==work.revision ||
    !Number.isSafeInteger(b.attempt) || b.attempt<1 || !frameCount(b) ||
    !Array.isArray(b.shots) || !b.shots.length || !b.shots.every((s,i)=>s &&
      typeof s.code==='string' && /^[A-Za-z0-9_-]{1,32}$/.test(s.code) && typeof s.action==='string' && !!s.action.trim() &&
      (!i || s.start>=b.shots[i-1].end_exclusive) && Number.isSafeInteger(s.start) &&
      Number.isSafeInteger(s.end_exclusive) && s.start>=0 && s.start<s.end_exclusive && s.end_exclusive<=b.frames)) return false
  if (new Set(b.shots.map(s=>s.code)).size!==b.shots.length) return false
  const a=b.assessment
  return a===null || (!!a && ['aligned','different','partial','decision'].includes(a.result) &&
    (a.result==='different' || plan.review_only===true) && [a.expected,a.observed,a.next_step].every(v=>typeof v==='string' && v.trim()) &&
    Array.isArray(a.points) && a.points.some(f=>inPlan(plan,f)) &&
    a.points.every((f,i)=>Number.isSafeInteger(f) && f>=0 && f<work.frames && (!i || f>a.points[i-1])))
}

function validCoverage(plan:Plan,work:Work,data:Board) {
  const items=plan.coverage
  if (items===undefined) return true
  const brief=plan.brief
  const assessment=brief?.assessment
  if (data.coverage_unavailable || plan.state==='stale' || !brief || !assessment ||
    !Array.isArray(items) || !items.length || items.length>16) return false
  return items.every(item=>{
    if (!item || typeof item.id!=='string' || !slug.test(item.id) || item.id===work.clip ||
      typeof item.source_key!=='string' || !digest.test(item.source_key) || item.source_key===work.review_key ||
      ![item.title,item.finding,item.next_step].every(v=>typeof v==='string' && v.trim() && v.length<=600 && !v.includes('\0')) ||
      !assessment.points.includes(item.guide_frame) || !inPlan(plan,item.guide_frame) ||
      !frameCount(item) || item.fps>1000 ||
      ![item.start,item.cue,item.end_exclusive].every(Number.isSafeInteger) ||
      item.start<0 || item.cue<item.start || item.cue>=item.end_exclusive || item.end_exclusive>item.frames ||
      !['timing','partial','reference','exclude'].includes(item.use)) return false
    const shot=brief.shots.find(s=>s.code===item.shot)
    if (!shot) return false
    const delta=(item.end_exclusive-item.start)*brief.fps - (shot.end_exclusive-shot.start)*item.fps
    if (item.fit!==(delta<0 ? 'short' : delta>0 ? 'long' : 'exact')) return false
    if (item.source==='take') return plan.events.some(e=>e.kind==='recheck' && e.take_id===item.id) &&
      data.takes.some(v=>v.id===item.id && v.take_key===item.source_key &&
        v.frames===item.frames && v.fps===item.fps)
    if (data.takes.some(v=>v.id===item.id)) return false
    if (item.source==='historical' || item.source==='rehearsal') return /^result-[a-f0-9]{24}$/.test(item.id)
    return item.source==='cut'
  }) && new Set(items.map(item=>item.id)).size===items.length
}

function validStudy(probe:string|null,variants:CorrectionPlan['variants'],original:string) {
  return typeof probe==='string' && !!probe.trim() && [...probe].length<=2000 && probe.trim()!==original.trim() &&
    !/[\0\ud800-\udfff]|:\/\/|\b(?:file|data|https?):/iu.test(probe) &&
    variants.length===providers.length && variants.every((v,i)=>v && v.provider===providers[i] &&
      v.model===pilotRoutes[v.provider].model && typeof v.request_sha256==='string' && digest.test(v.request_sha256)) &&
    new Set(variants.map(v=>v.request_sha256)).size===providers.length
}

function validCorrection(plan:Plan,work:Work,data:Board) {
  const c=plan.correction
  if (c===undefined) return true
  const text=(s:string,max=600)=>typeof s==='string' && !!s.trim() && Array.from(s).length<=max && !s.includes('\0')
  if (!c || data.coverage_unavailable || data.corrections_unavailable || plan.state==='stale' ||
    typeof c.key!=='string' || !digest.test(c.key) || !plan.brief?.shots.some(s=>s.code===c.shot) ||
    !['study','decision','preserve'].includes(c.mode) || (plan.brief.assessment?.result==='decision' && c.mode!=='decision') ||
    (plan.brief.assessment?.result==='aligned' && c.mode==='study') ||
    !text(c.prompt,2000) || !text(c.rationale) || !Array.isArray(c.variants)) return false
  if (c.mode==='study') {
    if (!validStudy(c.probe,c.variants,c.prompt)) return false
  } else if (c.probe!==null || c.variants.length) return false
  if (!Array.isArray(c.checks) || c.checks.length<4 || c.checks.length>12 ||
    !c.checks.every(row=>row && row.status==='unchecked' && typeof row.kind==='string' &&
      Object.hasOwn(checkOwners,row.kind) && row.owner===checkOwners[row.kind] && text(row.observation) && text(row.test)) ||
    new Set(c.checks.map(row=>row.kind)).size!==Object.keys(checkOwners).length ||
    new Set(c.checks.map(row=>row.test.trim())).size!==c.checks.length) return false
  return Array.isArray(c.references) && c.references.length>=2 && c.references.length<=12 && c.references.every(r=>{
    if (!r || !Number.isSafeInteger(r.frame) || r.frame<0 || !text(r.note) ||
      !['keep','avoid','context'].includes(r.purpose)) return false
    const card=data.plans.find(p=>p.id===r.card)
    if (!card?.brief || !card.lesson_ids.length || card.state==='stale') return false
    if (r.clip===work.clip) return r.card===plan.id && r.frame<work.frames
    const excerpt=card.coverage?.find(item=>item.id===r.clip)
    return excerpt && r.frame>=excerpt.start && r.frame<excerpt.end_exclusive &&
      !(r.purpose==='keep' && (excerpt.use==='exclude' || excerpt.use==='timing'))
  }) && c.references.some(r=>r.card===plan.id && r.clip===work.clip) &&
    new Set(c.references.map(r=>r.clip+'/'+r.frame)).size===c.references.length
}

function validBoard(data:Board,work:Work) {
  const matches = (v:Work) => (Object.keys(work) as (keyof Work)[]).every(k=>work[k]===v[k])
  return safeIndex(data) && data.works.length===1 && matches(data.works[0]) &&
    (data.coverage_unavailable===undefined || data.coverage_unavailable===true) &&
    (data.corrections_unavailable===undefined || data.corrections_unavailable===true) &&
    (data.agents_unavailable===undefined || data.agents_unavailable===true) &&
    Array.isArray(data.takes) && data.takes.every(v=>v && typeof v.id==='string' && slug.test(v.id) &&
      typeof v.title==='string' && typeof v.take_key==='string' && digest.test(v.take_key) && frameCount(v)) &&
    new Set(data.takes.map(v=>v.id)).size===data.takes.length &&
    Array.isArray(data.lessons) && data.lessons.every(l=>l &&
      [l.id,l.title,l.source,l.feedback,l.fix,l.outcome,l.rule].every(v=>typeof v==='string')) &&
    Array.isArray(data.plans) && data.plans.every(p=>p && typeof p.id==='string' && slug.test(p.id) &&
      typeof p.key==='string' && digest.test(p.key) && (p.reference===null || data.takes.some(v=>v.id===p.reference)) &&
      Number.isSafeInteger(p.marker) && p.marker>=0 && p.marker<=p.start &&
      Array.isArray(p.candidate_ids) && p.candidate_ids.every(id=>id!==p.reference && data.takes.some(t=>t.id===id)) &&
      Number.isSafeInteger(p.start) && Number.isSafeInteger(p.end_exclusive) &&
      p.start>=0 && p.start<p.end_exclusive && p.end_exclusive<=work.frames &&
      Number.isSafeInteger(p.version) && p.version>=0 && routes.includes(p.route) && validBrief(p,work) &&
      (p.review_only===undefined || typeof p.review_only==='boolean') &&
      !(p.review_only && (p.route==='regenerate' || p.prompt_delta!==null)) &&
      ['planned','feedback','stale',...outcomes].includes(p.state) &&
      [p.title,p.focus,p.reason,p.change,p.preserve,p.check].every(v=>typeof v==='string') &&
      (p.prompt_delta===null || typeof p.prompt_delta==='string') &&
      Array.isArray(p.lesson_ids) && p.lesson_ids.every(id=>data.lessons.some(l=>l.id===id)) &&
      Array.isArray(p.events) && p.events.length===p.version &&
      (!p.events.at(-1)?.earlier || (p.prompt_delta===null && (p.state==='planned' || p.state==='stale'))) &&
      p.events.every((e,i)=>e && typeof e.note==='string' && e.version===i+1 && e.frame>=p.start && e.frame<p.end_exclusive &&
        (e.earlier===undefined || (e.earlier===true && !!p.brief && (!i || p.events[i-1].earlier===true))) &&
        Number.isSafeInteger(e.frame) && (e.kind==='feedback' ? !!e.route && routes.includes(e.route)
          : e.kind==='recheck' && !!e.outcome && outcomes.includes(e.outcome) && typeof e.take_id==='string' &&
            !p.candidate_ids.includes(e.take_id) && Number.isSafeInteger(e.take_frame) &&
            (e.outcome!=='improved' || (e.adjacent===true && e.preserved===true)))) && validCoverage(p,work,data)) &&
    new Set(data.plans.map(p=>p.id)).size===data.plans.length && data.plans.every(p=>
      validCorrection(p,work,data) && validAgentReview(p,work,data.agents_unavailable,validStudy)) &&
    new Set(data.plans.flatMap(p=>p.correction ? [p.correction.shot] : [])).size===data.plans.filter(p=>p.correction).length
}

function useLabels() {
  const {t} = useLanguage()
  const state:Record<State,string> = {
    planned:t('To review','İncelenecek'), feedback:t('Awaiting comparison','Karşılaştırma bekliyor'),
    improved:t('Improved','İyileşti'), regressed:t('Regressed','Geriledi'),
    inconclusive:t('Inconclusive','Belirsiz'), stale:t('Version changed','Sürüm değişti'),
  }
  const action:Record<Route,string> = {
    inspect:t('Inspect evidence','Kanıtı incele'), edit:t('Adjust the edit','Kurguyu düzelt'),
    alternate:t('Compare another take','Başka denemeyi karşılaştır'),
    regenerate:t('Plan a new take','Yeni deneme planla'),
  }
  const result:Record<Assessment['result'],string> = {
    aligned:t('Matches script','Senaryoyla uyumlu'), different:t('Differs from script','Senaryodan farklı'),
    partial:t('Partial match','Kısmi eşleşme'), decision:t('Decision needed','Karar bekliyor'),
  }
  function status(plan:Plan) {
    if (plan.state==='stale') return state.stale
    if (plan.brief?.assessment) return result[plan.brief.assessment.result]
    if (plan.review_only) return t('Brief to confirm','Çekim tarifi doğrulanacak')
    if (plan.state==='feedback' && plan.route==='inspect' && !plan.candidate_ids.length)
      return t('Observation saved','Gözlem kaydedildi')
    return state[plan.state]
  }
  return {state,action,status}
}

function CurrentBrief({brief}:{brief:Brief}) {
  const {t} = useLanguage()
  const a = brief.assessment
  return <section className="mt-4 rounded-md border border-silver bg-panel p-4 sm:p-5" data-repair-brief>
    <h3 className="row flex-wrap justify-between gap-2 text-base font-medium">
      <span>{t('Active script','Güncel senaryo')} · {brief.revision} · {t('Attempt','Başvuru')} {brief.attempt}</span>
      <span className="numbers text-sm text-ink/75">{brief.frames} {t('frames','kare')} · {brief.fps} fps</span>
    </h3>
    <p className="note mt-1 text-sm">{t('Script and guide frames use separate timelines.',
      'Senaryo ve kılavuz kareleri ayrı zaman çizelgelerine aittir.')}</p>
    <ul className="mt-3 space-y-2">
      {brief.shots.map(s=><li key={s.code} className="text-sm">
        <span className="numbers mr-2 font-medium text-accent">{s.code} · {t('Script frames','Senaryo kareleri')} {s.start}–{s.end_exclusive-1}</span>
        {s.action}
      </li>)}
    </ul>
    {a && <dl className="mt-4 grid gap-4 border-t border-silver pt-4 sm:grid-cols-2" data-assessment={a.result}>
      {([['expected',t('Expected action','Beklenen hareket')],['observed',t('Observed in the guide','Kılavuzda görülen')],
        ['next_step',t('Next step','Sonraki adım')]] as const).map(([field,name])=>
        <div key={field} className={field==='next_step' ? 'border-l-2 border-accent pl-3 sm:col-span-2' : ''}>
          <dt className={label}>{name}</dt>
          <dd className="mt-1 leading-relaxed" lang="en">{a[field]}</dd>
        </div>)}
    </dl>}
  </section>
}

function Lessons({items}:{items:Lesson[]}) {
  const {t} = useLanguage()
  return <section className="mt-7 border-t border-silver pt-5">
    <h3 className="row mb-2"><NotebookIcon size={20}/>{t('Lessons from previous cuts','Önceki kurgulardan dersler')}</h3>
    {items.map(item=><details key={item.id} className="border-b border-silver/70 py-1" data-lesson={item.id}>
      <summary className="row min-h-12 justify-between gap-4 py-2">
        <span><span className="text-sm font-medium text-accent">{item.source}</span>
          <span lang="en" className="mt-1 block">{item.title}</span></span>
        <CaretDownIcon className="caret shrink-0"/>
      </summary>
      <dl className="mt-2 grid gap-4 pb-4 text-sm sm:grid-cols-2">
        {([['feedback',t('Feedback','Geri bildirim')],['fix',t('Correction','Düzeltme')],
          ['outcome',t('Result','Sonuç')],['rule',t('Apply here','Bu plana uygula')]] as const)
          .map(([key,caption])=><div key={key}><dt className={label}>{caption}</dt>
            <dd className="mt-1.5 leading-relaxed" lang="en">{item[key]}</dd></div>)}
      </dl>
      {item.number!==null && Number.isSafeInteger(item.number) && item.number>0 &&
        <a className="row mb-2 min-h-10 text-sm font-medium text-accent hover:underline"
          href={'#collected/director/'+item.number} target="_blank" rel="noopener">
          {t('Compare original frames','Özgün kareleri karşılaştır')}<ArrowUpRightIcon/>
        </a>}
    </details>)}
  </section>
}

// The guide and the candidate can have different time bases. Each frame field
// belongs to its own clip. Scrubbing the guide outside the shot disables saving.
function Viewer({title,url,fps,frames,frame,choose,first=0,last=frames-1,points,bookmarks,contextOnly=false,disabled,ready}:{
  title:string;url:string;fps:number;frames:number;frame:number;choose:(n:number)=>void
  first?:number;last?:number;points?:number[];contextOnly?:boolean;disabled:boolean;ready:(n:number|null)=>void
  bookmarks?:[string,number][]
}) {
  const {t} = useLanguage()
  const ref = useRef<HTMLVideoElement>(null)
  const [failed,fail] = useState(false)
  const [input,setInput] = useState<string>()
  useLayoutEffect(()=>{
    const video=ref.current
    return ()=>video?.pause()
  },[])
  const seek = (target:number) => {
    const video = ref.current
    ready(null)
    if (video && video.readyState>0) {
      video.pause()
      video.currentTime=(target+.1)/fps
    }
    choose(target)
  }
  const update = () => {
    const v=ref.current
    if (!v || disabled || v.seeking) return
    const current=Math.min(frames-1,Math.floor(v.currentTime*fps))
    choose(current)
    ready(v.paused && !v.error && v.readyState>=2 ? current : null)
  }
  return <div className="min-w-0">
    <h3 className="mb-2 text-sm">{title}</h3>
    {failed ? <p className="grid aspect-video place-items-center rounded-md bg-panel px-3 text-center text-sm" role="alert">
      {t('This local video is unavailable. Check the archive before deciding.',
        'Yerel videoya ulaşılamıyor. Karar vermeden önce arşivi kontrol edin.')}</p>
      : <video controls playsInline muted disableRemotePlayback preload="metadata" aria-label={title}
        className="aspect-video w-full rounded-md bg-black object-contain" ref={ref} src={url}
        onError={()=>{fail(true);ready(null)}} onLoadedMetadata={()=>seek(frame)}
        onPlay={()=>ready(null)} onSeeking={()=>ready(null)} onLoadedData={update}
        onSeeked={update} onPause={update} onTimeUpdate={update}/>}
    <div className="numbers row mt-2 flex-wrap justify-between gap-1 text-sm">
      <div className="row gap-1.5">
        <button type="button" className="secondary w-10 px-0" disabled={disabled || frame===0}
          aria-label={title+' · '+t('Previous frame','Önceki kare')} onClick={()=>seek(frame-1)}><CaretLeftIcon/></button>
        <input type="number" className="w-24 px-1.5 text-center" min={0} max={frames-1} disabled={disabled}
          aria-label={title+' · '+t('Frame','Kare')} value={input ?? frame}
          onChange={e=>{
            setInput(e.target.value)
            const value=e.target.valueAsNumber
            if (Number.isInteger(value) && value>=0 && value<frames) seek(value)
          }}
          onKeyDown={e=>{if (e.key==='Enter') {e.preventDefault();e.currentTarget.blur()}}}
          onBlur={()=>setInput(undefined)}/>
        <button type="button" className="secondary w-10 px-0" disabled={disabled || frame===frames-1}
          aria-label={title+' · '+t('Next frame','Sonraki kare')} onClick={()=>seek(frame+1)}><CaretRightIcon/></button>
      </div>
      <span className="text-ink/75">{(frame/fps).toFixed(2)} s</span>
    </div>
    {bookmarks && <div className="numbers row mt-3 flex-wrap gap-1.5 text-sm">
      {bookmarks.map(([name,n])=><button type="button" key={name+'-'+n}
        className="secondary px-3 aria-pressed:border-accent aria-pressed:bg-accent/10"
        aria-pressed={frame===n} onClick={()=>seek(n)}>{name} · F{n}</button>)}
    </div>}
    {points && <div className="numbers row mt-3 flex-wrap gap-1.5 text-sm" data-guide-points>
      <p className="w-full text-ink/75"> {contextOnly ? t('Context only · same video','Yalnızca bağlam · aynı video') :
        t('Inspect guide frames','Kılavuz karelerini incele')}</p>
      {points.map(point=><button className="secondary px-3 aria-pressed:border-accent aria-pressed:bg-accent/10"
        key={point} type="button" aria-pressed={point===frame}
        aria-label={contextOnly ? t('Compare frame','Kareyi karşılaştır')+' '+point : undefined} disabled={disabled} onClick={()=>seek(point)}>
        F{point}{(point<first || point>last) && ' · '+t('Context','Komşu kare')}
      </button>)}
    </div>}
    {(frame<first || frame>last) && <button className="mt-1 min-h-10 text-sm text-accent underline"
      type="button" disabled={disabled} onClick={()=>seek(frame<first?first:last)}>
      {t('Return to shot','Plana dön')} · {first}–{last}</button>}
  </div>
}

const clipPath=(work:Work)=>'/api/library/'+work.project+'/'+work.work+'/clips/'
function playback(work:Work,item?:Coverage) {
  if (!item) return clipPath(work)+work.clip+'?version='+work.review_key
  if (item.source==='take') return clipPath(work)+item.id+'?take_key='+item.source_key
  if (item.source==='cut') return clipPath(work)+item.id+'?version='+item.source_key
  return '/api/collected/clips/'+item.id+'?coverage_key='+item.source_key
}

function useArchiveLabel(item?:Coverage) {
  const {t}=useLanguage()
  return item && {
    timing:t('Timing only','Yalnızca zamanlama'), partial:t('Partial action','Hareketin bir kısmı'),
    reference:t('Reference only','Yalnızca referans'), exclude:t('Exclude from edit','Kurguya alma'),
  }[item.use]
}

// These players have their own cursors. Inspecting an archive source must never
// change the guide frame, candidate or outcome in the feedback form.
function ArchiveComparison({work,plan,item}:{work:Work;plan:Plan;item:Coverage}) {
  const {t} = useLanguage()
  const [guide,seekGuide] = useState(item.guide_frame)
  const [frame,seekSource] = useState(item.cue)
  const source={
    take:t('Take','Deneme'), cut:t('Cut','Kurgu'),
    historical:t('Historical footage','Geçmiş çekim'), rehearsal:t('Rehearsal','Prova'),
  }[item.source]
  const use=useArchiveLabel(item)
  const shot=plan.brief!.shots.find(s=>s.code===item.shot)!
  const fit={
    short:t('Shorter than scripted','Senaryodan kısa'), exact:t('Matches script duration','Süre senaryoyla eşleşiyor'),
    long:t('Longer than scripted','Senaryodan uzun'),
  }[item.fit]
  return <div data-coverage-use={item.use}>
    <div className="row mt-4 flex-wrap justify-between gap-2 text-sm">
      <h4 className="font-medium text-accent">{item.shot} · {use}</h4>
      <span className="text-ink/75">{fit}</span>
    </div>
    <p className="numbers mt-1 text-sm text-ink/75">
      {t('Source','Kaynak')} · {item.end_exclusive-item.start} {t('frames','kare')} / {item.fps} fps
      <span className="mx-2">·</span>
      {t('Script','Senaryo')} · {shot.end_exclusive-shot.start} {t('frames','kare')} / {plan.brief!.fps} fps
    </p>
    <dl className="my-4 grid gap-4 text-sm sm:grid-cols-2" aria-live="polite">
      <div><dt className={label}>{t('Finding','Bulgu')}</dt>
        <dd className="mt-1 leading-relaxed" lang="en">{item.finding}</dd></div>
      <div className="border-l-2 border-accent pl-3"><dt className={label}>{t('Next step','Sonraki adım')}</dt>
        <dd className="mt-1 leading-relaxed" lang="en">{item.next_step}</dd></div>
    </dl>
    <div className="grid items-start gap-5 sm:grid-cols-2">
      <Viewer title={t('Guide evidence','Kılavuz kanıtı')+' · '+work.clip}
        url={playback(work)} frames={work.frames} fps={work.fps}
        frame={guide} choose={seekGuide} first={plan.start} last={plan.end_exclusive-1}
        bookmarks={[[t('Guide frame','Kılavuz kare'),item.guide_frame]]} disabled={false} ready={()=>{}}/>
      <Viewer title={source+' · '+item.title} url={playback(work,item)} frames={item.frames} fps={item.fps}
        frame={frame} choose={seekSource} first={item.start} last={item.end_exclusive-1} disabled={false} ready={()=>{}}
        bookmarks={[[t('Start','Başlangıç'),item.start],[t('Cue','İşaret'),item.cue],[t('End','Son'),item.end_exclusive-1]]}/>
    </div>
    <p className="note mt-3 text-sm">{t('Read-only comparison. Each video has its own frame numbers. Feedback and shot assignments stay unchanged.',
      'Salt okunur karşılaştırma. Her videonun kareleri ayrı sayılır. Geri bildirim ve plan eşleşmeleri değişmez.')}</p>
  </div>
}

function ArchiveCoverage({work,plan,items}:{work:Work;plan:Plan;items:Coverage[]}) {
  const {t} = useLanguage()
  const [open,toggle] = useState(false)
  const [selected,select] = useState(items[0].id)
  const item=items.find(v=>v.id===selected) ?? items[0]
  return <section className="mt-3 rounded-md border border-silver px-4 sm:px-5" data-repair-coverage>
    <h3><button type="button" data-coverage-toggle aria-expanded={open} onClick={()=>toggle(!open)}
      className="row min-h-12 w-full justify-between gap-3 py-3 text-left text-base font-medium">
      <span>{t('Archive coverage','Arşiv kapsamı')} · {items.length}</span>
      <CaretDownIcon className={open ? 'shrink-0 rotate-180' : 'shrink-0'}/>
    </button></h3>
    {open && <div className="border-t border-silver pb-4">
      {items.length>1 && <label className="mt-4 block text-sm">{t('Archived source','Arşiv kaynağı')}
        <select className="mt-1.5 w-full min-w-0" data-coverage-select value={item.id} onChange={e=>select(e.target.value)}>
          {items.map(v=><option key={v.id} value={v.id}>{v.shot} · {v.title} · F{v.start}–{v.end_exclusive-1}</option>)}
        </select>
      </label>}
      <ArchiveComparison key={item.id+'/'+item.source_key} work={work} plan={plan} item={item}/>
    </div>}
  </section>
}

function ReferencePicker({work,data,items,side}:{work:Work;data:Board;items:Reference[];side:0|1}) {
  const {t} = useLanguage()
  const [index,select]=useState<number>(side)
  const [frame,seek]=useState(items[side].frame)
  const selected=items[index]
  const card=data.plans.find(p=>p.id===selected.card)!
  const excerpt=card.coverage?.find(item=>item.id===selected.clip)
  const source=excerpt?.title ?? work.clip
  const role={keep:t('Keep','Koru'),avoid:t('Avoid','Kaçın'),context:t('Context','Bağlam')}
  const name=side===0 ? t('Reference A','Referans A') : t('Reference B','Referans B')
  return <div className="min-w-0">
    <label className="block text-sm">{name}
      <select value={index} className="mt-1.5 w-full min-w-0" onChange={e=>{
        const next=Number(e.target.value)
        select(next)
        seek(items[next].frame)
      }} data-correction-anchor={side===0 ? '' : undefined} data-correction-ref={side===1 ? '' : undefined}>
        {items.map((r,i)=><option key={i} value={i}>{i+1} · {role[r.purpose]} · F{r.frame} · {
          r.clip===work.clip ? t('Guide','Kılavuz') : t('Archive','Arşiv')}</option>)}
      </select>
    </label>
    <div className="mt-3" data-reference-purpose={selected.purpose}>
      <Viewer key={index} title={name+' · '+source} frame={frame} choose={seek} ready={()=>{}} disabled={false}
        frames={(excerpt ?? work).frames} fps={(excerpt ?? work).fps} url={playback(work,excerpt)}
        first={excerpt?.start} last={excerpt ? excerpt.end_exclusive-1 : undefined}
        bookmarks={[[t('Reference','Referans'),selected.frame]]}/>
      <p aria-live="polite" className="mt-2 text-sm leading-relaxed">
        <span className="font-medium text-accent">{role[selected.purpose]} · F{selected.frame}</span>{' '}
        <span lang="en">{selected.note}</span>
      </p>
    </div>
  </div>
}

function AgentEvidence({work,plan,round}:{work:Work;plan:Plan;round:Round}) {
  const {t}=useLanguage()
  const [frame,seek]=useState(round.critics[0].frame)
  const source=plan.coverage?.find(c=>c.id===round.clip)
  const use=useArchiveLabel(source)
  const bookmarks:[string,number][]=round.samples.map((n,i)=>[t('Sample','Örnek')+' '+(i+1),n])
  if (round.red_cue!==null) bookmarks.push([t('Red cue','Kırmızı işareti'),round.red_cue])
  const cues=new Set(round.signals?.flatMap(s=>s.frames))
  for (const [,n] of bookmarks) cues.delete(n)
  for (const n of [...cues].sort((a,b)=>a-b)) bookmarks.push([t('Measurement','Ölçüm'),n])
  return <div className="min-w-0" data-agent-evidence>
    <Viewer title={source ? use+' · '+source.title : t('Guide','Kılavuz')+' · '+work.clip}
      url={playback(work,source)} frames={(source ?? work).frames} fps={(source ?? work).fps}
      frame={frame} choose={seek} first={round.start} last={round.end_exclusive-1}
      disabled={false} ready={()=>{}} bookmarks={bookmarks}/>
  </div>
}

function CorrectionRehearsal({item}:{item:CorrectionPlan|AgentReview}) {
  const {t} = useLanguage()
  const revision='revision' in item
  const probe=revision ? item.revision : item.probe
  const [verified,verify]=useState<CorrectionPlan|AgentReview|false>()
  useEffect(()=>{
    let active=true
    Promise.all(providers.map(provider=>expectedTextVariant(provider,probe!))).then(expected=>{
      const matches=expected.every((v,i)=>v.provider===item.variants[i].provider &&
        v.model===item.variants[i].model && v.request_sha256===item.variants[i].request_sha256)
      if (active) verify(matches ? item : false)
    }).catch(()=>{if (active) verify(false)})
    return ()=>{active=false}
  },[item,probe])
  if (verified===false) return <p className="note text-sm" role="alert">
    {t('The three text requests could not be verified. Refresh the local plan.',
      'Üç metin isteği doğrulanamadı. Yerel planı yenileyin.')}</p>
  if (verified!==item) return <p className="note text-sm" role="status">
    {t('Checking the three text requests locally…','Üç metin isteği yerelde denetleniyor…')}</p>
  return <div className="rounded-md bg-panel p-4 text-sm" data-correction-rehearsal={revision ? undefined : ''}>
    <p className={label}>{revision ? t('Proposed revision','Önerilen düzeltme') : t('Technical test only','Yalnızca teknik test')}</p>
    <h4 className="font-medium">{t('Three-provider rehearsal','Üç sağlayıcılı prova')} · 5 {t('s','sn')} · 480p · 16:9</h4>
    <p className="note mt-1">{t('All three use the same five-second text exercise. The full shot keeps its scripted duration. No frames are attached and nothing is sent.',
      'Üçü de aynı beş saniyelik metin provasını kullanır. Asıl planın senaryo süresi korunur. Kare eklenmez ve gönderim yapılmaz.')}</p>
    <p className="my-3 whitespace-pre-wrap leading-relaxed" data-correction-probe={revision ? undefined : ''}
      data-agent-revision={revision ? '' : undefined} lang="en">{probe}</p>
    {item.variants.map(v=><details key={v.provider} className="border-t border-silver"
      data-correction-variant={revision ? undefined : v.provider} data-agent-variant={revision ? v.provider : undefined}>
      <summary className="row min-h-11 justify-between gap-2 py-2">
        <span>{names[v.provider]} · {v.model}</span><CaretDownIcon className="caret shrink-0"/>
      </summary>
      <p className="note mb-3">SHA-256 · <code className="select-all text-xs">{v.request_sha256}</code></p>
    </details>)}
  </div>
}

function CorrectionPanel({work,data,brief,item}:{work:Work;data:Board;brief:Brief;item:CorrectionPlan}) {
  const {t} = useLanguage()
  const [open,toggle]=useState(false)
  const shot=brief.shots.find(s=>s.code===item.shot)!
  const kinds={
    action:t('Action','Hareket'), continuity:t('Continuity','Devamlılık'),
    timing:t('Timing','Zamanlama'), joins:t('Adjacent cuts','Komşu kesmeler'),
  }
  const roles={
    direction:t('Director','Yönetmen'), continuity:t('Continuity supervisor','Devamlılık sorumlusu'),
    editing:t('Editor','Kurgucu'), qc:t('Quality control','Kalite kontrol'),
  }
  const mode={
    study:t('Offline study','Çevrimdışı prova'), decision:t('Director decision needed','Yönetmen kararı gerekiyor'),
    preserve:t('Preserve existing action','Mevcut hareketi koru'),
  }[item.mode]
  return <section className="mt-3 rounded-md border border-accent/50 px-4 sm:px-5" data-correction data-correction-mode={item.mode}>
    <h3><button type="button" data-correction-toggle aria-expanded={open} onClick={()=>toggle(!open)}
      className="row min-h-12 w-full justify-between gap-3 py-3 text-left text-base font-medium">
      <span className="row flex-wrap gap-x-2 gap-y-1">
        <span className="text-accent">{item.shot}</span>
        {t('Correction plan','Düzeltme planı')}
        <span className="text-sm font-normal text-ink/75">{mode}</span>
      </span>
      <CaretDownIcon className={open ? 'shrink-0 rotate-180' : 'shrink-0'}/>
    </button></h3>
    {open && <div className="space-y-5 border-t border-silver py-4">
      <div>
        <p className="numbers text-sm text-ink/75">
          {t('Script frames','Senaryo kareleri')} {shot.start}–{shot.end_exclusive-1} · {shot.end_exclusive-shot.start} {
            t('frames','kare')} · {brief.fps} fps
        </p>
        <h4 className={label+' mt-4'}>{t('Lead producer handoff','Yapım sorumlusundan devir notu')}</h4>
        <p className="mt-1 text-sm leading-relaxed" data-producer-handoff lang="en">{item.rationale}</p>
      </div>
      <div className="border-l-2 border-accent pl-3">
        <h4 className={label}>{t('Conditional prompt','Koşullu istem')}</h4>
        <p className="mt-2 whitespace-pre-wrap leading-relaxed" data-correction-prompt lang="en">{item.prompt}</p>
        <p className="note mt-2 text-sm">{item.mode==='study'
          ? t('Local planning only. No shot has been queued.','Yalnızca yerel planlama. Kuyruğa çekim eklenmedi.')
          : t('On hold. No provider requests prepared.','Beklemede. Sağlayıcı isteği hazırlanmadı.')}</p>
      </div>
      <div>
        <h4 className="font-medium">{t('Reference frames','Referans kareleri')} · {item.references.length}</h4>
        <p className="note mt-1 text-sm">{t('Use each clip’s own frame numbers. Only the marked detail is a reference.',
          'Her videonun kare numaraları ayrıdır. Yalnızca işaretlenen ayrıntıyı referans alın.')}</p>
        <div className="mt-3 grid items-start gap-5 sm:grid-cols-2">
          {([0,1] as const).map(side=><ReferencePicker key={side} work={work} data={data} items={item.references} side={side}/>)}
        </div>
      </div>
      <div className="border-t border-silver pt-4">
        <h4 className="font-medium">{t('Acceptance checks','Kabul kontrolleri')} · {item.checks.length}</h4>
        <ol className="mt-2 divide-y divide-silver/70 text-sm">
          {item.checks.map((row,index)=><li key={index} className="py-4" data-correction-check={row.kind} data-check-owner={row.owner}>
            <div className="row flex-wrap justify-between gap-2">
              <span className="font-medium">{index+1}. {kinds[row.kind]}</span>
              <span className="text-ink/75">{t('Reviewer','İnceleyen')} · {roles[row.owner]}</span>
            </div>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2 sm:gap-5">
              <div>
                <dt className={label}>{t('Observed in the guide','Kılavuzda görülen')}</dt>
                <dd className="mt-1 leading-relaxed" data-check-observation lang="en">{row.observation}</dd>
              </div>
              <div className="border-l-2 border-accent pl-3">
                <dt className="row flex-wrap gap-x-2 gap-y-1">
                  <span className={label}>{t('Acceptance test','Kabul testi')}</span>
                  <span className="text-xs text-accent">{t('Unchecked','Kontrol edilmedi')}</span>
                </dt>
                <dd className="mt-1 leading-relaxed" data-check-test lang="en">{row.test}</dd>
              </div>
            </dl>
          </li>)}
        </ol>
      </div>
      {item.mode==='study' && <CorrectionRehearsal item={item}/>}
    </div>}
  </section>
}

function History({plan,takes}:{plan:Plan;takes:Take[]}) {
  const {t} = useLanguage()
  const {action,state} = useLabels()
  return <ol className="divide-y divide-silver/70 text-sm" data-repair-history>
    {[...plan.events].reverse().map(event=><li key={event.version} className="py-3">
      {event.earlier && <p className="mb-1 text-xs text-accent">{t('Before the current brief','Güncel çekim tarifinden önce')}</p>}
      <div className="row flex-wrap justify-between gap-2">
        <span className="font-medium">{event.kind==='feedback' ? action[event.route!] : state[event.outcome!]}</span>
        <span className="numbers text-xs text-ink/70">v{event.version} · {t('Guide frame','Kılavuz kare')} {event.frame}</span>
      </div>
      <p className="mt-1 whitespace-pre-wrap">{event.note}</p>
      {event.kind==='recheck' && <p className="note mt-1">
        {takes.find(v=>v.id===event.take_id)?.title ?? event.take_id} · {t('Frame','Kare')} {event.take_frame}
        {' · '}{event.adjacent ? t('Adjacent cuts checked','Komşu kesmeler kontrol edildi') : t('Adjacent cuts open','Komşu kesmeler bekliyor')}
        {' · '}{event.preserved ? t('Continuity preserved','Devamlılık korundu') : t('Continuity unverified','Devamlılık doğrulanmadı')}
      </p>}
    </li>)}
  </ol>
}

function Correction({plan,work,takes,saved,reload,disabled,pending}:{
  plan:Plan; work:Work; takes:Take[]; saved:(v:number)=>void; reload:()=>void
  disabled:boolean; pending:(v:boolean)=>void
}) {
  const {t} = useLanguage()
  const {action,state} = useLabels()
  const latest = plan.events.at(-1)
  const feedback = plan.state==='feedback' && latest?.kind==='feedback' && !latest.earlier
  const assessment = plan.brief?.assessment
  const options=plan.candidate_ids.map(id=>takes.find(v=>v.id===id)!)
  const eligible=feedback && !!options.length
  const [recheck,review] = useState(eligible)
  const [route,setRoute] = useState<Route>(plan.review_only && plan.route==='regenerate' ? 'inspect' : plan.route)
  const compared = latest?.kind==='recheck' ? takes.find(v=>v.id===latest.take_id) : undefined
  const [frame,seek] = useState(latest?.frame ?? assessment?.points.find(f=>inPlan(plan,f)) ?? plan.start)
  // Guide context is never a take and never contributes to a saved comparison.
  const [context,setContext] = useState(()=>assessment?.points.find(f=>!inPlan(plan,f)) ??
    assessment?.points.slice().reverse().find(f=>f!==frame) ?? 0)
  const [guideReady,showGuideFrame] = useState<number|null>(null)
  const [takeReady,showTakeFrame] = useState<number|null>(null)
  const [takeId,setTake] = useState('')
  const [takeFrame,setTakeFrame] = useState(compared ? latest!.take_frame! : 0)
  const [outcome,result] = useState<Outcome>('inconclusive')
  const [adjacent,checkAdjacent] = useState(false)
  const [preserved,checkPreserved] = useState(false)
  const [note,edit] = useState('')
  const [failure,fail] = useState<'changed'|'unconfirmed'>()
  const previous = useRef<{id:string;payload:string}|undefined>(undefined)
  const reference = takes.find(v=>v.id===plan.reference)
  const candidate = options.find(v=>v.id===takeId)
  const second = recheck ? candidate : compared ?? reference
  const path = clipPath(work)
  const paused = guideReady===frame && takeReady===takeFrame
  const complete = !!note.trim() && inPlan(plan,frame) && plan.version<100 &&
    (recheck || !plan.review_only || route!=='regenerate') &&
    (!recheck || (eligible && candidate && takeFrame>=0 && takeFrame<candidate.frames &&
      (outcome!=='improved' || (paused && preserved && adjacent))))
  function reset() {
    edit('')
    result('inconclusive')
    checkPreserved(false)
    checkAdjacent(false)
    showTakeFrame(null)
    setTakeFrame(0)
  }
  async function save(event:FormEvent) {
    event.preventDefault()
    if (!complete || disabled || failure==='changed' || plan.state==='stale') return
    const data = {project:work.project,work:work.work,plan:plan.id,key:plan.key,
      ...(plan.brief ? {brief_key:plan.brief.key} : {}),
      base_version:plan.version,frame,note:note.trim(),...(recheck
        ? {kind:'recheck',outcome,take_id:candidate!.id,take_key:candidate!.take_key,take_frame:takeFrame,adjacent,preserved}
        : {kind:'feedback',route})}
    const payload = JSON.stringify(data)
    const request_id = previous.current?.payload===payload ? previous.current.id : crypto.randomUUID()
    previous.current={id:request_id,payload}
    fail(undefined)
    pending(true)
    try {
      const receipt=await api<Receipt>(endpoint,{method:'POST',body:JSON.stringify({...data,request_id})})
      if (receipt.allowed!==false || receipt.version!==plan.version+1 || receipt.request_id!==request_id) {
        fail('unconfirmed')
      } else saved(receipt.version)
    } catch (error) {
      fail(error instanceof RequestError && error.status===409 ? 'changed' : 'unconfirmed')
    } finally {
      pending(false)
    }
  }
  return <>
    {compared && <p className="mt-4 rounded-md bg-panel px-4 py-3 text-sm leading-relaxed">
      <span className="mb-1 block font-medium text-accent">
        {latest!.earlier ? t('Earlier comparison','Önceki karşılaştırma') : state[latest!.outcome!]} · {t('Guide frame','Kılavuz kare')} {latest!.frame}
        {' · '}{t('Compared frame','Karşılaştırılan kare')} {latest!.take_frame}</span>
      {latest!.earlier ? t('Review these frames against the current brief. The earlier result is in the history.',
        'Bu kareleri güncel çekim tarifine göre inceleyin. Önceki sonuç inceleme geçmişindedir.') : latest!.note}
    </p>}
    {feedback && <p className="mt-4 rounded-md bg-panel px-4 py-3 text-sm leading-relaxed">
      <span className="mb-1 block font-medium text-accent">{t('Last feedback','Son geri bildirim')} · {action[latest.route!]} · {t('Frame','Kare')} {latest.frame}</span>
      {latest.note}
    </p>}
    {plan.review_only && <p className="row mt-4 text-sm text-accent">
      <LockKeyIcon size={18} className="shrink-0"/>
      {assessment ? t('Script comparison only. Planning a new take is locked.',
        'Yalnız senaryo karşılaştırması. Yeni deneme planlama kilitli.')
        : t('Confirm the active brief before planning a new take.',
          'Yeni deneme planlamadan önce güncel çekim tarifini doğrulayın.')}</p>}
    {!plan.review_only && plan.prompt_delta && feedback && latest.route==='regenerate' && <section data-repair-proposal className="mt-5 border-l-2 border-accent pl-4">
      <h3>{t('Correction proposal','Düzeltme önerisi')}</h3>
      <p className="my-1.5 whitespace-pre-wrap text-sm leading-relaxed">{plan.prompt_delta}</p>
      <p className="note text-sm">{t('Review this change alongside the original prompt. Nothing has been sent.',
        'Değişikliği özgün istemle birlikte inceleyin. Herhangi bir gönderim yapılmadı.')}</p>
    </section>}
    {eligible && <div className="row mt-4 flex-wrap gap-x-5 border-b border-silver text-sm font-medium">
      {([true,false]).map(compare=><button key={String(compare)} type="button" aria-pressed={compare===recheck}
        className="-mb-px min-h-11 border-b-2 border-transparent aria-pressed:border-accent aria-pressed:text-accent"
        disabled={disabled} onClick={()=>{if (recheck!==compare) {review(compare); reset(); setTake('')}}}>
        {compare ? t('Compare a candidate','Aday karşılaştır') : t('Add feedback','Geri bildirim ekle')}
      </button>)}
    </div>}
    {feedback && latest.route!=='inspect' && !eligible && <p className="note mt-4 text-sm">{t(
      'No compatible candidate is available. Keep this shot open until a matching take is archived.',
      'Uygun bir aday yok. Eşleşen bir deneme arşivlenene kadar planı açık tutun.')}</p>}
    <div className="mt-5 grid items-start gap-5 sm:grid-cols-2">
      <Viewer title={t('Guide','Kılavuz')+' · '+work.clip} frame={frame} choose={seek} first={plan.start}
        last={plan.end_exclusive-1} frames={work.frames} fps={work.fps} points={assessment?.points} disabled={disabled} ready={showGuideFrame}
        url={path+work.clip+'?version='+work.review_key}/>
      <div className="min-w-0">
        {recheck && <label className="mb-3 text-sm">{t('Candidate take','Aday deneme')}
          <select className="mt-1.5" disabled={disabled} value={takeId} data-repair-candidate
            onChange={e=>{setTake(e.target.value);reset()}}>
            <option value="">{t('Choose a matching take','Eşleşen bir deneme seçin')}</option>
            {options.map(v=><option key={v.id} value={v.id}>{v.title}</option>)}
          </select>
        </label>}
        {second ? <Viewer key={second.take_key} frame={takeFrame} choose={setTakeFrame} disabled={disabled} fps={second.fps} ready={showTakeFrame}
          title={(recheck ? t('Candidate','Aday') : compared ? t('Compared take','Karşılaştırılan deneme') : t('Reference','Referans'))+' · '+second.title}
          frames={second.frames} url={path+second.id+'?take_key='+second.take_key}/>
          : !recheck && assessment && assessment.points.length>1 ? <div data-guide-context>
            <Viewer frame={context} choose={setContext} disabled={disabled} fps={work.fps} ready={()=>{}}
              title={t('Compare within guide','Kılavuz içinde karşılaştır')+' · '+work.clip}
              contextOnly points={assessment.points} frames={work.frames} url={path+work.clip+'?version='+work.review_key}/>
          </div> : <div className="rounded-md bg-panel px-4 py-5 text-sm">
            <p className="font-medium">{recheck ? t('Compare the same action','Aynı hareketi karşılaştırın') :
              t('Guide only','Yalnız kılavuz')}</p>
            <p className="note mt-2">{recheck
              ? t('Find the matching moment in the candidate. Each clip uses its own frame numbers. Comparing a take does not assign it to this shot.',
                'Adaydaki aynı anı bulun. Her videonun kareleri ayrı sayılır. Karşılaştırma denemeyi plana bağlamaz.')
              : t('No single reference is assigned to this range. Check the neighboring cuts before proposing a fix.',
                'Bu aralığa tek bir referans bağlanmadı. Düzeltme öncesi komşu kesmeleri inceleyin.')}</p>
          </div>}
      </div>
    </div>
    <form className="mt-6 border-t border-silver pt-5" onSubmit={save} data-repair-form>
      <fieldset className="min-w-0 space-y-4" disabled={disabled || failure==='changed'}>
        <legend className="text-lg font-medium tracking-tight">
          {recheck ? t('Comparison result','Karşılaştırma sonucu') : t('Frame feedback','Kareye ilişkin geri bildirim')}
        </legend>
        {recheck ? <>
          <label className="text-sm">{t('Outcome','Sonuç')}
            <select value={outcome} data-repair-outcome className="mt-1.5" onChange={e=>result(e.target.value as Outcome)}>
              {outcomes.map(o=><option key={o} value={o}>{state[o]}</option>)}
            </select>
          </label>
          <div className="space-y-2">
            <label className="row min-h-9 cursor-pointer text-sm font-normal">
              <input type="checkbox" className="size-5 shrink-0" checked={adjacent} onChange={e=>checkAdjacent(e.target.checked)}/>
              {t('I checked the adjacent cuts.','Komşu kesmeleri kontrol ettim.')}</label>
            <label className="row min-h-9 cursor-pointer text-sm font-normal">
              <input type="checkbox" className="size-5 shrink-0" checked={preserved} onChange={e=>checkPreserved(e.target.checked)}/>
              {t('The details to preserve are intact.','Korunması gereken ayrıntılar değişmedi.')}</label>
            {outcome==='improved' && (!adjacent || !preserved) &&
              <p className="text-sm text-accent">{t('Verify both checks before recording an improvement.',
                'İyileşme kaydından önce iki kontrolü de doğrulayın.')}</p>}
            {outcome==='improved' && !paused && <p className="text-sm text-accent">
              {t('Pause both videos on the frames you compared.', 'İki videoyu da karşılaştırdığınız karelerde durdurun.')}</p>}
          </div>
        </> : <label className="text-sm">{t('Next step','Sonraki adım')}
          <select value={route} className="mt-1.5" data-repair-action onChange={e=>setRoute(e.target.value as Route)}>
            {routes.filter(r=>!plan.review_only || r!=='regenerate').map(r=><option key={r} value={r}>{action[r]}</option>)}
          </select>
        </label>}
        <label className="text-sm">{recheck ? t('What changed?','Ne değişti?') : t('What needs attention?','Neye dikkat edilmeli?')}
          <textarea value={note} data-repair-note onChange={e=>edit(e.target.value)} rows={3} maxLength={600} required
            className="mt-1.5" spellCheck={false} autoComplete="off"
            placeholder={recheck ? t('Describe the result and any remaining issues.','Sonucu ve varsa kalan sorunları yazın.') :
              t('Describe the visible issue and the smallest correction.','Görünen sorunu ve gereken en küçük düzeltmeyi yazın.')}/>
        </label>
        <div className="row flex-wrap justify-between gap-y-3 text-sm">
          <span className="numbers text-ink/75">{t('Guide frame','Kılavuz kare')} {frame}
            {recheck && candidate && ' · '+t('Candidate frame','Aday kare')+' '+takeFrame}</span>
          <button type="submit" disabled={!complete} className="primary">{disabled ? t('Saving…','Kaydediliyor…') :
            recheck ? t('Save comparison','Karşılaştırmayı kaydet') : t('Save feedback','Geri bildirimi kaydet')}</button>
        </div>
      </fieldset>
      {failure && <div role="alert" className="mt-3 text-sm">
        {failure==='changed' ? t('This plan changed. Reload before reviewing the current version.',
          'Bu plan değişti. Güncel sürümü incelemeden önce yenileyin.') :
          t('Save unconfirmed. Check the local history before trying again.',
            'Kayıt doğrulanamadı. Tekrar denemeden önce yerel geçmişi kontrol edin.')}
        <button type="button" onClick={reload} className="ml-3 min-h-10 font-medium text-accent underline">
          {t('Reload plan','Planı yenile')}</button>
      </div>}
      <p className="note mt-3 text-sm">{t('Saved on this Mac. This review cannot generate, spend or approve a take.',
        'Bu Mac’te saklanır. İncelemeden üretim, harcama veya çekim onayı yapılamaz.')}</p>
    </form>
  </>
}

function GuideNotes({plan}:{plan:Plan}) {
  const {t} = useLanguage()
  const {action} = useLabels()
  const notes = <>
    <p className="note mt-2" lang="en">{plan.reason}</p>
    <div className="mt-5 rounded-md border border-silver bg-panel p-4 sm:p-5">
      <p className="numbers mb-4 text-sm font-medium text-accent">
        <span lang="en">{plan.focus}</span> · {action[plan.route]}
      </p>
      <dl className="grid gap-x-5 gap-y-3 text-sm md:grid-cols-3">
        {([['preserve',t('Preserve','Koru')],['change',t('Change','Değiştir')],['check',t('Verify','Doğrula')]] as const)
          .map(([field,name])=><div key={field}><dt className={label}>{name}</dt>
            <dd lang="en" className="mt-1.5 leading-relaxed">{plan[field]}</dd></div>)}
      </dl>
    </div>
  </>
  if (!plan.brief?.assessment) return notes
  return <details className="mt-2 text-sm" data-prior-guide>
    <summary className="row min-h-11 text-ink/75">
      <CaretDownIcon className="caret shrink-0"/>
      {t('Previous guide notes and instructions','Önceki kılavuzun notları ve talimatları')}
    </summary>
    {notes}
  </details>
}

const range = (p:Plan) => p.start+'–'+(p.end_exclusive-1)
function Scene({work,selected,refresh}:{work:Work;selected?:string;refresh:()=>void}) {
  const {t} = useLanguage()
  const {status} = useLabels()
  const resource = useResource<Board>(endpoint+'?'+new URLSearchParams({project:work.project,work:work.work}))
  const [receipt,setReceipt] = useState<{id:string;version:number}>()
  const [saving,pending] = useState(false)
  const {data} = resource
  if (!data) return <Loading {...resource}/>
  if (!validBoard(data,work)) return <Unavailable refresh={refresh}/>
  const current = selected ? data.plans.find(p=>p.id===selected) : data.plans[0]
  if (selected && !current) return <Unavailable refresh={refresh}/>
  if (!current) return <p className="note mt-6">{t('No plans for this scene yet.','Bu sahne için henüz plan yok.')}</p>
  const lessons = data.lessons.filter(item=>current.lesson_ids.includes(item.id))
  const related = data.plans.filter(p=>p!==current && p.correction && current.brief?.shots.some(s=>s.code===p.correction!.shot))
  const pick = (id:string) => {window.location.hash=link(work)+'/'+id;setReceipt(undefined)}
  const saved = (version:number) => {
    setReceipt({id:current.id,version})
    resource.reload()
  }
  return <div className="mt-6 grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(235px,25%)_minmax(0,1fr)] lg:gap-9">
    <aside className="hidden lg:block">
      <h2 className="row justify-between border-b border-silver pb-3">{t('Review queue','İnceleme sırası')}
        <span className="numbers text-sm text-ink/70">{data.plans.length}</span></h2>
      <div className="max-h-[74vh] divide-y divide-silver/70 overflow-y-auto">
        {data.plans.map(plan=><button type="button" className="w-full border-l-2 border-transparent px-3 py-4 text-left
            hover:bg-panel focus-visible:-outline-offset-2 aria-pressed:border-l-accent aria-pressed:bg-accent/10"
            key={plan.id} aria-pressed={current===plan} data-repair-select={plan.id} disabled={saving} onClick={()=>pick(plan.id)}>
          <span className="numbers row flex-wrap justify-between gap-1 text-xs text-ink/75">
            <span>{range(plan)}</span>
            <span className={plan.brief?.assessment ? 'row gap-1 font-medium text-accent' : ''}>
              {plan.brief?.assessment && <NotebookIcon size={16}/>}{status(plan)}
            </span>
          </span>
          <span className="mt-1.5 block font-medium tracking-tight" lang="en">{plan.title}</span>
          {plan.correction && <span className="mt-1 block text-sm text-accent">
            {t('Correction plan','Düzeltme planı')} · {plan.correction.shot}</span>}
          {plan.coverage && <span className="mt-1 block text-sm text-ink/75">
            {t('Archive coverage','Arşiv kapsamı')} · {plan.coverage.length}</span>}
        </button>)}
      </div>
    </aside>
    <label className="text-sm lg:hidden">{t('Review queue','İnceleme sırası')} · {data.plans.length}
      <select value={current.id} className="mt-1" onChange={e=>pick(e.target.value)} disabled={saving} data-repair-mobile>
        {data.plans.map(p=><option key={p.id} value={p.id}>{range(p)} · {status(p)}
          {p.correction && ' · '+t('Correction','Düzeltme')+' '+p.correction.shot} · {p.title}
          {p.coverage && ' · '+t('Archive','Arşiv')+' × '+p.coverage.length}</option>)}
      </select>
    </label>
    <article key={current.key+'/'+(current.brief?.key ?? '')} data-repair-plan={current.id} className="min-w-0">
      <div className="numbers row flex-wrap justify-between gap-x-5 text-sm">
        <p className="font-medium text-accent">{work.clip} · {t('Guide frames','Kılavuz kareleri')} {range(current)} · {work.fps} fps</p>
        <p className="row gap-1.5" data-repair-status>{receipt?.id===current.id && receipt.version===current.version &&
          <span className="row text-accent" role="status"><CheckCircleIcon/>{t('Saved','Kaydedildi')} · </span>}{status(current)}</p>
      </div>
      <h2 lang="en" className="mt-2 text-2xl leading-tight sm:text-3xl">{current.title}</h2>
      {current.state==='stale' ? <Unavailable refresh={refresh}/> : <>
        {current.brief && <CurrentBrief brief={current.brief}/>}
        {data.agents_unavailable && <p className="note mt-3 text-sm" data-agents-unavailable>
          {t('Agent findings are unavailable. Recheck the local evidence before using a recommendation.',
            'Ajan bulgularına erişilemiyor. Bir öneriyi kullanmadan önce yerel kanıtları tekrar kontrol edin.')}</p>}
        {current.agent_review && <AgentReviewPanel key={current.agent_review.key} item={current.agent_review}
          evidence={round=><AgentEvidence key={round.kind} work={work} plan={current} round={round}/>}>
          {current.agent_review.revision && <CorrectionRehearsal item={current.agent_review}/>}
        </AgentReviewPanel>}
        {data.corrections_unavailable && <p className="note mt-3 text-sm" data-corrections-unavailable>
          {t('Correction plans are unavailable. Check the current brief, feedback and local references.',
            'Düzeltme planlarına erişilemiyor. Güncel çekim tarifini, geri bildirimleri ve yerel referansları kontrol edin.')}</p>}
        {related.length>0 && <div className="row mt-2 flex-wrap gap-x-4 gap-y-1 text-sm" data-related-corrections>
          <span className="text-ink/75">{t('Related correction plans','İlgili düzeltme planları')}</span>
          {related.map(p=><a className="row min-h-10 gap-1 font-medium text-accent hover:underline" key={p.id}
            href={link(work)+'/'+p.id} title={p.title} onClick={e=>{if (saving) e.preventDefault()}}>
            {p.correction!.shot}<ArrowUpRightIcon/>
          </a>)}
        </div>}
        {current.correction && <CorrectionPanel key={current.correction.key} item={current.correction}
          brief={current.brief!} work={work} data={data}/>}
        {data.coverage_unavailable && <p className="note mt-3 text-sm" data-coverage-unavailable>
          {t('Archive coverage is unavailable. Check the local sources before comparing.',
            'Arşiv kapsamına erişilemiyor. Karşılaştırmadan önce yerel kaynakları kontrol edin.')}</p>}
        {current.coverage && <ArchiveCoverage work={work} plan={current} items={current.coverage}/>}
        <GuideNotes plan={current}/>
        <Correction plan={current} work={work} takes={data.takes} saved={saved}
          reload={refresh} disabled={saving} pending={pending}/>
      </>}
      {current.events.length>0 && <section className="mt-6 border-t border-silver pt-5">
        <h3>{t('Review history','İnceleme geçmişi')} · {current.events.length}</h3>
        <History plan={current} takes={data.takes}/>
      </section>}
      {lessons.length>0 && <Lessons items={lessons}/>}
    </article>
  </div>
}

function Unavailable({refresh}:{refresh:()=>void}) {
  const {t} = useLanguage()
  return <div className="my-6" role="alert">
    <p>{t('The scene or its evidence could not be verified. Local changes are locked.',
      'Sahne veya kanıtları doğrulanamadı. Yerel değişiklikler kilitli.')}</p>
    <button className="secondary mt-3" onClick={refresh}>{t('Refresh evidence','Kanıtları yenile')}</button>
  </div>
}

export default function Repairs({route}:{route:string}) {
  const {t} = useLanguage()
  const index = useResource<Index>(endpoint)
  const valid = index.data && safeIndex(index.data)
  const works = valid ? index.data!.works : []
  const parts = route.split('/')
  const selected = parts[3]
  const work = route==='#repairs' ? works[0] : works.find(w=>link(w)===route ||
    (parts.length===4 && slug.test(selected) && link(w)+'/'+selected===route))
  return <div className="min-w-0 [overflow-wrap:anywhere]" data-repairs>
    <div className="row mb-2 mt-6 flex-wrap justify-between gap-3">
      <h1 className="font-display text-[clamp(2.4rem,4.5vw,3.8rem)] leading-none">
        {t('Feedback & fixes','Geri bildirim ve düzeltmeler')}</h1>
      <span className="row text-sm text-ink/75"><LockKeyIcon/>{t('Local review only','Yalnız yerel inceleme')}</span>
    </div>
    <p className="note mb-5">{t('Review the guide, choose a correction and compare an archived take.',
      'Kılavuzu inceleyin, düzeltmeyi seçin ve arşivden bir denemeyle karşılaştırın.')}</p>
    {!index.data ? <Loading {...index}/> : !valid ? <Unavailable refresh={index.reload}/> :
      !works.length ? <p>{t('No local review plans available.','Yerel inceleme planı yok.')}</p> : <>
        <nav aria-label={t('Scenes','Sahneler')} className="row flex-wrap gap-x-6 border-b border-silver">
          {works.map(w=><a key={link(w)} href={link(w)} aria-current={w===work ? 'page' : undefined}
            className="row -mb-px min-h-12 border-b-2 border-transparent py-2 font-medium hover:text-accent
              aria-[current=page]:border-accent aria-[current=page]:text-accent">{w.title}</a>)}
        </nav>
        {work ? <Scene key={link(work)} work={work} selected={selected} refresh={index.reload}/> :
          <p className="note mt-6">{t('No review plans for this scene. Choose a scene above.',
            'Bu sahnede inceleme planı yok. Yukarıdan bir sahne seçin.')}</p>}
      </>}
  </div>
}
