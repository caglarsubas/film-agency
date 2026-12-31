import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { FilmReelIcon, ColumnsIcon, ListChecksIcon, ArchiveIcon, HardDrivesIcon, CaretLeftIcon, CaretRightIcon, FilmSlateIcon, FilmStripIcon, FolderSimpleIcon, MagnifyingGlassIcon,
  ArrowClockwiseIcon, ChatCircleTextIcon, TrayIcon, WarningCircleIcon, PlayCircleIcon } from '@phosphor-icons/react'
import { session, useResource } from './api'
import { useLanguage } from './language'
import { Loading } from './shared'
import { ArchiveHealth } from './ArchiveHealth'
import { ProjectChecks } from './ProjectChecks'
import { BoundaryReview } from './BoundaryReview'
import { TakeReview } from './TakeReview'
import './library.css'

const Storyboard = lazy(async () => ({default: (await import('./Storyboard')).Storyboard}))
const Comparison = lazy(async () => ({default: (await import('./Comparison')).Comparison}))

type Copy = {en:string; tr:string}
type Group = 'cut' | 'mix' | 'take' | 'extra'
export type Clip = {
  id:string; title:Copy; description:Copy; group:Group; width:number; height:number; fps:number; frames:number
  markers:{frame:number; title:Copy}[]; review_key?:string; take_key?:string
  local_import?:boolean; provider?:string|null; model?:string|null; plan?:string|null; take?:string|null
}
type Work = {
  id:string; title:string; revision:string; stage:'approved'|'review'|'rehearsal'
  summary:Copy; next:Copy; notes:Copy[]; clips:Clip[]
}
export type Production = {
  id:string; title:string; subtitle:string; kind:'film'|'series'|'commercial'
  works:Work[]; has_poster:boolean
}
interface LocalCheck {checked_at:number; receipts:number; verified:number; verified_bytes:number; errors:number}
type ReviewGroup = {number:number; basis:'visual'|'time'|'single'; clips:string[]}
interface Inbox {
  clips:Clip[]; pending:number; linked:number; unavailable:number; check?:LocalCheck
  review_groups?:ReviewGroup[]; review_groups_unavailable?:boolean
}
export interface Catalog {projects:Production[]}
type Refresh = {onCatalog:(catalog:Catalog)=>void}
const prefix = session + '/library/'
const remember = (key:string, value:string) => sessionStorage.setItem(prefix + key, value)
const recall = (key:string) => sessionStorage.getItem(prefix + key)
const time = (seconds:number) => [Math.floor(seconds / 60), Math.floor(seconds % 60)]
  .map(x => String(x).padStart(2,'0')).join(':')
const base = (p:Production,w:Work) => '/api/library/' + p.id + '/' + w.id + '/clips/'

function playbackUrl(url:string, clip:Clip) {
  const params = new URLSearchParams()
  if (clip.review_key) params.set('version',clip.review_key)
  if (clip.take_key) params.set('take_key',clip.take_key)
  return params.size ? url+'?'+params.toString() : url
}

export function Library({children}:{children:React.ReactNode}) {
  const {t} = useLanguage()
  const resource = useResource<Catalog>('/api/library')
  const [refreshed, setRefreshed] = useState<Catalog>()
  const [samples, setSamples] = useState(recall('samples') === '1')
  const change = (show:boolean) => { setSamples(show); remember('samples',show ? '1' : '0') }
  if (!resource.data) return <div className="shell p-7">
    {resource.error && <p className="mb-3">{t('Check the local project catalog.', 'Yerel proje kataloğunu kontrol edin.')}</p>}
    <Loading {...resource}/>
    {resource.error && <div className="screening"><ArchiveHealth/></div>}
  </div>
  if (!resource.data.projects.length) return children
  if (samples) return <>
    <div className="border-b border-silver bg-panel">
      <div className="shell px-4 py-2 sm:px-7">
        <button data-library-back className="row py-1 font-medium text-accent" onClick={()=>change(false)}>
          <CaretLeftIcon/>{t('Back to projects','Projelere dön')}
        </button>
      </div>
    </div>
    {children}
  </>
  return <Projects projects={(refreshed ?? resource.data).projects} onCatalog={setRefreshed} samples={()=>change(true)}/>
}

