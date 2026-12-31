import { useEffect, useRef, useState } from 'react'
import { ArrowClockwiseIcon, ArrowRightIcon, CaretDownIcon, CopySimpleIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { api, useResource } from './api'
import { useLanguage } from './language'
import { Loading } from './shared'
import { names, providers, type Provider } from './comparisonLabels'
import { Screen } from './ComparePlayback'
import { PilotVideosTransport } from './PilotVideosTransport'

type ResultLink = {source:'offline_result'; prompt_sha256:string; request_sha256:string}
type Media = {key:string; width:number; height:number; fps:number; frames:number; link?:ResultLink}
type Slot = {
  provider:Provider; model:string; take:string
  state:'empty'|'pending'|'ready'|'invalid'|'unavailable'; media:Media|null
}
type Report = {
  version:1; pilot_id:string; allowed:false
  work:string; plan:string; revision:string; seconds:number; height:number; aspect:string
  submission:'available'|'unavailable'; items:Slot[]
} & ({view:'videos'} | {view:'rehearsal'; synthetic:true; network:false; submissions:0})
const endpoints = {videos:'/api/pilot/videos', rehearsal:'/api/pilot/rehearsal'}
const models = {higgsfield:'Seedance 2.5', brioi:'HappyWan', loopling:'Kling 4.5'}
const key = (s:string) => typeof s === 'string' && /^[0-9a-f]{64}$/.test(s)

// Only construct playback URLs for the three fixed slots. Never accept a URL in a reply.
function valid(r:Report, rehearsal:boolean) {
  if (rehearsal ? r.view !== 'rehearsal' || r.synthetic !== true || r.network !== false ||
      r.submissions !== 0 || r.submission !== 'available' :
      r.view !== 'videos' || 'synthetic' in r || 'network' in r || 'submissions' in r) return false
  if (r.version !== 1 || r.allowed !== false || !key(r.pilot_id) ||
      r.work !== 'demo-D01-S04' || r.plan !== 'PILOT480' || r.revision !== 'v2' ||
      r.seconds !== 5 || r.height !== 480 || r.aspect !== '16:9' ||
      !['available', 'unavailable'].includes(r.submission) ||
      !Array.isArray(r.items) || r.items.length !== providers.length) return false
  const keys = new Set<string>()
  const unavailable = r.submission === 'unavailable' || r.items.some(s => s?.state === 'unavailable')
  return r.items.every((slot,i) => {
    if (slot?.provider !== providers[i] || slot.model !== models[slot.provider] || slot.take !== 'T0'+(i+1) ||
        (unavailable && slot.state !== 'unavailable')) return false
    const m = slot.media
    if (rehearsal && (slot.state !== 'ready' || !m?.link)) return false
    if (slot.state !== 'ready') return ['empty','pending','invalid','unavailable'].includes(slot.state) && m === null
    if (!m || typeof m !== 'object' || !key(m.key) || keys.has(m.key)) return false
    keys.add(m.key)
    if ('link' in m) {
      const link = m.link
      if (!link || link.source !== 'offline_result' || Object.keys(link).length !== 3 ||
          !key(link.prompt_sha256) || !key(link.request_sha256)) return false
    }
    return m.height === 480 && Number.isInteger(m.width) && m.width >= 848 && m.width <= 860 &&
      Number.isInteger(m.frames) && Number.isFinite(m.fps) && m.fps >= 1 && m.fps <= 240 &&
      Math.abs(m.frames - 5*m.fps) <= Math.min(1, .05*m.fps)
  })
}

function PilotError({message, retry}:{message:string; retry:()=>void}) {
  const {t} = useLanguage()
  return <div className="my-6 space-y-4">
    <p className="row" role="alert"><WarningCircleIcon className="shrink-0" size={20}/>{message}</p>
    <button className="secondary" onClick={retry}>{t('Try again', 'Yeniden dene')}</button>
  </div>
}

export default function PilotVideos({rehearsal = false}:{rehearsal?:boolean}) {
  const {t} = useLanguage()
  const resource = useResource<Report>(rehearsal ? endpoints.rehearsal : endpoints.videos)
  const data = resource.data
  return <>
    {rehearsal && <div data-pilot-rehearsal className="flex flex-wrap items-center justify-between gap-3 border-y border-accent py-3 text-accent">
      <p className="font-medium">{t('Synthetic test clips · No provider submissions','Sentetik test klipleri · Sağlayıcılara istek gönderilmedi')}</p>
      <a className="row underline underline-offset-4" href="#pilot-videos">{t('Back to pilot videos','Pilot videolarına dön')}<ArrowRightIcon/></a>
    </div>}
    {rehearsal && resource.error ?
      <PilotError message={t('Offline rehearsal unavailable. Check the local test clips.',
        'Çevrimdışı prova açılamadı. Yerel test kliplerini kontrol edin.')} retry={resource.reload}/> :
      !data ? <Loading {...resource}/> : !valid(data, rehearsal) ?
      <PilotError message={t('Could not verify the pilot video list.', 'Pilot video listesi doğrulanamadı.')} retry={resource.reload}/> :
      data.items.some(s => s.media?.link) ? <LinkedGallery data={data} refresh={resource.reload}/> :
      <Gallery data={data} refresh={resource.reload}/>}
  </>
}

type GalleryProps = {data:Report; refresh:()=>void}
type Draft = {
  view:string; version:number; pilot_id:string; prompt:string; seconds:number; height:number; aspect:string
  synthetic:boolean; allowed:boolean; network:boolean; max_live_spend_usd:string; submissions:number
  variants:Array<{provider:Provider; model:string; take:number; allowed:boolean; request_sha256:string;
    model_id:string; request:{provider:Provider; model:string; payload:Record<string, unknown>}}>
}

function canonical(value:unknown) {
  return JSON.stringify(value, (_, v) => v && typeof v === 'object' && !Array.isArray(v)
    ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v)
}

async function sha256(text:string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(bytes), v => v.toString(16).padStart(2,'0')).join('')
}

