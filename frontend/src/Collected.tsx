import { useEffect, useRef, useState } from 'react'
import { ArrowClockwiseIcon, CaretLeftIcon, CaretRightIcon, ColumnsIcon, LinkIcon, FlagIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { useResource } from './api'
import { names, providers, type Provider } from './comparisonLabels'
import { useLanguage } from './language'
import { Loading } from './shared'
import type { Catalog } from './Library'
import ContinuityEvidence, { type ContinuityCue } from './ContinuityEvidence'

type Scan = {
  provider:Provider; seen:number; archived:number; failed:number
  status:'complete'|'partial'|'known_only'|'not_configured'|'unauthorized'|'unavailable'|'unsupported'
}
type Shot = {archive_scope?:string;archive_plans?:string[];window?:{edit:string;start:number;stop:number;fps:number};project:string|null; work:string|null; plan:string|null; plans?:string[]; take?:string|null}
type Result = Shot & {
  continuity?:ContinuityCue
  id:string; provider:Provider; model:string; created:number; playable:boolean
  match_note?:'layer'|'photo_insert'|'derived'|'discarded'|'changes_requested'|'count_mismatch'|'action_mismatch'|'failed_rehearsal'
  status:'linked'|'review'; candidates:Shot[]; clip:string|null
  reason:'exact_job'|'catalog'|'reference'|'prompt_only'|'conflict'|'no_match'|'missing_shot'
    |'archive_record'|'historical'|'rehearsal'|'voice_test'|'shared'|'alternate'|'edit_source'|'visual_candidate'|'project_only'|'other_project'
}
type Report = {allowed:false; checked_at:number; providers:Scan[]; items:Result[]}

function ProviderSummary({data,selected,choose}:{
  data:Report; selected:Provider|'all'; choose:(key:Provider|'all')=>void
}) {
  const {t} = useLanguage()
  const states = {
    complete:t('Scan complete','Tarama tamamlandı'), partial:t('Partial scan','Kısmi tarama'),
    known_only:t('Known jobs only','Yalnızca bilinen işler'), not_configured:t('Not connected','Bağlı değil'),
    unauthorized:t('Access denied','Erişim reddedildi'), unavailable:t('Scan unavailable','Tarama yapılamadı'),
    unsupported:t('History unavailable','Geçmişe erişilemiyor')
  }
  return <div className="my-4 grid gap-1 border-y border-silver py-2 md:grid-cols-[auto_repeat(3,1fr)]"
    role="group" aria-label={t('Provider','Sağlayıcı')}>
    {(['all',...providers] as const).map(key=>{
      const scan = data.providers.find(s=>s.provider===key)
      return <button key={key} data-collection-provider={key} aria-pressed={selected===key} onClick={()=>choose(key)}
        className="row min-h-11 flex-wrap justify-between gap-y-1 rounded px-3 py-2 text-left text-sm hover:bg-silver/20 aria-pressed:bg-accent/10 aria-pressed:text-accent md:block">
        <span className="block font-medium md:text-base">{key==='all' ? t('All providers','Tüm sağlayıcılar') : names[key]}</span>
        {key!=='all' && <span className="block">{scan ? states[scan.status] : t('No scan','Taranmadı')}</span>}
        {scan && <span className="numbers block w-full text-ink/75">
          {scan.seen} {t('seen','görüldü')} · {scan.archived} {t('archived','arşivlendi')}
          {scan.failed>0 && <span className="text-accent"> · {scan.failed} {t('failed','başarısız')}</span>}
        </span>}
      </button>
    })}
  </div>
}

function Preview({item,label,cue}:{item:Result; label:string; cue?:ContinuityCue}) {
  const {t} = useLanguage()
  const [failed,setFailed] = useState(false)
  const [video,bind] = useState<HTMLVideoElement|null>(null)
  const unavailable = !item.playable || failed
  return <>
    {unavailable ? <div role="status" className="row aspect-video justify-center rounded-md border border-silver bg-panel p-4">
      <WarningCircleIcon size={22} className="shrink-0"/>
      {failed ? t('Playback failed. Check the local file.','Oynatılamadı. Yerel dosyayı kontrol edin.')
        : t('Local video unavailable.','Yerel videoya erişilemiyor.')}
    </div> : <video className="block aspect-video w-full rounded-md bg-black" aria-label={label} controls playsInline
      onLoadedMetadata={event=>bind(event.currentTarget)} onEmptied={()=>bind(null)}
      preload="metadata" src={'/api/collected/clips/'+encodeURIComponent(item.id)} onError={()=>setFailed(true)}/>}
    {cue && <ContinuityEvidence cue={cue} video={unavailable ? null : video}/>}
  </>
}

function Results({items,all,catalog}:{items:Result[]; all:Result[]; catalog?:Catalog}) {
  const {t,language} = useLanguage()
  const [selection,choose] = useState('')
  const [referenceId,compare] = useState('')
  const select = (id:string) => { choose(id); compare('') }
  const list = useRef<HTMLDivElement>(null)
  const index = Math.max(items.findIndex(i=>i.id===selection),0)
  const current = items[index]
  useEffect(()=>{
    const panel = list.current
    const active = panel?.querySelector<HTMLElement>('[aria-pressed=true]')
    if (!active || !panel) return
    if (active.offsetTop<panel.scrollTop || active.offsetTop+active.offsetHeight>panel.scrollTop+panel.clientHeight)
      panel.scrollTop = active.offsetTop - (panel.clientHeight-active.offsetHeight)/2
  },[current?.id])
  if (!current) return <p role="status" className="note py-5">{t('No videos match these filters.','Bu filtrelere uygun video yok.')}</p>
  const date = new Intl.DateTimeFormat(language,{dateStyle:'medium',timeStyle:'medium'})
  const stamp = (item:Result)=>item.created ? date.format(item.created*1000) : t('Date unknown','Tarih bilinmiyor')
  const labels = new Map(catalog?.projects.flatMap(p=>p.works.map(w=>[p.id+'/'+w.id,
    p.title+(p.works.length>1 ? ' · '+w.title : '')] as const)))
  const projects = new Map(catalog?.projects.map(p=>[p.id,p.title]))
  const shot = ({project, work, plan, plans, take, window:span, archive_scope, archive_plans}:Shot) => [
    labels.get(project+'/'+work) ?? [project && (projects.get(project) ?? project),work].filter(Boolean).join(' · '),
    plans?.length ? plans.join(', ') : plan,take,
    archive_scope,
    archive_plans && t('Original plan','Özgün plan')+' '+archive_plans.join(', '),
    span && span.edit.toUpperCase()+' · '+t('Frames','Kareler')+' '+span.start+'–'+(span.stop-1)
  ].filter(Boolean).join(' · ')
  const reasons = {
    exact_job:t('Matched the recorded provider job.','Kayıtlı sağlayıcı işiyle eşleşti.'),
    catalog:t('Matched the local catalog.','Yerel katalogla eşleşti.'),
    reference:t('Matched a shot reference.','Plan referansıyla eşleşti.'),
    prompt_only:t('Only the prompt matches. Check the suggested shot.','Yalnızca istem eşleşiyor. Önerilen planı kontrol edin.'),
    conflict:t('Conflicting matches. Check the shot before linking.','Eşleşmeler çelişiyor. Bağlamadan önce planı kontrol edin.'),
    no_match:t('No reliable shot match.','Güvenilir plan eşleşmesi yok.'),
    missing_shot:t('The shot is missing from the record.','Kayıtta plan bilgisi eksik.'),
    shared:t('These shots share a documented source. It may have supplied only a layer or an earlier version.',
      'Bu planların ortak kaynağı belgelenmiş. Yalnızca bir katmanda veya önceki bir sürümde kullanılmış olabilir.'),
    archive_record:t('The original production record and local footage identify this shot outside the Studio catalog.',
      'Özgün yapım kaydı ve yerel görüntü, Studio kataloğu dışındaki bu planı doğruluyor.'),
    rehearsal:t('The original rehearsal records and images identify this target. Current shot numbers may differ.',
      'Özgün prova kaydı ve görüntüler hedefi doğruluyor. Güncel plan kodları farklı olabilir.'),
    voice_test:t('This is a dialogue or voice test for the original plan. The picture stays outside the current cut.',
      'Özgün plan için bir replik veya ses denemesi. Görüntü güncel kurguya eklenmez.'),
    historical:t('A matching sequence was found in this earlier edit. This identifies a source window only. The current shot stays open.',
      'Önceki kurguda eşleşen bir kare dizisi bulundu. Eşleşme bu aralık için geçerli. Güncel plan ataması açık kalır.'),
    edit_source:t('The edit records identify this video as a source for the listed shots. It may supply only one layer.',
      'Kurgu kayıtlarında bu video, belirtilen planların kaynağı olarak geçiyor. Yalnızca bir katmanda kullanılmış olabilir.'),
    alternate:t('The intended shots are verified. Selection for the cut is a separate decision.',
      'Hedef planlar doğrulandı. Kurgu için seçim ayrı bir karardır.'),
    visual_candidate:t('The images suggest a possible match. Check the suggested shots before linking.',
      'Görüntüler olası bir eşleşmeye işaret ediyor. Bağlamadan önce önerilen planları kontrol edin.'),
    project_only:t('The project is known. The shot still needs review.',
      'Yapım biliniyor. Planın incelenmesi gerekiyor.'),
    other_project:t('This video belongs to a project outside the current catalog.',
      'Bu video mevcut katalogda bulunmayan bir yapıma ait.')
  }
  const notes = {
    layer:t('Only part of the image or one compositing layer was verified.',
      'Görüntünün yalnızca bir bölümü veya tek bir katmanı doğrulandı.'),
    photo_insert:t('A frame from this take supplied a still image within another shot.',
      'Bu çekimden bir kare başka bir planın içinde sabit görüntü olarak kullanıldı.'),
    derived:t('The sequence matches. An intermediate version may have been used in the edit.',
      'Kare dizisi eşleşiyor. Kurguda bir ara sürüm kullanılmış olabilir.'),
    discarded:t('The earlier review marked this take as discarded.', 'Önceki incelemede bu deneme elenmiş.'),
    changes_requested:t('The earlier review requested changes.', 'Önceki incelemede değişiklik istenmiş.'),
    count_mismatch:t('The intended action is clear. The number of props differs from the plan.',
      'Hedef hareket doğrulandı. Aksesuar sayısı plandan farklı.'),
    failed_rehearsal:t('The director identified an unsuccessful rehearsal of this shot. Keep it out of the cut.',
      'Yönetmen bu planın provasını başarısız olarak işaretledi. Kurguya almayın.'),
    action_mismatch:t('The recorded action and prop count differ from the plan. Confirm whether this was a separate test.',
      'Hareket ve aksesuar sayısı plandan farklı. Ayrı bir deneme olup olmadığını kontrol edin.')
  }
  const status = {review:t('Needs review','İnceleme bekliyor'),linked:t('Linked','Eşleşti')}
  const kind:Partial<Record<Result['reason'],string>> = {
    shared:t('Shared source','Ortak kaynak'), alternate:t('Alternate','Alternatif'),
    archive_record:t('Archive match','Arşiv eşleşmesi'),
    rehearsal:t('Rehearsal target','Prova hedefi'), voice_test:t('Voice test','Ses denemesi'),
    historical:t('Earlier edit','Önceki kurgu'),
    edit_source:t('Documented edit source','Belgelenmiş kurgu kaynağı'),
    visual_candidate:t('Visual match to review','Görsel eşleşme incelenecek'),
    project_only:t('Project only','Yalnızca yapım'), other_project:t('Outside catalog','Katalog dışı')
  }
  const badge = (item:Result) => item.match_note==='failed_rehearsal'
    ? t('Unsuccessful rehearsal','Başarısız prova') : kind[item.reason] ?? status[item.status]
  const title = (item:Result)=>names[item.provider]+' · '+item.model
  // Search the whole report, even when the user filters the review queue by provider.
  const candidates = current.candidates.map(c=>{
    const reference = current.playable && c.project && c.work && c.plan ? all.find(r=>
      r.status==='linked' && r.playable && (r.reason==='exact_job' || r.reason==='catalog') &&
      r.project===c.project && r.work===c.work && r.plan===c.plan && r.id!==current.id) : undefined
    return {candidate:c,reference}
  })
  const span = current.window
  const showGuide = span && current.id===referenceId
  const reference = candidates.find(c=>c.reference?.id===referenceId)?.reference
  return <section className="viewer mt-4 [overflow-wrap:anywhere]">
    <div data-collection-detail className="min-w-0">
      <div className={reference || showGuide ? 'grid gap-3 sm:grid-cols-2' : undefined}>
        <figure className="min-w-0">
          <Preview key={current.id} item={current} cue={current.continuity} label={title(current)+' · '+stamp(current)}/>
          {reference && <figcaption className="mt-2 text-sm">{t('Under review','İncelenen video')} · {title(current)}</figcaption>}
        </figure>
        {showGuide && <figure className="min-w-0" data-collection-guide>
          <video key={current.id} className="block aspect-video w-full rounded-md bg-black" controls playsInline
            aria-label={t('Earlier edit','Önceki kurgu')+' · '+span.edit.toUpperCase()} preload="metadata"
            src={'/api/collected/clips/'+encodeURIComponent(current.id)+'/guide#t='+span.start/span.fps+','+span.stop/span.fps}/>
          <figcaption className="mt-2 text-sm">{shot(current)}</figcaption>
        </figure>}
        {reference && <figure data-collection-reference className="min-w-0">
          <Preview key={reference.id} item={reference} label={t('Reference','Referans')+' · '+shot(reference)}/>
          <figcaption className="mt-2 text-sm">
            <span className="block font-medium text-accent">{t('Reference','Referans')} · {shot(reference)}</span>
            {title(reference)}
          </figcaption>
        </figure>}
      </div>
      <div className="row mt-3 flex-wrap justify-between">
        <h2>{title(current)}</h2>
        <div className="row shrink-0">
          <button className="secondary size-11 p-0" disabled={!index} aria-label={t('Previous video','Önceki video')}
            onClick={()=>select(items[index-1].id)}><CaretLeftIcon/></button>
          <span className="numbers text-sm">{index+1} / {items.length}</span>
          <button className="secondary size-11 p-0" disabled={index===items.length-1} aria-label={t('Next video','Sonraki video')}
            onClick={()=>select(items[index+1].id)}><CaretRightIcon/></button>
        </div>
      </div>
      <p className="note numbers text-sm">{stamp(current)}</p>
      <div aria-live="polite" className="mt-4 space-y-1 border-t border-silver pt-3">
        <p className="row font-medium text-accent">
          {current.status==='linked' ? <LinkIcon/> : <FlagIcon/>}{badge(current)}
        </p>
        {shot(current) && <p>{shot(current)}</p>}
        <p className="note" data-collection-reason={current.reason}>{reasons[current.reason]}</p>
        {current.match_note && <p data-match-note={current.match_note} className="text-sm font-medium">
          {notes[current.match_note]}
        </p>}
        {span && <button className="secondary text-sm" aria-pressed={!!showGuide}
          onClick={()=>compare(showGuide ? '' : current.id)}>
          <ColumnsIcon/>{showGuide ? t('Close comparison','Karşılaştırmayı kapat') : t('Compare earlier edit','Önceki kurguyla karşılaştır')}
        </button>}
        {current.candidates.length>0 && <div data-collection-candidates className="pt-2">
          <h3>{t('Suggested shots','Önerilen planlar')}</h3>
          <ul className="divide-y divide-silver">{candidates.map(({candidate,reference:ref},i)=>
            <li className="row flex-wrap justify-between py-2" key={i}>
              <span>{shot(candidate)}</span>
              {ref ? <button className="secondary text-sm" aria-pressed={ref.id===referenceId}
                aria-label={t('Compare','Karşılaştır')+' · '+shot(candidate)}
                onClick={()=>compare(ref.id===referenceId ? '' : ref.id)}>
                <ColumnsIcon/>{ref.id===referenceId ? t('Close comparison','Karşılaştırmayı kapat') : t('Compare','Karşılaştır')}
              </button> : <span className="note text-sm">{t('Comparison unavailable','Karşılaştırma yapılamıyor')}</span>}
            </li>)}</ul>
        </div>}
      </div>
    </div>
    <div className="reels">
      <div className="reel-list" ref={list} role="group" aria-label={t('Videos','Videolar')}>
        {items.map((item,i)=><button key={item.id} data-collection-result={item.status} aria-pressed={item.id===current.id}
          onClick={()=>select(item.id)}>
          {item.status==='review' ? <FlagIcon size={19}/> : <LinkIcon size={19}/>}
          <span className="min-w-0">
            <span className="block">{shot(item) || title(item)}</span>
            <span className="block text-xs text-ink/75">{shot(item) ? names[item.provider]+' · ' : ''}{stamp(item)}</span>
            <span className="block text-xs">{badge(item)}{!item.playable && ' · '+t('Unavailable','Erişilemiyor')}</span>
          </span>
          <span className="numbers text-xs">{i+1}</span>
        </button>)}
      </div>
    </div>
  </section>
}

export default function Collected({route}:{route:string}) {
  const {t,language} = useLanguage()
  const report = useResource<Report>('/api/collected')
  const catalog = useResource<Catalog>('/api/library')
  const [provider,selectProvider] = useState<Provider|'all'>('all')
  const [project,selectProject] = useState('')
  const reasons:Record<Result['reason'],[Result['status'],string,string]> = {
    conflict:['review','conflicts',t('Conflicting evidence','Çelişkili kanıtlar')],
    visual_candidate:['review','candidates',t('Visual candidates','Görsel adaylar')],
    project_only:['review','project-only',t('Project only','Yalnızca yapım')],
    other_project:['review','other-project',t('Outside catalog','Katalog dışı')],
    prompt_only:['review','prompt',t('Prompt only','Yalnızca istem')],
    missing_shot:['review','unknown',t('Shot unknown','Plan belirsiz')],
    no_match:['review','unmatched',t('No match','Eşleşme yok')],
    shared:['linked','shared',t('Shared sources','Ortak kaynaklar')],
    alternate:['linked','alternates',t('Alternates','Alternatifler')],
    archive_record:['linked','archive-records',t('Matched outside catalog','Katalog dışı eşleşenler')],
    rehearsal:['linked','rehearsals',t('Rehearsal targets','Prova hedefleri')],
    voice_test:['linked','voice-tests',t('Voice tests','Ses denemeleri')],
    historical:['linked','history',t('Earlier edits','Önceki kurgular')],
    edit_source:['linked','sources',t('Edit sources','Kurgu kaynakları')],
    exact_job:['linked','jobs',t('Recorded jobs','Kayıtlı işler')],
    catalog:['linked','catalog',t('Catalog matches','Katalog eşleşmeleri')],
    reference:['linked','references',t('Shot references','Plan referansları')]
  }
  const slug = route.split('/')[1]
  const match = Object.entries(reasons).find(([,value])=>value[1]===slug)
  const filter = match?.[1][0] ?? (slug==='linked' ? 'linked' : slug==='review' ? 'review' : 'all')
  const data = report.data
  const reviews = [
    {key:'notes',label:t('With review notes','İnceleme notu olanlar'),test:(i:Result)=>!!i.match_note},
    {key:'issues',label:t('Continuity issues','Devamlılık sorunları'),test:(i:Result)=>
      ['source','proposed','edit'].includes(i.continuity?.scope ?? '')},
    {key:'uncertain',label:t('Needs director review','Yönetmen incelemesi gerekenler'),test:(i:Result)=>
      i.continuity?.scope==='review' && !i.continuity.decision},
    {key:'decisions',label:t('Director decisions','Yönetmen kararları'),test:(i:Result)=>!!i.continuity?.decision},
  ]
  const review = reviews.find(r=>r.key===slug)
  const selectedReason = review?.key ?? match?.[0] ?? ''
  const items = data?.items.filter(i=>(provider==='all' || i.provider===provider) && (!project ||
    (project==='-' ? !i.project : i.project===project || i.candidates.some(c=>c.project===project)))) ?? []
  const visible = items.filter(i=>(filter==='all' || i.status===filter) &&
    (review ? review.test(i) : !selectedReason || i.reason===selectedReason))
  const filters = {all:t('All','Tümü'),review:t('Needs review','İnceleme bekliyor'),linked:t('Linked','Eşleşti')}
  return <article data-collected>
    <div className="row mt-6 flex-wrap justify-between gap-4">
      <h1 className="font-display text-[clamp(2.6rem,5vw,4.2rem)] leading-none">{t('Collected videos','Toplanan videolar')}</h1>
      {data && <button className="secondary" onClick={()=>{report.reload(); catalog.reload()}}>
        <ArrowClockwiseIcon/>{t('Refresh local report','Yerel raporu yenile')}
      </button>}
    </div>
    <div className="note row my-3 flex-wrap justify-between">
      <p>{t('Review uncertain matches here. Playing a video leaves its shot assignment unchanged.',
        'Belirsiz eşleşmeleri burada inceleyin. Videoyu oynatmak plan atamasını değiştirmez.')}</p>
      {!!data?.checked_at && <p className="numbers text-sm">{t('Last scan','Son tarama')} · {new Date(data.checked_at*1000)
        .toLocaleString(language,{dateStyle:'medium',timeStyle:'short'})}</p>}
    </div>
    {report.error ? <div className="space-y-4">
      <p role="alert">{t('The local collection report is unavailable.','Yerel toplama raporuna erişilemiyor.')}</p>
      <button className="secondary" onClick={report.reload}>{t('Try again','Yeniden dene')}</button>
    </div> : !data ? <Loading reload={report.reload}/> :
      !data.checked_at ? <p role="status" className="border-t border-silver py-5">
        {t('No collection report yet. Refresh after the first local scan.','Henüz toplama raporu yok. İlk yerel taramadan sonra yenileyin.')}
      </p> : <>
        {data.items.some(i=>i.continuity?.scope==='review') && <a className="secondary mb-4 text-sm" href="#collected/director">
          <ColumnsIcon/>{t('Compare frames and feedback','Kareleri ve görüşleri karşılaştır')}</a>}
        <ProviderSummary data={data} selected={provider} choose={selectProvider}/>
        {!data.items.length ? <p role="status">{t('No videos in this report. Check the provider statuses above.',
          'Bu raporda video yok. Yukarıdaki sağlayıcı durumlarını kontrol edin.')}</p> : <>
          <div className="row flex-wrap justify-between gap-3">
          <div className="reel-filters" role="group" aria-label={t('Shot assignment','Plan ataması')}>
            {(['all','review','linked'] as const).map(key=><button key={key} className="min-h-11" data-collection-filter={key}
              aria-pressed={filter===key} onClick={()=>{window.location.hash=key==='all' ? 'collected' : 'collected/'+key}}>
              {filters[key]} <span className="numbers">{key==='all' ? items.length : items.filter(i=>i.status===key).length}</span>
            </button>)}
          </div>
          <div className="grid w-full max-w-full gap-2 sm:w-auto sm:grid-cols-2">
            <select className="max-w-full sm:max-w-64" value={project} aria-label={t('Project','Yapım')}
              onChange={e=>selectProject(e.target.value)}>
              <option value="">{t('All projects','Tüm yapımlar')}</option>
              {catalog.data?.projects.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}
              <option value="-">{t('Unassigned','Atanmamış')}</option>
            </select>
            <select className="max-w-full sm:max-w-72" value={selectedReason} data-collection-match
              aria-label={filter==='review' ? t('Review reason','İnceleme nedeni') : t('Match type','Eşleşme türü')}
              onChange={e=>{
                const value=e.target.value
                const next=Object.entries(reasons).find(([key])=>key===value)?.[1][1] ?? (value || filter)
                window.location.hash=next==='all' ? 'collected' : 'collected/'+next
              }}>
              <option value="">{filter==='review' ? t('All reasons','Tüm nedenler') : t('All match types','Tüm eşleşme türleri')}</option>
              {filter==='all' && reviews.map(r=><option key={r.key} value={r.key}>
                {r.label} · {items.filter(r.test).length}
              </option>)}
              {(['review','linked'] as const).map(group=>(filter==='all' || filter===group) &&
                <optgroup key={group} label={filters[group]}>
                  {Object.entries(reasons).map(([key,[status,,label]])=>status===group && <option key={key} value={key}>
                    {label} · {items.filter(i=>i.reason===key).length}
                  </option>)}
                </optgroup>)}
            </select>
          </div>
          </div>
          <Results key={[provider,filter,project,selectedReason].join('/')} items={visible} all={data.items} catalog={catalog.data}/>
        </>}
      </>}
  </article>
}