function Projects({projects, samples, onCatalog}:Catalog & Refresh & {samples:()=>void}) {
  const {t} = useLanguage()
  const inbox = useResource<Inbox>('/api/inbox')
  const [id, setId] = useState(recall('project'))
  const active = projects.find(p=>p.id===id) ?? projects[0]
  const selected = id === '#inbox'
  const checking = id === '#archive'
  const select = (value:string) => { setId(value); remember('project',value) }
  const kinds = {film:t('Introductory film','Tanıtım filmi'),commercial:t('Commercial','Reklam'),series:t('Series','Dizi')}
  return <div className="shell library">
    <aside aria-label={t('Local projects','Yerel projeler')} className="projects">
      <div className="row mb-4 justify-between">
        <h2>{t('Projects','Projeler')}</h2><span className="numbers text-ink/60">{projects.length}</span>
      </div>
      <div className="project-list">
        {projects.map(p=><button key={p.id} data-library-project={p.id} onClick={()=>select(p.id)}
          className="project-choice" aria-pressed={!selected&&!checking&&p.id===active.id}>
          {p.has_poster ? <img src={'/api/library/'+p.id+'/poster'} alt=""/> :
            <video muted playsInline preload="metadata" aria-hidden="true"
              src={base(p,p.works[0])+p.works[0].clips[0].id+'#t=3'}/>}
          <span className="min-w-0">
            <span className="block font-medium">{p.title}</span>
            <span className="mt-0.5 block text-sm text-ink/70">{kinds[p.kind]}</span>
          </span>
        </button>)}
      </div>
      <div className="library-tools">
        <a className="row py-2 hover:text-accent" href="#archived-takes">
          <FilmStripIcon size={20}/>{t('Archived takes','Arşiv denemeleri')}
        </a>
        <a className="row py-2 hover:text-accent" href="#collected">
          <FilmReelIcon size={20}/>{t('Collected videos','Toplanan videolar')}
        </a>
        <a className="row py-2 hover:text-accent" href="#repairs">
          <ChatCircleTextIcon size={20}/>{t('Feedback & fixes','Geri bildirim ve düzeltmeler')}
        </a>
        <button className="row py-2 aria-pressed:text-accent" aria-pressed={selected} onClick={()=>select('#inbox')}>
          <TrayIcon size={20}/>{t('Draft inbox','Taslak kutusu')}
          {inbox.data && <span className="numbers ml-auto text-sm">{inbox.data.pending}</span>}
        </button>
        <button data-archive-open className="row py-2 aria-pressed:text-accent" aria-pressed={checking} onClick={()=>select('#archive')}>
          <HardDrivesIcon size={20}/>{t('Archive health','Arşiv durumu')}
        </button>
        <a className="row py-2 hover:text-accent" href="#pilot-videos">
          <ColumnsIcon size={20}/>{t('Pilot videos','Pilot videoları')}
        </a>
        <a className="row py-2 hover:text-accent" href="#work=demo-D01-S04">
          <ListChecksIcon size={20}/>{t('Pilot submission','Pilot başvurusu')}
        </a>
        <button data-library-samples className="row py-2 text-ink/75 hover:text-ink" onClick={samples}>
          <FilmSlateIcon size={20}/>{t('Sample workspace','Örnek alan')}
        </button>
      </div>
      <div className="mt-6 hidden border-t border-silver/65 pt-5 text-sm leading-6 text-ink/70 lg:block">
        <div className="row mb-2 font-medium text-ink"><ArchiveIcon size={18}/>{t('Local archive','Yerel arşiv')}</div>
        {t('Read-only playback. Review decisions stay with their original versions.',
        'Salt okunur izleme. İnceleme kararları kendi sürümlerine aittir.')}
      </div>
    </aside>
    <main className="screening">
      {checking ? <ArchiveHealth/> : selected ? <Incoming resource={inbox}/> : <Project key={active.id} project={active} onCatalog={onCatalog} kind={kinds[active.kind]}/>}
    </main>
  </div>
}