// Compare independent reads before exposing a player or prompt. The prompt hash
// covers raw UTF-8, whereas the pilot and request hashes cover canonical JSON.
async function resultPrompt(data:Report, signal:AbortSignal) {
  const {pilot_id, ...draft} = await api<Draft>('/api/routes?view=draft', {signal})
  if (pilot_id !== data.pilot_id || draft.view !== 'draft' || draft.version !== 1 ||
      draft.synthetic !== true || draft.allowed !== false || draft.network !== false ||
      draft.max_live_spend_usd !== '0' || draft.submissions !== 0 || draft.seconds !== data.seconds ||
      draft.height !== data.height || draft.aspect !== data.aspect || !Array.isArray(draft.variants) ||
      draft.variants.length !== data.items.length || typeof draft.prompt !== 'string' ||
      !draft.prompt.trim() || draft.prompt.length > 40000 || /[\u0000\ud800-\udfff]|:\/\/|\b(?:file|data|https?):/iu.test(draft.prompt) ||
      await sha256(canonical(draft)) !== pilot_id) return null
  const promptHash = await sha256(draft.prompt)
  for (const [i, slot] of data.items.entries()) {
    const link = slot.media?.link
    if (!link) continue
    const variant = draft.variants[i]
    const request = variant.request
    const params = (slot.provider === 'higgsfield' ? request.payload.params : request.payload) as Record<string,unknown>
    if (variant.provider !== slot.provider || variant.model !== slot.model || variant.take !== i+1 ||
        variant.allowed !== false || request.provider !== slot.provider || request.model !== slot.model ||
        params.prompt !== draft.prompt || params.model !== variant.model_id ||
        promptHash !== link.prompt_sha256 || variant.request_sha256 !== link.request_sha256 ||
        await sha256(canonical(request)) !== link.request_sha256) return null
  }
  return draft.prompt
}

function LinkedGallery({data, refresh}:GalleryProps) {
  const {t} = useLanguage()
  const [checked, setChecked] = useState<{report:Report; prompt:string|null}>()
  useEffect(() => {
    const controller = new AbortController()
    resultPrompt(data, controller.signal).catch(() => null).then(prompt => {
      if (!controller.signal.aborted) setChecked({report:data, prompt})
    })
    return () => controller.abort()
  }, [data])
  if (checked?.report !== data) return <Loading reload={refresh}/>
  if (!checked.prompt) return <PilotError message={t('Could not match these videos to the pilot request.',
    'Videolar pilot çekim isteğiyle eşleştirilemedi.')} retry={refresh}/>
  return <Gallery data={data} refresh={refresh} prompt={checked.prompt}/>
}

