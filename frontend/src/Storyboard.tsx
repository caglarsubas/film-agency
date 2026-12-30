import { useEffect, useRef, useState } from 'react'
import { CaretLeftIcon, CaretRightIcon, ColumnsIcon, FloppyDiskIcon, ListChecksIcon, ScissorsIcon, SquaresFourIcon } from '@phosphor-icons/react'
import { api, RequestError, session, useResource } from './api'
import { Still } from './BoundaryReview'
import { SemanticReview, type Semantic } from './SemanticReview'
import { CutAnalysis, type Analysis } from './CutAnalysis'
import { AfterCut, type SourceNotes } from './AfterCut'
import { ShotChecks } from './ShotChecks'
import type { Clip } from './Library'
import { useLanguage } from './language'
import './storyboard.css'

type Props = {
  clip:Clip; edits:Clip[]; clips:Clip[]; path:string; playback:string; initialFrame:number
  onEdit:(id:string)=>void; onFrame:(n:number)=>void
  onReview:(index:number, frame:number)=>void; onCompare:(frame:number,take:Clip)=>void
}
const pageSize=6
const fields = ['intent','entry','exit','camera','lighting','continuity'] as const
type Notes = Record<typeof fields[number],string> & {take_id:string|null; take_key:string|null}
type Draft = Notes & {base_version:number; request_id:string}
type Saved = Draft & {archive?:SourceNotes; version:number; created_at:string; frame:number; take_missing:boolean}

function notes(item?:Notes): Notes {
  return {intent:item?.intent ?? '', entry:item?.entry ?? '', exit:item?.exit ?? '',
    camera:item?.camera ?? '', lighting:item?.lighting ?? '', continuity:item?.continuity ?? '',
    take_id:item?.take_id ?? null, take_key:item?.take_key ?? null}
}

function read(key:string): Draft | undefined {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    if (value && Number.isInteger(value.base_version) && value.base_version>=0 &&
        typeof value.request_id==='string' && /^[a-f0-9-]{36}$/.test(value.request_id) &&
        fields.every(field=>typeof value[field]==='string' && value[field].length<=1000) &&
        ((value.take_id===null && value.take_key===null) ||
         (/^[a-z0-9_-]{1,64}$/.test(value.take_id) && /^[a-f0-9]{64}$/.test(value.take_key)))) {
      return {...notes(value),base_version:value.base_version,request_id:value.request_id}
    }
  } catch { /* Unreadable storage should not prevent reviewing the edit. */ }
}

export function Storyboard(props:Props) {
  const {t} = useLanguage()
  const {clip,path}=props
  const [frame,remember]=useState(props.initialFrame)
  const endpoint = path+clip.id+'/storyboard'
  const {data,error,reload} = useResource<{items:Saved[]; analysis?:Analysis; semantic?:Semantic}>(endpoint+'?review_key='+clip.review_key)
  if (error) return <div className="row flex-wrap" role="alert">
    {t('Check the local edit and reload the storyboard.', 'Yerel kurguyu kontrol edip çekim panosunu yenileyin.')}
    <button className="secondary" onClick={reload}>{t('Retry','Yeniden dene')}</button>
  </div>
  if (!data) return <p role="status">{t('Loading shots…','Planlar yükleniyor…')}</p>
  return <ShotBoard {...props} initialFrame={frame} onFrame={n=>{remember(n);props.onFrame(n)}}
    endpoint={endpoint} analysis={data.analysis} semantic={data.semantic} history={data.items} reload={reload}/>
}