function ArchiveCheck({data}:{data:Inbox}) {
  const {t,language} = useLanguage()
  const {check, linked, pending, unavailable} = data
  const total = linked + pending + unavailable
  const stale = check && Date.now() / 1000 - check.checked_at > 25 * 3600
  const changed = check && (total !== check.receipts || check.verified !== total)
  const warning = !!(stale || changed || unavailable || check?.errors)
  const stamp = check && new Date(check.checked_at * 1000)
  return <section data-archive-check className="my-5 border-y border-silver/70 py-4 text-sm">
    <div className="row mb-3 flex-wrap gap-x-6 gap-y-2">
      <strong className="row font-medium"><ArchiveIcon size={18}/>
        {t('Local MP4 files','Yerel MP4 dosyaları')}
      </strong>
      <span className="numbers">{t('Linked','Bağlı')} · {linked}</span>
      <span className="numbers">{t('Unassigned','Eşleşmemiş')} · {pending}</span>
      <span className="numbers">{t('Unavailable','Erişilemiyor')} · {unavailable}</span>
    </div>
    {check && stamp ? <div className="row flex-wrap gap-x-5 gap-y-1 text-ink/80">
      <span>{t('Last local check','Son yerel kontrol')} · <time dateTime={stamp.toISOString()}>
        {stamp.toLocaleString(language,{dateStyle:'medium',timeStyle:'short'})}
      </time></span>
      <span className="numbers">SHA-256 · {check.verified} / {check.receipts} · {
        new Intl.NumberFormat(language,{maximumFractionDigits:1}).format(check.verified_bytes / 1_000_000)
      } MB</span>
      {!!check.errors && <span>{t('Check errors','Kontrol hataları')} · {check.errors}</span>}
    </div> : <p>{t('No local verification report yet.','Henüz yerel doğrulama raporu yok.')}</p>}
    {warning && <p role="status" className="row mt-2 text-accent"><WarningCircleIcon size={18}/>
      {stale && !changed && !unavailable && !check?.errors
        ? t('The last check is more than 25 hours old.', 'Son kontrolün üzerinden 25 saatten fazla geçti.')
        : t('Check the archive again. Counts changed or an error was reported.', 'Arşivi yeniden kontrol edin. Sayılar değişti veya bir hata bildirildi.')}
    </p>}
    <p className="mt-2 leading-5 text-ink/70">{t(
      'Playback reads local files. A database backup does not include the videos.',
      'Videolar yerel diskten oynatılır. Veritabanı yedeği video dosyalarını içermez.')}</p>
  </section>
}

function Incoming({resource}:{resource:ReturnType<typeof useResource<Inbox>>}) {
  const {t} = useLanguage()
  const data = resource.data
  return <>
    <div className="row flex-wrap justify-between">
      <h1>{t('Draft inbox','Taslak kutusu')}</h1>
      <button className="secondary" onClick={resource.reload}><ArrowClockwiseIcon/>{t('Refresh','Yenile')}</button>
    </div>
    {!data ? <div className="pt-6"><Loading {...resource}/></div> : <>
      <p className="my-4 text-ink/75">
        {t('Higgsfield video drafts on this Mac. Unassigned clips stay here until the project and scene are verified.',
          'Bu Mac’teki Higgsfield video taslakları. Proje ve sahne doğrulanana kadar eşleşmeyen klipler burada kalır.')}
      </p>
      <ArchiveCheck data={data}/>
      {data.review_groups_unavailable && <p role="status" className="my-3 text-accent">
        {t('Review groups unavailable. All unassigned drafts are still listed.',
          'İnceleme gruplarına erişilemiyor. Tüm eşleşmemiş taslaklar listeleniyor.')}
      </p>}
      {data.clips.length ? <DraftGroups data={data}/> :
        <p>{t('No unassigned clips.','Eşleşmemiş klip yok.')}</p>}
    </>}
  </>
}