function Gallery({data, refresh, prompt}:GalleryProps & {prompt?:string}) {
  const {t} = useLanguage()
  const columns = useRef<HTMLDivElement>(null)
  const rehearsal = data.view === 'rehearsal'
  const rates = data.items.flatMap(s => s.media ? [s.media.fps] : [])
  const count = rates.length
  const empty = data.items.filter(s => s.state === 'empty')
  const hasInvalid = data.items.some(s => s.state === 'invalid')
  const missing = data.items.some(s => s.state === 'unavailable')
  return <article data-pilot-videos className="cmp">
    <div className="mt-6 flex flex-wrap items-end justify-between gap-4 border-b border-silver pb-5">
      <div>
        <p className="numbers text-sm text-ink/75">{t('Waiting at the pier','İskelede bekleyiş')} · {data.plan} · {data.revision}</p>
        <h1 className="mt-2 font-display text-[clamp(2.6rem,5vw,4.2rem)] leading-none">{rehearsal ?
          t('Offline rehearsal','Çevrimdışı prova') : t('Pilot videos','Pilot videoları')}</h1>
      </div>
      <div className="row flex-wrap gap-5">
        {!rehearsal && <a className="row font-medium text-accent hover:underline" href="#pilot-rehearsal">
          {t('Offline rehearsal','Çevrimdışı prova')}<ArrowRightIcon/>
        </a>}
        <span className="numbers text-sm">{data.seconds} {t('s','sn')} · {data.height}p · {data.aspect}</span>
        <button className="secondary" onClick={refresh} data-pilot-refresh>
          <ArrowClockwiseIcon size={18}/>{t('Check local files','Yerel dosyaları kontrol et')}
        </button>
      </div>
    </div>
    <div className="row my-4 min-h-11 flex-wrap justify-between gap-x-5">
      <p className="numbers text-sm" role="status">{count} / 3 {rehearsal ? t('test clips','test klibi') : t('local videos','yerel video')}</p>
      {count > 1 ? <p className="note text-sm">
        {t('Frame step','Kare adımı')} · {Number(Math.max(...rates).toFixed(3))} fps
      </p> :
        <a className="row font-medium text-accent hover:underline" href="#archived-takes">
          {t('Watch archived takes','Arşiv denemelerini izle')}<ArrowRightIcon/>
        </a>}
    </div>
    <div className="pilot-deck">
      {count > 1 && <PilotVideosTransport columns={columns} fps={Math.max(...rates)} refresh={refresh}/>}
      <div className="cmp-columns" ref={columns}>
        {data.items.map(slot => <VideoSlot key={slot.provider} slot={slot} endpoint={endpoints[data.view]}/>)}
      </div>
    </div>
    {prompt && <section className="mt-6 max-w-[82ch] space-y-2 border-l-2 border-accent pl-4">
      <h2>{t('Matched prompt','Eşleşen istem')} · {data.work} · {data.plan} · {data.revision}</h2>
      <p lang="en" data-result-prompt>{prompt}</p>
      <p className="note text-sm">{t('Only videos marked “Matched offline” share this request text.',
        'Bu istem yalnızca “Çevrimdışı eşleşti” etiketli videolar için doğrulandı.')}</p>
    </section>}
    {rehearsal ?
      <p className="note mt-6 border-t border-silver py-5">{t(
        'Use these local patterns to check timing and provider labels. They do not show model quality.',
        'Zamanlamayı ve sağlayıcı etiketlerini bu yerel test desenleriyle kontrol edin. Desenler model kalitesini göstermez.')}</p> :
      <div className="mt-6 space-y-2 border-t border-silver py-5">
      {data.submission === 'unavailable' ?
        <p role="alert">{t('The verified submission is unavailable on this Mac.', 'Bu Mac’te doğrulanmış başvuru bulunamadı.')}</p> :
        <p>{t('The submission is awaiting human review. Production stays locked.',
          'Başvuru insan incelemesini bekliyor. Üretim kapalı.')}</p>}
      {missing && data.submission === 'available' && <p role="alert">
        {t('Studio cannot read the local pilot folder.', 'Studio yerel pilot klasörünü okuyamıyor.')}</p>}
      {hasInvalid && <p role="alert">{t('Check the file and its record. Changed, duplicate or mismatched videos cannot play.',
        'Dosyayı ve kaydını kontrol edin. Değişmiş, yinelenmiş veya eşleşmeyen videolar oynatılamaz.')}</p>}
      {data.items.some(s => s.media && !s.media.link) && <p className="note">{t(
        'For manual imports, Studio checks file integrity and format only. The provider label is entered by hand.',
        'Elle eklenen videolarda Studio yalnızca dosya bütünlüğünü ve biçimini denetler. Sağlayıcı adı elle girilir.')}</p>}
      {data.items.some(s => s.state === 'pending') && <p className="note">
        {t('Studio needs a matching completion record and archived video before playback.',
           'Oynatma için sonuç kaydı ve arşiv videosu aynı istekle eşleşmelidir.')}</p>}
      {empty.length === data.items.length && <p className="note">
        {t('No videos have been added for this shot. Earlier project takes are in the archive.',
           'Bu plan için henüz video eklenmedi. Önceki yapımların denemeleri arşivde.')}</p>}
    </div>}
    {empty.length > 0 && <ImportHelp empty={empty}/>}
    {!rehearsal && count > 0 && <section className="mt-4 space-y-2">
      <h2>{t('What to check','İnceleme ölçütleri')}</h2>
      <p className="note">{t('Check both shoes stay behind the yellow line, the red ticket stays in the right hand, and the ferry moves left to right. Watch for camera drift.',
        'İki ayakkabının da sarı çizginin gerisinde kaldığını, kırmızı biletin sağ elde olduğunu ve vapurun soldan sağa ilerlediğini kontrol edin. Kameranın kayıp kaymadığına bakın.')}</p>
    </section>}
  </article>
}

