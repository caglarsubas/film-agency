import { useEffect, useRef, useState } from 'react'
import { ArrowClockwiseIcon, CaretLeftIcon, CaretRightIcon, LinkIcon, FlagIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { useResource } from './api'
import { names, providers, type Provider } from './comparisonLabels'
import { useLanguage } from './language'
import { Loading } from './shared'
import type { Catalog } from './Library'

type Scan = {
  provider:Provider; seen:number; archived:number; failed:number
  status:'complete'|'partial'|'known_only'|'not_configured'|'unauthorized'|'unavailable'|'unsupported'
}
type Shot = {project:string|null; work:string|null; plan:string|null; take?:string|null}
type Result = Shot & {
  id:string; provider:Provider; model:string; created:number; playable:boolean
  status:'linked'|'review'; candidates:Shot[]; clip:string|null
  reason:'exact_job'|'catalog'|'reference'|'prompt_only'|'conflict'|'no_match'|'missing_shot'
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

function Preview({item,label}:{item:Result; label:string}) {
  const {t} = useLanguage()
  const [failed,setFailed] = useState(false)
  if (!item.playable || failed) return <div role="status" className="row aspect-video justify-center rounded-md border border-silver bg-panel p-4">
    <WarningCircleIcon size={22} className="shrink-0"/>
    {failed ? t('Playback failed. Check the local file.','Oynatılamadı. Yerel dosyayı kontrol edin.')
      : t('Local video unavailable.','Yerel videoya erişilemiyor.')}
  </div>
  return <video className="block aspect-video w-full rounded-md bg-black" aria-label={label} controls playsInline
    preload="metadata" src={'/api/collected/clips/'+encodeURIComponent(item.id)} onError={()=>setFailed(true)}/>
}

function Results({items,catalog}:{items:Result[]; catalog?:Catalog}) {
  const {t,language} = useLanguage()
  const [selection,choose] = useState('')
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
  const shot = ({project, work, plan, take}:Shot) => [
    labels.get(project+'/'+work) ?? [project,work].filter(Boolean).join(' · '),plan,take
  ].filter(Boolean).join(' · ')
  const reasons = {
    exact_job:t('Matched the recorded provider job.','Kayıtlı sağlayıcı işiyle eşleşti.'),
    catalog:t('Matched the local catalog.','Yerel katalogla eşleşti.'),
    reference:t('Matched a shot reference.','Plan referansıyla eşleşti.'),
    prompt_only:t('Only the prompt matches. Check the suggested shot.','Yalnızca istem eşleşiyor. Önerilen planı kontrol edin.'),
    conflict:t('Conflicting matches. Check the shot before linking.','Eşleşmeler çelişiyor. Bağlamadan önce planı kontrol edin.'),
    no_match:t('No reliable shot match.','Güvenilir plan eşleşmesi yok.'),
    missing_shot:t('The shot is missing from the record.','Kayıtta plan bilgisi eksik.')
  }
  const status = {review:t('Needs review','İnceleme bekliyor'),linked:t('Linked','Eşleşti')}
  const title = (item:Result)=>names[item.provider]+' · '+item.model
  return <section className="viewer mt-4 [overflow-wrap:anywhere]">
    <div data-collection-detail className="min-w-0">
      <Preview key={current.id} item={current} label={title(current)+' · '+stamp(current)}/>
      <div className="row mt-3 flex-wrap justify-between">
        <h2>{title(current)}</h2>
        <div className="row shrink-0">
          <button className="secondary size-11 p-0" disabled={!index} aria-label={t('Previous video','Önceki video')}
            onClick={()=>choose(items[index-1].id)}><CaretLeftIcon/></button>
          <span className="numbers text-sm">{index+1} / {items.length}</span>
          <button className="secondary size-11 p-0" disabled={index===items.length-1} aria-label={t('Next video','Sonraki video')}
            onClick={()=>choose(items[index+1].id)}><CaretRightIcon/></button>
        </div>
      </div>
      <p className="note numbers text-sm">{stamp(current)}</p>
      <div aria-live="polite" className="mt-4 space-y-1 border-t border-silver pt-3">
        <p className="row font-medium text-accent">
          {current.status==='linked' ? <LinkIcon/> : <FlagIcon/>}{status[current.status]}
        </p>
        {shot(current) && <p>{shot(current)}</p>}
        <p className="note" data-collection-reason={current.reason}>{reasons[current.reason]}</p>
        {current.candidates.length>0 && <div data-collection-candidates className="pt-2">
          <h3>{t('Suggested shots','Önerilen planlar')}</h3>
          <ul className="list-inside list-disc">{current.candidates.map((c,i)=><li key={i}>{shot(c)}</li>)}</ul>
        </div>}
      </div>
    </div>
    <div className="reels">
      <div className="reel-list" ref={list} role="group" aria-label={t('Videos','Videolar')}>
        {items.map((item,i)=><button key={item.id} data-collection-result={item.status} aria-pressed={item.id===current.id}
          onClick={()=>choose(item.id)}>
          {item.status==='review' ? <FlagIcon size={19}/> : <LinkIcon size={19}/>}
          <span className="min-w-0">
            <span className="block">{shot(item) || title(item)}</span>
            <span className="block text-xs text-ink/75">{shot(item) ? names[item.provider]+' · ' : ''}{stamp(item)}</span>
            <span className="block text-xs">{status[item.status]}{!item.playable && ' · '+t('Unavailable','Erişilemiyor')}</span>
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
  const filter = route==='#collected/linked' ? 'linked' : route==='#collected' ? 'all' : 'review'
  const [reason,selectReason] = useState('')
  useEffect(()=>{if (filter!=='review') selectReason('')},[filter])
  const data = report.data
  const selectedReason = route==='#collected/conflicts' ? 'conflict' : reason
  const items = data?.items.filter(i=>(provider==='all' || i.provider===provider) && (!project ||
    (project==='-' ? !i.project : i.project===project || i.candidates.some(c=>c.project===project)))) ?? []
  const visible = items.filter(i=>(filter==='all' || i.status===filter) &&
    (filter!=='review' || !selectedReason || i.reason===selectedReason))
  const reasons = {
    conflict:t('Conflicting evidence','Çelişkili kanıtlar'), prompt_only:t('Prompt only','Yalnızca istem'),
    missing_shot:t('Shot unknown','Plan belirsiz'), no_match:t('No match','Eşleşme yok')
  }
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
        <ProviderSummary data={data} selected={provider} choose={selectProvider}/>
        {!data.items.length ? <p role="status">{t('No videos in this report. Check the provider statuses above.',
          'Bu raporda video yok. Yukarıdaki sağlayıcı durumlarını kontrol edin.')}</p> : <>
          <div className="row flex-wrap justify-between gap-3">
          <div className="reel-filters" role="group" aria-label={t('Shot assignment','Plan ataması')}>
            {(['all','review','linked'] as const).map(key=><button key={key} className="min-h-11" data-collection-filter={key}
              aria-pressed={filter===key} onClick={()=>{selectReason(''); window.location.hash=key==='all' ? 'collected' : 'collected/'+key}}>
              {filters[key]} <span className="numbers">{key==='all' ? items.length : items.filter(i=>i.status===key).length}</span>
            </button>)}
          </div>
          <div className="row max-w-full flex-wrap gap-2">
            <select className="max-w-full sm:max-w-64" value={project} aria-label={t('Project','Yapım')}
              onChange={e=>selectProject(e.target.value)}>
              <option value="">{t('All projects','Tüm yapımlar')}</option>
              {catalog.data?.projects.map(p=><option key={p.id} value={p.id}>{p.title}</option>)}
              <option value="-">{t('Unassigned','Atanmamış')}</option>
            </select>
            {filter==='review' && <select className="max-w-full" value={selectedReason}
              aria-label={t('Review reason','İnceleme nedeni')} onChange={e=>{
                const value=e.target.value
                if (value==='conflict') {selectReason(''); window.location.hash='collected/conflicts'}
                else {
                  if (route==='#collected/conflicts') window.location.hash='collected/review'
                  selectReason(value)
                }
              }}>
              <option value="">{t('All reasons','Tüm nedenler')}</option>
              {Object.entries(reasons).map(([key,label])=><option key={key} value={key}>
                {label} · {items.filter(i=>i.reason===key).length}
              </option>)}
            </select>}
          </div>
          </div>
          <Results key={[provider,filter,project,selectedReason].join('/')} items={visible} catalog={catalog.data}/>
        </>}
      </>}
  </article>
}