function DraftGroups({data}:{data:Inbox}) {
  const {t} = useLanguage()
  const [selected, choose] = useState('all')
  const [filter, setFilter] = useState<ReviewGroup['basis']>()
  const path = '/api/inbox/clips/'
  if (!data.review_groups) return <Viewer clips={data.clips} path={path}/>
  const names = {visual:t('Similar frames','Benzer kareler'), time:t('Close in time','Yakın zamanlı'),
    single:t('Individual review','Tekil inceleme')}
  const reasons = {
    visual:t('Three sampled frames have similar colors and layout. Check the action in each draft.',
      'Üç örnek karede renk ve yerleşim benzer. Her taslaktaki hareketi kontrol edin.'),
    time:t('Same aspect ratio, created within ten minutes. The footage may be unrelated.',
      'Kadraj oranı aynı, oluşturma zamanları en fazla on dakika aralıklı. Görüntüler ilgisiz olabilir.'),
    single:t('Review this clip on its own.', 'Bu klibi tek başına inceleyin.')}
  const lookup = new Map(data.clips.map(c=>[c.id,c]))
  const groups = data.review_groups
  const options = groups.filter(g=>!filter || g.basis===filter).map(g=>({
    key:String(g.number), label:g.number+' · '+names[g.basis], reason:reasons[g.basis],
    clips:g.clips.map(id=>lookup.get(id)!)
  }))
  const known = new Set(data.review_groups.flatMap(g=>g.clips))
  const remaining = data.clips.filter(c=>!known.has(c.id))
  if (!filter && remaining.length) options.push({key:'new', label:t('Not grouped yet','Henüz gruplandırılmadı'),
    reason:t('These drafts are outside the current review groups.', 'Bu taslaklar mevcut inceleme gruplarında yok.'),
    clips:remaining})
  const select = (key:string) => {
    if (key==='all') setFilter(undefined)
    choose(key)
  }
  const index = options.findIndex(g=>g.key===selected)
  const active = options[index]
  return <>
    <section className="draft-groups" aria-label={t('Review groups','İnceleme grupları')}>
      <div className="row flex-wrap justify-between gap-y-1">
        <label htmlFor="review-group" className="text-lg">{t('Review groups','İnceleme grupları')}</label>
        <span className="numbers text-sm text-ink/70">{data.review_groups.length} {t('groups','grup')} · {known.size} {t('drafts','taslak')}</span>
      </div>
      <div className="reel-filters mt-2">
        <button type="button" aria-pressed={!filter} onClick={()=>select('all')}>{t('All','Tümü')}</button>
        {(['visual','time','single'] as const).map(basis=>{
          const subset = groups.filter(g=>g.basis===basis)
          return subset.length>0 && <button key={basis} type="button" data-group-basis={basis} aria-pressed={filter===basis}
            onClick={()=>{setFilter(basis); choose(String(subset[0].number))}}>
            {names[basis]} · {subset.length}
          </button>
        })}
      </div>
      <div className="row my-2">
        <button type="button" className="secondary size-11 shrink-0 p-0" data-review-prev
          aria-label={t('Previous group','Önceki grup')} disabled={index<0 || (!!filter && index===0)}
          onClick={()=>select(options[index-1]?.key ?? 'all')}><CaretLeftIcon/></button>
        <select id="review-group" data-review-group value={active?.key ?? 'all'} onChange={e=>select(e.target.value)}>
          <option value="all">{t('All drafts','Tüm taslaklar')} ({data.clips.length})</option>
          {options.map(g=><option key={g.key} value={g.key}>{g.label} ({g.clips.length})</option>)}
        </select>
        <button type="button" className="secondary size-11 shrink-0 p-0" data-review-next
          aria-label={t('Next group','Sonraki grup')} disabled={index>=options.length-1}
          onClick={()=>choose(options[index+1].key)}><CaretRightIcon/></button>
      </div>
      <p aria-live="polite" className="text-sm text-ink/75">{active?.reason ??
        t('Browse by visual similarity or creation time. Choosing a group leaves projects unchanged.',
          'Görüntü benzerliğine veya oluşturma zamanına göre inceleyin. Grup seçimi projeleri değiştirmez.')}</p>
    </section>
    <Viewer key={active?.key ?? 'all'} clips={active?.clips ?? data.clips} path={path}
      previews={!!active && active.key!=='new'}/>
  </>
}