function VideoSlot({slot, endpoint}:{slot:Slot; endpoint:string}) {
  const {t} = useLanguage()
  const m = slot.media
  return <section className="cmp-column" data-pilot-slot={slot.provider} aria-label={names[slot.provider]}>
    <div className="row flex-wrap justify-between">
      <h2>{names[slot.provider]}</h2><span className="text-sm text-ink/75">{slot.model}</span>
    </div>
    {m ? <>
      <Screen title={slot.take + ' · ' + slot.model} provider={slot.provider}
        src={endpoint + '/' + slot.provider + '/' + m.key}/>
      <p className="numbers mt-2 text-sm text-ink/75">{slot.take} · <span className="pilot-size">{m.width} × {m.height} · </span>
        {Number(m.fps.toFixed(3))} fps <span className="pilot-length">· {m.frames} {t('frames','kare')}</span></p>
      {m.link ?
        <p data-result-link={slot.provider} className="mt-1 text-sm font-medium text-accent">{t('Matched offline','Çevrimdışı eşleşti')}</p> :
        <p data-manual-label={slot.provider} className="note mt-1 text-sm">{t('Manual import','Elle eklendi')}</p>}
    </> : <div className="pilot-slate">
      <span className="font-display text-6xl">{slot.take}</span>
      <span className="row text-sm">
        {(slot.state === 'invalid' || slot.state === 'unavailable') && <WarningCircleIcon size={18}/>}
        {slot.state === 'pending' ? t('Awaiting match','Eşleşme bekleniyor') :
          slot.state === 'empty' ? t('No video yet','Henüz video yok') : slot.state === 'invalid' ?
          t('File check failed','Dosya doğrulanamadı') : t('Unavailable','Erişilemiyor')}
      </span>
    </div>}
  </section>
}

function ImportHelp({empty}:{empty:Slot[]}) {
  const {t} = useLanguage()
  const [selected, choose] = useState(empty[0].provider)
  const [copied, status] = useState<'idle'|'yes'|'manual'>('idle')
  const command = '.venv/bin/python -B -m araclar.pilot_video --provider ' + selected + ' --interactive'
  return <details className="border-y border-silver py-4">
    <summary className="row justify-between font-medium">{t('Add an existing pilot video','Mevcut pilot videosunu ekle')}<CaretDownIcon className="caret"/></summary>
    <p className="note my-3 max-w-[82ch]">{t(
      'Use only a 5-second 480p MP4 from this shot. Choose its provider and run the command in the project folder. Enter the file path privately, then check local files above.',
      'Bu plana ait 5 saniyelik 480p MP4 dosyasını kullanın. Sağlayıcıyı seçip komutu proje klasöründe çalıştırın. Gizli girişte dosya yolunu yazıp yukarıdan yerel dosyaları kontrol edin.')}</p>
    <div className="flex flex-wrap items-center gap-3">
      <select className="sm:max-w-64" aria-label={t('Video provider','Video sağlayıcısı')} value={selected}
        onChange={e=>{choose(e.target.value as Provider);status('idle')}}>
        {empty.map(s => <option key={s.provider} value={s.provider}>{names[s.provider]} · {s.model}</option>)}
      </select>
      <code className="min-w-0 select-all break-all rounded bg-panel p-3 text-sm">{command}</code>
      <button className="secondary" onClick={async () => {
        try { await navigator.clipboard.writeText(command); status('yes') } catch { status('manual') }
      }}><CopySimpleIcon size={18}/>{copied === 'yes' ? t('Copied','Kopyalandı') : t('Copy command','Komutu kopyala')}</button>
      {copied === 'manual' && <span role="status">{t('Select and copy the command above.', 'Yukarıdaki komutu seçip kopyalayın.')}</span>}
    </div>
    <p className="note mt-3 text-sm">{t('This makes a local copy. It never overwrites a take, uploads a file or runs a generation.',
      'Yalnızca yerel kopya oluşturulur. Denemelerin üzerine yazılmaz, dosya gönderilmez ve üretim başlatılmaz.')}</p>
  </details>
}