function ShotBoard({clip,edits,clips,path,playback,initialFrame,onEdit,onFrame,onReview,onCompare,
  endpoint,history,reload,analysis,semantic}:Props & {endpoint:string; analysis?:Analysis; semantic?:Semantic; history:Saved[]; reload:()=>void}) {
  const {t,language}=useLanguage()
  const {markers,fps}=clip
  const [index,select]=useState(()=>Math.max(0,markers.findIndex(m=>m.frame===initialFrame)))
  const [versions,setVersions]=useState(history)
  const [past,inspect]=useState<number>()
  const [sheet,setSheet]=useState<number>()
  const [mode,view]=useState<'checks'|'analysis'|'semantic'>()
  const analyzing=mode==='analysis'
  const checking=mode==='checks'
  function seekReview(n:number) {
    const pos=markers.findIndex(m=>m.frame>n)
    onReview(pos===-1 ? markers.length-1 : Math.max(0,pos-1), n)
  }
  const [pending,saving]=useState(false)
  const [error,fail]=useState<number>()
  const [storageError,warn]=useState(false)
  const list=useRef<HTMLDivElement>(null)
  const key=(n:number)=>[session,'storyboard',clip.review_key,n].join('/')
  const [drafts,keep]=useState<Record<number,Draft|undefined>>(()=>{
    const result:Record<number,Draft>={}
    for (const m of markers) {
      const draft=read(key(m.frame))
      if (draft && !history.some(item=>item.request_id===draft.request_id)) result[m.frame]=draft
    }
    return result
  })
  const start=markers[index].frame
  const end=(markers[index+1]?.frame ?? clip.frames)-1
  const middle=start+Math.floor((end-start+1)/2)
  const records=versions.filter(item=>item.frame===start).sort((a,b)=>b.version-a.version)
  const current=records[0]
  const sources=new Map(versions.filter(v=>v.version===1 && v.archive).map(v=>[v.frame,v.archive!]))
  const archive=sources.get(start)
  const flagged=markers.map((m,i)=>sources.get(m.frame)?.review.length ? i : -1).filter(i=>i>=0)
  const nextFlag=flagged.find(i=>i>index) ?? flagged.find(i=>i<index)
  const prior=records.find(v=>v.version===past)
  const draft=drafts[start]
  const active=prior ?? draft ?? current
  const values=notes(active)
  const latest=current?.version ?? 0
  const stale=draft && draft.base_version!==latest
  const takes=clips.filter(c=>c.group==='take' && c.id!==clip.id)
  const take=takes.find(c=>c.id===values.take_id && c.take_key===values.take_key)
  const missing=!!(values.take_id && !take)
  const blocked=!!prior || pending
  const hasContent=fields.some(field=>values[field].trim()) || !!take
  const labels={intent:t('Story beat','Anlatı amacı'),entry:t('Opening action','Başlangıç hareketi'),
    exit:t('Closing action','Bitiş hareketi'),camera:t('Camera & movement','Kamera ve hareket'),
    lighting:t('Lighting','Işık'),continuity:t('Continuity anchors','Süreklilik ayrıntıları')}
  const duration=(n:number)=>new Intl.NumberFormat(language,{maximumFractionDigits:3}).format(n/fps)+' '+t('s','sn')
  const frames=(i:number)=>(markers[i+1]?.frame ?? clip.frames)-markers[i].frame
  const latestVersions=new Map<number,Saved>()
  for (const v of versions) {
    if (v.version>(latestVersions.get(v.frame)?.version ?? 0)) latestVersions.set(v.frame,v)
  }
  function move(i:number) {
    if (i<0 || i>=markers.length || pending) return
    setSheet(undefined)
    view(undefined)
    inspect(undefined)
    fail(undefined)
    select(i)
    onFrame(markers[i].frame)
  }
  useEffect(()=>{
    const row=list.current?.querySelector<HTMLButtonElement>('[aria-pressed=true]')
    if (!row || !list.current) return
    const parent=list.current
    if (row.offsetTop < parent.scrollTop || row.offsetTop+row.offsetHeight > parent.scrollTop+parent.clientHeight)
      parent.scrollTop=row.offsetTop - (parent.clientHeight-row.offsetHeight)/2
  },[index,sheet,checking])

  function persist(next?:Draft) {
    try {
      if (next) sessionStorage.setItem(key(start),JSON.stringify(next))
      else if (read(key(start))?.request_id===draft?.request_id) sessionStorage.removeItem(key(start))
      warn(false)
    } catch { warn(true) }
    keep(prev=>({...prev,[start]:next}))
    fail(undefined)
  }
  function change(patch:Partial<Notes>, base=draft?.base_version ?? latest) {
    const next={...values,...patch}
    persist(base===latest && JSON.stringify(next)===JSON.stringify(notes(current)) ? undefined :
      {...next,base_version:base,request_id:crypto.randomUUID()})
  }
  async function save() {
    if (!draft || blocked || stale || !hasContent || missing) return
    if (current?.take_missing && !take && !window.confirm(t(
      'The saved reference is unavailable. Save this new version without a reference?',
      'Önceki referans kullanılamıyor. Bu yeni sürüm referanssız kaydedilsin mi?'))) return
    saving(true)
    try {
      const result=await api<Saved>(endpoint,{method:'POST',
        body:JSON.stringify({...draft,frame:start,review_key:clip.review_key})})
      setVersions(old=>[result,...old.filter(v=>v.request_id!==result.request_id)])
      persist()
    } catch (cause) {fail(cause instanceof RequestError ? cause.status : 0)}
    finally {saving(false)}
  }
  return <section data-storyboard className="storyboard" aria-label={t('Storyboard','Çekim panosu')}>
    <div className="board-heading">
      <div>
        <h2>{t('Storyboard','Çekim panosu')}</h2>
        <p className="numbers mt-1 text-sm text-ink/70">{markers.length} {t('shots','plan')} · {duration(clip.frames)} · {Number(fps.toFixed(3))} fps</p>
      </div>
      <div className="row flex-wrap">
        <button type="button" className="secondary text-sm" data-board-sheet disabled={pending}
          onClick={()=>{view(undefined);setSheet(sheet===undefined ? Math.floor(index/pageSize)*pageSize : undefined)}}>
          <SquaresFourIcon size={18}/>{sheet===undefined ? t('Contact sheet','Plan görselleri') : t('Back to shot','Plana dön')}
        </button>
        <button type="button" className="secondary text-sm" data-board-checks disabled={pending}
          onClick={()=>{setSheet(undefined);view(checking?undefined:'checks')}}>
          <ListChecksIcon size={18}/>{checking ? t('Back to shot','Plana dön') : t('Shot checks','Plan kontrolleri')}
        </button>
        {semantic && <button type="button" className="secondary text-sm" data-semantic-open disabled={pending}
          onClick={()=>{setSheet(undefined);view(mode==='semantic'?undefined:'semantic')}}>
          {mode==='semantic' ? t('Back to shot','Plana dön') : t('Semantic continuity','Anlamsal süreklilik')}
        </button>}
        {analysis && <button type="button" className="secondary text-sm" data-analysis-open disabled={pending}
          onClick={()=>{setSheet(undefined);view(analyzing?undefined:'analysis')}}>
          {analyzing ? t('Back to shot','Plana dön') : t('After-cut review','Çekim sonrası inceleme')}
        </button>}
      </div>
      <label className="min-w-0 text-sm">{t('Source edit','Kaynak kurgu')}
        <select data-board-edit className="mt-1" value={clip.id} onChange={e=>onEdit(e.target.value)} disabled={pending}>
          {edits.map(c=><option key={c.id} value={c.id}>{c.title[language]}</option>)}
        </select>
      </label>
    </div>
    <div className="board-timeline" aria-hidden="true">
      {markers[0].frame>0 && <span className="unmarked" style={{flexGrow:markers[0].frame}}/>}
      {markers.map((m,i)=><span key={m.frame} style={{flexGrow:frames(i)}} data-selected={i===index}/>)}
    </div>
    {markers[0].frame>0 && <p className="mb-3 text-sm text-ink/70">
      {t('Unmarked opening','İşaretsiz giriş')} · {markers[0].frame} {t('frames','kare')}</p>}
    {mode==='semantic' && semantic ? <SemanticReview data={semantic} clip={clip} playback={playback} seek={seekReview}/> :
    analyzing && analysis ? <CutAnalysis data={analysis} clip={clip} playback={playback} seek={seekReview}/> : checking ? <ShotChecks endpoint={endpoint} clip={clip} labels={labels} versions={latestVersions}
      drafts={new Set(markers.filter(m=>drafts[m.frame]).map(m=>m.frame))} refresh={storageError ? undefined : reload}
      open={move} review={i=>{move(i);onReview(i,markers[i].frame)}}/> :
    sheet!==undefined ? <div data-contact-sheet>
      <div className="boundary-nav">
        <button type="button" disabled={!sheet} aria-label={t('Previous page','Önceki sayfa')}
          onClick={()=>setSheet(sheet-pageSize)}><CaretLeftIcon/></button>
        <h3 aria-live="polite">{t('Shots','Planlar')} {sheet+1}–{Math.min(sheet+pageSize,markers.length)} / {markers.length}</h3>
        <button type="button" disabled={sheet+pageSize>=markers.length} aria-label={t('Next page','Sonraki sayfa')}
          onClick={()=>setSheet(sheet+pageSize)}><CaretRightIcon/></button>
      </div>
      <div className="board-sheet">
        {markers.slice(sheet,sheet+pageSize).map((marker,offset)=>{
          const i=sheet+offset
          return <div key={marker.frame} data-current={index===i}>
            <Still slot="middle" url={playback} fps={fps} frame={marker.frame+Math.floor(frames(i)/2)}
              label={String(i+1).padStart(2,'0')+' · '+duration(frames(i))} onSeek={()=>move(i)}/>
            <button type="button" className="row min-h-11 w-full justify-between text-left font-medium"
              data-sheet-shot={marker.frame} onClick={()=>move(i)}>
              {marker.title[language]}<CaretRightIcon className="shrink-0"/>
            </button>
          </div>
        })}
      </div>
    </div> : <div className="board-workspace">
      <nav className="board-rail" aria-label={t('Shot list','Plan listesi')}>
        <div className="row justify-between pb-2 text-sm">
          <h3>{t('Shots','Planlar')}</h3>
          <span className="numbers text-ink/70">{latestVersions.size} / {markers.length} {t('saved','kayıtlı')}</span>
        </div>
        {nextFlag!==undefined && <button type="button" className="min-h-11 text-sm text-accent"
          data-flag-jump disabled={pending} onClick={()=>move(nextFlag)}>
          {t('Review flags','İnceleme işaretleri')} · {flagged.length} →
        </button>}
        <div className="board-list" ref={list}>
          {markers.map((m,i)=><button key={m.frame} data-board-shot={m.frame} type="button"
            aria-pressed={i===index} onClick={()=>move(i)} disabled={pending}>
            <span className="numbers text-ink/60">{String(i+1).padStart(2,'0')}</span>
            <span>{m.title[language]}
              <span className="numbers mt-1 block text-ink/70">{duration(frames(i))}
                {!!sources.get(m.frame)?.review.length && <span className="text-accent"> · {t('Review','İncele')}</span>}
                {drafts[m.frame] ? <span className="text-accent"> · {t('Draft','Taslak')}</span> :
                  latestVersions.has(m.frame) && <> · {t('Saved','Kayıtlı')}</>}
              </span>
            </span>
          </button>)}
        </div>
      </nav>
      <div className="board-detail">
        <div className="boundary-nav">
          <button type="button" disabled={!index || pending} aria-label={t('Previous shot','Önceki plan')} onClick={()=>move(index-1)}><CaretLeftIcon/></button>
          <div aria-live="polite">
            <h3 className="text-lg">{markers[index].title[language]}</h3>
            <p className="numbers text-sm text-ink/70" data-board-range>{t('Frames','Kareler')} {start}–{end} · {duration(end-start+1)}</p>
          </div>
          <button type="button" disabled={index===markers.length-1 || pending} aria-label={t('Next shot','Sonraki plan')} onClick={()=>move(index+1)}><CaretRightIcon/></button>
        </div>
        <div className="board-stills" key={start}>
          {([['first',start,t('Start','Başlangıç')],['middle',middle,t('Middle','Orta')],['last',end,t('End','Son')]] as const)
            .map(([slot,frame,label])=><Still key={slot} slot={slot} url={playback} frame={frame} fps={fps}
              label={label} onSeek={n=>onReview(index,n)}/>)}
        </div>
        <button type="button" className="row min-h-11 text-sm font-medium text-accent" data-board-review
          onClick={()=>onReview(index,start)}><ScissorsIcon size={18}/>{t('Review cut boundaries','Kesme noktalarını incele')}</button>
        {archive && <AfterCut key={start} archive={archive} path={path} takes={takes}
          playback={playback} clip={clip} seek={n=>onReview(index,n)}
          next={!pending && nextFlag!==undefined ? ()=>move(nextFlag) : undefined}/>}
        <form onSubmit={e=>{e.preventDefault(); void save()}}>
          <div className="board-version">
            <h3 className="text-lg">{t('Shot brief','Plan notları')}</h3>
            {current && <select data-board-version className="text-sm" aria-label={t('Shot version','Plan sürümü')}
              disabled={pending} value={prior?.version ?? (draft?'draft':latest)} onChange={e=>{
                const n=Number(e.target.value)
                inspect(e.target.value==='draft' || (!draft && n===latest) ? undefined : n)
              }}>
              {draft && <option value="draft">{t('Working draft','Çalışma taslağı')}</option>}
              {records.map(v=><option key={v.version} value={v.version}>{t('Version','Sürüm')} {v.version} · {
                new Date(v.created_at).toLocaleString(language,{dateStyle:'short',timeStyle:'short'})}</option>)}
            </select>}
          </div>
          {prior && <p className="mb-3 text-sm text-accent">{t('Saved version · Read only','Kayıtlı sürüm · Salt okunur')}</p>}
          <div className="board-fields">
            {fields.map(field=><label key={field}>{labels[field]}
              <textarea data-board-field={field} rows={2} maxLength={1000} readOnly={blocked}
                placeholder={field==='intent' ? t('What changes in this shot?', 'Bu planda ne değişiyor?') : undefined}
                value={values[field]} onChange={e=>change({[field]:e.target.value})}/>
            </label>)}
          </div>
          {!!(takes.length || values.take_id || (prior ?? current)?.take_missing) && <div className="my-4">
            <label className="text-sm">{t('Reference take','Referans deneme')}
              <select data-board-take className="mt-1" disabled={blocked} value={values.take_id ?? ''} onChange={e=>{
                const selected=takes.find(c=>c.id===e.target.value)
                change({take_id:selected?.id ?? null,take_key:selected?.take_key ?? null})
              }}>
                <option value="">{t('No reference selected','Referans seçilmedi')}</option>
                {missing && <option value={values.take_id!} disabled>{t('Unavailable','Kullanılamıyor')}</option>}
                {takes.filter(c=>!missing || c.id!==values.take_id).map(c=><option key={c.id} value={c.id}>
                  {[c.provider,c.plan,c.take,c.title[language]].filter(Boolean).join(' · ')}
                </option>)}
              </select>
            </label>
            {(missing || (!take && (prior ?? current)?.take_missing)) && <p className="mt-2 text-sm text-accent" role="status">
              {t('The earlier reference changed or is unavailable.', 'Önceki referans değişti veya kullanılamıyor.')}</p>}
            {take && <div className="board-take mt-3">
              <video key={take.take_key} src={path+take.id+'?take_key='+take.take_key} controls playsInline preload="metadata"
                aria-label={take.title[language]} disableRemotePlayback/>
              <div>
                <p className="font-medium">{take.title[language]}</p>
                <p className="numbers my-2 text-sm text-ink/75">{[take.provider,take.model,durationFor(take,language)].filter(Boolean).join(' · ')}</p>
                {take.provider && <button type="button" className="secondary text-sm" data-board-compare
                  disabled={pending} onClick={()=>onCompare(start,take)}><ColumnsIcon size={18}/>{t('Compare models','Modelleri karşılaştır')}</button>}
              </div>
            </div>}
          </div>}
          {storageError && <p role="alert">{t('Save before leaving. This tab cannot keep the draft.', 'Ayrılmadan önce kaydedin. Sekme taslağı koruyamıyor.')}</p>}
          {error!==undefined && <div role="alert" className="row flex-wrap text-sm">
            {error===409 ? t('The edit, take or shot changed. Refresh to check the current version.',
              'Kurgu, deneme veya plan değişti. Güncel sürümü kontrol edin.') :
              t('Could not save. Check the fields and try again.', 'Kayıt başarısız. Alanları kontrol edip tekrar deneyin.')}
            {!storageError && <button type="button" className="secondary" onClick={reload}>{t('Refresh','Yenile')}</button>}
          </div>}
          {stale && !prior && <div role="alert" className="row mt-3 flex-wrap text-sm">
            {t('A newer version exists. Your draft is still here.', 'Daha yeni bir sürüm var. Taslağınız korundu.')}
            <button type="button" className="secondary" onClick={()=>change({},latest)}>
              {t('Use draft for next version','Sonraki sürüm için taslağı kullan')}</button>
          </div>}
          {!prior && <div className="board-actions">
            <span role="status" className="text-ink/70">{pending ? t('Saving…','Kaydediliyor…') :
              draft ? !storageError && t('Draft in this tab','Sekmedeki taslak') : current ? t('Saved on this Mac','Bu Mac’te kayıtlı') : t('No brief yet','Henüz not yok')}</span>
            {draft && <button type="button" className="secondary" disabled={pending}
              onClick={()=>{if (window.confirm(t('Discard this shot draft?', 'Bu plan taslağı silinsin mi?'))) persist()}}>
              {t('Discard','Vazgeç')}</button>}
            <button className="primary" data-board-save disabled={pending || !draft || stale || !hasContent || missing}>
              <FloppyDiskIcon size={17}/>{t('Save version','Sürümü kaydet')}</button>
          </div>}
        </form>
      </div>
    </div>}
  </section>
}

function durationFor(clip:Clip, language:string) {
  return (clip.frames/clip.fps).toLocaleString(language,{maximumFractionDigits:2})+' '+(language==='en'?'s':'sn')
}