type Cue = {key:string; index:number; frame:number}
const shotKey = (clip:Clip) => 'shot/'+clip.review_key

function Project({project:p,kind,onCatalog}:Refresh & {project:Production;kind:string}) {
  const {t, language} = useLanguage()
  const [id,setId] = useState(recall(p.id))
  const work = p.works.find(w=>w.id===id) ?? p.works[0]
  const path = base(p,work)
  const [view, change] = useState(recall(p.id+'/view'))
  const [cue, setCue] = useState<Cue>()
  const [fromShot, compareShot] = useState<{take:string; scope:string}>()
  const [sourceId, source] = useState(recall(path))
  const edits = work.clips.filter(c=>c.review_key)
  const edit = edits.find(c=>c.id===sourceId) ?? edits[0]
  const compare = view==='compare' || !!fromShot
  const board = view==='board' && !!edit
  const show = (next:'compare'|'view'|'board'|'checks') => {
    setCue(undefined)
    compareShot(undefined)
    remember(p.id+'/view',next)
    change(next)
  }
  const selectEdit = (clipId:string) => {remember(path,clipId); source(clipId)}
  const openBoard = () => {
    selectEdit(edits.find(c=>c.id===recall(path))?.id ?? edit.id)
    show('board')
  }
  const review = (index:number,frame:number) => {
    selectEdit(edit.id)
    show('view')
    setCue({key:edit.review_key!,index,frame})
  }
  if (view==='checks') return <ProjectChecks project={p} back={()=>show('view')} open={(selected,clip)=>{
    setId(selected.id)
    remember(p.id,selected.id)
    remember(base(p,selected),clip.id)
    source(clip.id)
    show('board')
  }}/>
  const stages = {approved:t('Approved version on file','Onaylı sürüm mevcut'),
    review:t('Under review','İncelemede'), rehearsal:t('Rehearsal','Prova')}
  return <>
    <div className="project-heading">
      <div>
        <div className="row mb-2 text-sm text-ink/70">
          <span className="h-0.5 w-6 bg-brass"/>{p.title}<span className="text-ink/40">/</span>{kind}
        </div>
        <h1>{work.title}</h1>
      </div>
      <div className="row flex-wrap gap-x-5 text-sm">
        <span><span className="numbers mr-2 text-ink/70">{work.revision}</span>
          <span className="font-medium text-accent">{stages[work.stage]}</span></span>
        {!compare && <button type="button" data-project-checks-open className="secondary" onClick={()=>show('checks')}>
          <ListChecksIcon size={18}/>{t('Project checks','Proje kontrolleri')}
        </button>}
        {compare
          ? <button data-compare-close className="secondary" onClick={()=>show(fromShot ? 'board':'view')}>
              <CaretLeftIcon size={17}/>{fromShot ? t('Back to storyboard','Çekim panosuna dön') : t('Back to media','Medyaya dön')}
            </button>
          : board ? <button data-storyboard-close className="secondary" onClick={()=>show('view')}>
              <CaretLeftIcon size={17}/>{t('Back to media','Medyaya dön')}
            </button> : <>
              {edit && <button data-storyboard-open className="secondary" onClick={openBoard}>
                <FilmStripIcon size={18}/>{t('Storyboard','Çekim panosu')}
              </button>}
              <button data-compare-open className="primary" onClick={()=>show('compare')}>
                <ColumnsIcon size={18}/>{t('Compare models','Modelleri karşılaştır')}
              </button>
            </>}
      </div>
    </div>
    {p.works.length > 1 && <div className="row mb-5 flex-wrap">
      {p.works.map(w=><button data-library-work={w.id} key={w.id} aria-pressed={work.id===w.id}
        onClick={()=>{
          setId(w.id); remember(p.id,w.id); source(recall(base(p,w)))
          setCue(undefined); compareShot(undefined)
        }} className="secondary text-sm aria-pressed:border-accent aria-pressed:text-accent">
        {w.id.toUpperCase()} · {w.title}
      </button>)}
    </div>}
    {compare ?
      <Suspense fallback={<p role="status">{t('Loading comparison…','Karşılaştırma açılıyor…')}</p>}>
        <Comparison key={work.id} onCatalog={onCatalog} projectId={p.id} workId={work.id} revision={work.revision}
          clips={work.clips} initialClip={fromShot?.take ?? recall(path) ?? undefined} shotScope={fromShot?.scope}/>
      </Suspense>
    : board ?
      <Suspense fallback={<p role="status">{t('Loading storyboard…','Çekim panosu açılıyor…')}</p>}>
        <Storyboard key={edit.review_key} clip={edit} edits={edits} clips={work.clips} path={path}
          playback={playbackUrl(path+edit.id,edit)} onEdit={selectEdit} onReview={review}
          initialFrame={Number(recall(shotKey(edit)))} onFrame={frame=>remember(shotKey(edit),String(frame))}
          onCompare={(frame,take)=>compareShot({take:take.id,scope:edit.review_key+'/'+frame+'/'+take.take_key})}/>
      </Suspense>
    : <>
    <Viewer key={work.id} clips={work.clips} path={path} cue={cue} poster={p.has_poster?'/api/library/'+p.id+'/poster':undefined}/>
    <section className="project-notes">
      <div><h2>{t('Project history','Proje geçmişi')}</h2>
        <p>{work.summary[language]}</p>
        {work.notes.length>0 && <details className="mt-4">
          <summary className="font-medium text-accent">{t('Review notes','İnceleme notları')} ({work.notes.length})</summary>
          <ul className="ml-5 mt-3 list-disc space-y-2 text-ink/80">
            {work.notes.map((note,i)=><li key={i}>{note[language]}</li>)}
          </ul>
        </details>}
      </div>
      <div><h2>{t('Next review','Sıradaki inceleme')}</h2><p>{work.next[language]}</p>
        <a className="row mt-2 min-h-11 font-medium text-accent hover:underline" href={'#repairs/'+p.id+'/'+work.id}>
          <ChatCircleTextIcon size={19}/>{t('Review fixes for this scene','Bu sahnenin düzeltmelerini incele')}
        </a>
      </div>
    </section>
    </>}
  </>
}

export function Viewer({clips,path,poster,previews,cue,selectionKey=path}:{selectionKey?:string; cue?:Cue; clips:Clip[]; path:string; poster?:string; previews?:boolean}) {
  const {t, language} = useLanguage()
  const [id,setId] = useState(recall(selectionKey))
  const clip = clips.find(c=>c.id===id) ?? clips[0]
  const [group,filter] = useState<Group|''>('')
  const [query,search] = useState('')
  const list = useRef<HTMLDivElement>(null)
  const labels = {cut:t('Edits','Kurgular'),take:t('Takes','Denemeler'),mix:t('Sound','Ses'),extra:t('Extras','Ekler')}
  const groups = Array.from(new Set(clips.map(c=>c.group)))
  const matches = clips.filter(c=>(!group||c.group===group) &&
    [c.title[language],c.description[language],c.provider,c.model,c.plan,c.take].join(' ').toLocaleLowerCase(language).includes(query.toLocaleLowerCase(language).trim()))
  useEffect(()=>{
    const focus = list.current?.querySelector<HTMLElement>('[aria-pressed=true]')
    if (list.current) list.current.scrollTop = focus?.offsetTop ?? 0
  },[group,query])
  return <div className="viewer">
    <Player key={clip.take_key ?? clip.review_key ?? clip.id} clip={clip} cue={cue && cue.key===clip.review_key ? cue : undefined} url={path+clip.id} poster={clip===clips[0]?poster:undefined}/>
    <section className="reels">
      <div className="row justify-between">
        <h2>{t('Media','Medya')}</h2>
        <span aria-live="polite" className="numbers text-sm text-ink/65">{matches.length} / {clips.length}</span>
      </div>
      <div className="relative my-3">
        <MagnifyingGlassIcon className="absolute left-3 top-3 text-ink/70" size={18}/>
        <input type="search" value={query} onChange={e=>search(e.target.value)}
          className="h-[42px] pl-10 text-[15px]" aria-label={t('Search media','Medya ara')}
          placeholder={t('Search versions and takes','Sürüm ve deneme ara')}/>
      </div>
      {groups.length>1 && <div className="reel-filters">
        {(['',...groups] as const).map(g=><button key={g} aria-pressed={group===g}
          onClick={()=>filter(g)}>{g ? labels[g] : t('All','Tümü')}</button>)}
      </div>}
      <div className="reel-list" ref={list} data-previews={previews}>
        {matches.map((item)=><button key={item.id} data-library-clip={item.id}
          aria-pressed={item.id===clip.id} onClick={()=>{setId(item.id);remember(selectionKey,item.id)}}>
          {previews ? <video src={path+item.id+'#t=0.1'} muted preload="metadata" playsInline
            aria-hidden="true" disablePictureInPicture disableRemotePlayback/> :
            item.id===clip.id ? <PlayCircleIcon weight="fill" size={21}/> : <FolderSimpleIcon size={19}/>}
          <span>{item.title[language]}</span>
          <span className="numbers text-xs text-ink/65">{time(item.frames/item.fps)}</span>
        </button>)}
        {!matches.length && <p className="py-5 text-sm">{t('No matches. Change the filter or search.','Sonuç yok. Filtreyi veya aramayı değiştir.')}</p>}
      </div>
    </section>
  </div>
}

function Player({clip, url, poster, cue}:{cue?:Cue; clip:Clip; url:string; poster?:string}) {
  const {t,language} = useLanguage()
  const video = useRef<HTMLVideoElement>(null)
  const [frame,setFrame] = useState(0)
  const [review,setReview] = useState<number|undefined>(cue?.index)
  const [failure,fail] = useState(false)
  const [ready,loaded] = useState(false)
  const seek = (n:number) => {
    const v=video.current
    if (!v || !ready) return
    v.pause()
    const target = Math.max(0,Math.min(n,clip.frames-1))
    v.currentTime = (target + 0.1) / clip.fps
    setFrame(target)
  }
  const update = () => {
    const v=video.current
    if (v && !v.seeking) setFrame(Math.min(clip.frames-1,Math.floor(v.currentTime*clip.fps)))
  }
  const marker = clip.markers.filter(m=>m.frame<=frame).at(-1)
  const chooseShot = (index:number) => {
    if (!clip.markers[index]) return
    seek(clip.markers[index].frame)
    if (clip.review_key) remember(shotKey(clip),String(clip.markers[index].frame))
    if (review !== undefined) setReview(index)
  }
  const toggleReview = () => {
    if (review !== undefined) return setReview(undefined)
    const v=video.current
    if (!v || !clip.markers.length) return
    v.pause()
    const at = Math.floor(v.currentTime * clip.fps)
    const index = clip.markers.filter(m=>m.frame<=at).length - 1
    if (index < 0) seek(clip.markers[0].frame)
    if (clip.review_key) remember(shotKey(clip),String(clip.markers[Math.max(0,index)].frame))
    setReview(Math.max(0,index))
  }
  return <section className="min-w-0">
    <div className="projection">
      <video ref={video} data-screening controls playsInline preload="metadata" src={playbackUrl(url,clip)} poster={poster}
        aria-label={clip.title[language]} onTimeUpdate={update} onSeeked={update} onLoadedMetadata={e=>{
          if (cue && !ready) {
            e.currentTarget.currentTime = (cue.frame + .1) / clip.fps
            setFrame(cue.frame)
          }
          loaded(true)
        }}
        onError={()=>fail(true)} disableRemotePlayback/>
      {failure && <div role="alert" className="absolute inset-0 grid place-content-center gap-3 bg-black/90 px-8 text-center text-ivory">
        <WarningCircleIcon className="mx-auto" size={28}/>
        {t('Cannot open this copy. Check the local file and browser codec.','Bu kopya açılamadı. Yerel dosyayı ve tarayıcının biçim desteğini kontrol edin.')}
      </div>}
    </div>
    <div className="transport">
      <div className="row gap-1">
        <button aria-label={t('Previous frame','Önceki kare')} disabled={!ready||frame===0} onClick={()=>seek(frame-1)}><CaretLeftIcon/></button>
        <span className="numbers">{t('Frame','Kare')} {frame} / {clip.frames-1}</span>
        <button aria-label={t('Next frame','Sonraki kare')} disabled={!ready||frame===clip.frames-1} onClick={()=>seek(frame+1)}><CaretRightIcon/></button>
      </div>
      <span className="numbers">{clip.width} × {clip.height} · {Number(clip.fps.toFixed(3))} fps</span>
    </div>
    <h2 className="mt-4">{clip.title[language]}</h2>
    {clip.provider && <div className="mt-1 text-sm text-accent">
      <span className="capitalize">{clip.provider}</span>{clip.model && <> · {clip.model}</>}
    </div>}
    <p className="mt-1 text-[15px] leading-6 text-ink/75">{clip.description[language]}</p>
    {clip.group==='take' && clip.take_key && <TakeReview path={url+'/take-review?take_key='+clip.take_key}
      playback={playbackUrl(url,clip)} fps={clip.fps} seek={seek}/>}
    {!!clip.markers.length && <div className="mt-4">
      <label htmlFor="markers" className="mb-1.5 text-sm">{t('Jump to a shot','Plana git')} · {clip.markers.length}</label>
      <select id="markers" className="text-[15px]" disabled={!ready||failure}
        value={review !== undefined ? clip.markers[review].frame : marker?.frame??''}
        onChange={e=>chooseShot(clip.markers.findIndex(m=>m.frame===Number(e.target.value)))}>
        {!marker && <option value="" disabled>{t('Choose a marker','İşaret seç')}</option>}
        {clip.markers.map(m=><option key={m.frame} value={m.frame}>{time(m.frame/clip.fps)} · {m.title[language]}</option>)}
      </select>
      <button type="button" className="row mt-1 py-2 text-sm font-medium text-accent" data-boundary-open
        disabled={review === undefined && (!ready||failure)} aria-expanded={review !== undefined} onClick={toggleReview}>
        <ColumnsIcon size={18}/>{review === undefined
          ? t('Review cut boundaries','Kesme noktalarını incele') : t('Close review','İncelemeyi kapat')}
      </button>
      {review !== undefined && <BoundaryReview clip={clip} url={playbackUrl(url,clip)} clipPath={url} index={review} onShot={chooseShot} onSeek={seek}/>}
    </div>}
  </section>
}
