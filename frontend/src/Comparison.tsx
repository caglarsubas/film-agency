import { useEffect, useRef, useState, type RefObject } from 'react'
import { CheckCircleIcon, CopySimpleIcon, FilmStripIcon, FloppyDiskIcon, PauseIcon,
  PlayIcon, SkipBackIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { api, RequestError, type Route, session, useResource } from './api'
import { useLanguage } from './language'
import { Loading } from './shared'
import type { Clip, Catalog } from './Library'
import { LocalTake } from './LocalTake'
import './comparison.css'

const names = {higgsfield: 'Higgsfield', brioi: 'Brioi', loopling: 'Loopling'}
type Provider = keyof typeof names
const providers = Object.keys(names) as Provider[]
const aspects = ['16:9', '9:16', '1:1', '4:3', '2.39:1']
const code = '[A-Za-z0-9_\\-]{1,32}'

type Props = {
  projectId: string; workId: string; revision: string; clips: Clip[]; initialClip?: string
  onCatalog: (data: Catalog) => void
}
type Choice = Pick<Route, 'model' | 'height' | 'mode'>
type Variant = Choice & {
  provider: Provider; override: string; seed: number | null; clip_id: string | null; note: string
}
type Estimate = {estimate: string | null; reference_kind: string; simulated: true}
type Shared = {plan: string; take: string; prompt: string; seconds: number | ''; aspect: string}
type Version = Shared & {
  request_id: string; revision: string; version: number; created_at: string; allowed: false
  variants: (Variant & Estimate)[]
}
type Draft = Shared & {variants: (Variant & {enabled: boolean})[]}
type TabDraft = {draft: Draft; manual: Provider[]; request_id: string | null}

// Allow incomplete inputs while editing. Catalog references are checked separately
// so a removed clip or route never erases the rest of an otherwise readable draft.
function readDraft(key: string): TabDraft | undefined | null {
  try {
    const raw = sessionStorage.getItem(key)
    if (raw === null) return undefined
    const {draft: d, manual, request_id}: TabDraft = JSON.parse(raw)
    const text = (s: unknown, max: number) => typeof s === 'string' && s.length <= max
    if (!text(d.plan, 32) || !text(d.take, 32) || !text(d.prompt, 4000) || !aspects.includes(d.aspect) ||
      !(d.seconds === '' || Number.isFinite(d.seconds)) || !Array.isArray(manual) ||
      !manual.every(p => providers.includes(p)) || !Array.isArray(d.variants) ||
      d.variants.length !== providers.length || !d.variants.every((v, i) =>
        v.provider === providers[i] && typeof v.enabled === 'boolean' &&
        text(v.model, 100) && text(v.mode, 64) && Number.isInteger(v.height) &&
        text(v.override, 4000) && text(v.note, 1000) && (v.seed === null || Number.isFinite(v.seed)) &&
        (v.clip_id === null || text(v.clip_id, 64) && !!v.clip_id)) ||
      !(request_id === null || typeof request_id === 'string' &&
        /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(request_id))) return null
    return {draft: d, manual, request_id}
  } catch {
    return null
  }
}

function routeId(r: Choice) {
  return JSON.stringify([r.model, r.height, r.mode])
}

// Never spread stored estimates or other response fields into a fresh request.
function settings(v: Variant): Variant {
  const {provider, model, mode, height, override, seed, clip_id, note} = v
  return {provider, model, mode, height, override, seed, clip_id, note}
}

function match(takes: Clip[], provider: Provider, plan: string, take: string) {
  const candidates = takes.filter(c => c.provider === provider && c.plan === plan)
  return candidates.find(c => c.take === take) ?? candidates[0]
}

function setup(takes: Clip[], routes: Route[], initialClip?: string, saved?: Version): Draft {
  const first = takes.find(c => c.id === initialClip)
  const plan = saved?.plan ?? first?.plan ?? 'P01'
  const take = saved?.take ?? first?.take ?? 'T01'
  const variants = providers.map(provider => {
    const existing = saved?.variants.find(v => v.provider === provider)
    if (existing) return {...settings(existing), enabled: true}
    const clip = !saved && first?.provider === provider ? first : match(takes, provider, plan, take)
    const route = routes.find(r => r.provider === provider)
    return {
      provider, enabled: !saved && !!route, model: route?.model ?? '', height: route?.height ?? 0, mode: route?.mode ?? '',
      override: '', seed: null, clip_id: clip?.id ?? null, note: '',
    }
  })
  return {plan, take, prompt: saved?.prompt ?? '',
    seconds: saved?.seconds ?? 5, aspect: saved?.aspect ?? '16:9', variants}
}

export function Comparison(props: Props) {
  const path = '/' + encodeURIComponent(props.projectId) + '/' + encodeURIComponent(props.workId)
  const endpoint = '/api/comparisons' + path
  const history = useResource<{items: Version[]; allowed: false}>(endpoint)
  const routes = useResource<Route[]>('/api/routes')
  if (!history.data) return <Loading {...history}/>
  if (!routes.data) return <Loading {...routes}/>
  const takes = props.clips.filter(c => c.group === 'take' && providers.some(p => p === c.provider))
  return <Board key={JSON.stringify([path, props.revision, props.initialClip])}
    {...props} clips={takes} history={history.data.items} routes={routes.data.filter(r => r.origin === 'M3')}
    endpoint={endpoint} media={'/api/library' + path + '/clips/'}/>
}

type BoardProps = Props & {routes: Route[]; history: Version[]; endpoint: string; media: string}

function Board({projectId, workId, revision, clips, initialClip, history, routes, endpoint, media, onCatalog}: BoardProps) {
  const {language, t} = useLanguage()
  const key = [session, 'comparisons', projectId, workId, encodeURIComponent(revision), 'draft'].join('/')
  const [versions, setVersions] = useState(history)
  const [view, setView] = useState<Version>()
  const [fresh] = useState<TabDraft>(() => ({
    draft: setup(clips, routes, initialClip),
    manual: providers.filter(p => clips.some(c => c.id === initialClip && c.provider === p)),
    request_id: null,
  }))
  const [edited, setEdited] = useState(() => readDraft(key))
  const [storageError, setStorageError] = useState(false)
  const {draft, manual, request_id} = edited ?? fresh
  const [saving, setSaving] = useState(false)
  const [checking, setChecking] = useState(false)
  const pending = saving || checking
  const [error, setError] = useState<number>()
  const [saved, setSaved] = useState(false)
  const columns = useRef<HTMLDivElement>(null)
  const active = view ? setup(clips, routes, initialClip, view) : draft
  const selected = active.variants.filter(v => v.enabled)
  const matches = (v: Variant) => routes.some(r => r.provider === v.provider && routeId(r) === routeId(v))
  const linked = (v: Variant) => v.clip_id === null || clips.some(c => c.provider === v.provider && c.id === v.clip_id)
  const valid = selected.length > 0 && selected.every(v => matches(v) && linked(v))
  function keep(next?: TabDraft, submitted?: TabDraft) {
    // Write during the edit, including the retry ID before POST. A late response
    // from a previous visit must not clear a newer edit to the same scene.
    try {
      if (next) sessionStorage.setItem(key, JSON.stringify(next))
      else if (!submitted || sessionStorage.getItem(key) === JSON.stringify(submitted)) sessionStorage.removeItem(key)
      setStorageError(false)
    } catch {
      setStorageError(true)
    }
    setEdited(next)
    setError(undefined)
  }
  const discard = () => {
    if (window.confirm(t('Discard this tab’s draft? Saved versions will stay in your history.',
      'Bu sekmedeki taslaktan vazgeçilsin mi? Kayıtlı sürümler geçmişte kalacak.'))) keep()
  }
  const change = (patch: Partial<Draft>, pinned = manual) => {
    const next = {draft: {...draft, ...patch}, manual: pinned, request_id: null}
    keep(JSON.stringify(next) === JSON.stringify(fresh) ? undefined : next)
  }
  const changeShot = (plan: string, take: string) => {
    // Keep explicit selections for cross-shot review. Automatic matches never
    // carry across shot IDs, even when a provider has just one take.
    change({plan, take, variants: draft.variants.map(v => manual.includes(v.provider) || !linked(v)
      ? v : {...v, clip_id: match(clips, v.provider, plan, take)?.id ?? null})})
  }
  const update = (provider: Provider, patch: Partial<Variant & {enabled: boolean}>) => {
    const pinned = 'clip_id' in patch && !manual.includes(provider) ? [...manual, provider] : manual
    change({variants: draft.variants.map(v => v.provider === provider ? {...v, ...patch} : v)}, pinned)
  }

  async function save() {
    if (pending || view || !valid || !active.prompt.trim()) return
    const {plan, take, prompt, seconds, aspect} = active
    const data = {revision, plan, take, prompt, seconds, aspect, variants: selected.map(settings)}
    const submitted = {draft, manual, request_id: request_id ?? crypto.randomUUID()}
    keep(submitted)
    setSaving(true)
    try {
      const item = await api<Version>(endpoint, {
        method: 'POST', body: JSON.stringify({...data, request_id: submitted.request_id}),
      })
      keep(undefined, submitted)
      setVersions(prev => [item, ...prev.filter(v => v.request_id !== item.request_id)])
      setView(item)
      setSaved(true)
    } catch (cause) {
      setError(cause instanceof RequestError ? cause.status : 0)
    } finally {
      setSaving(false)
    }
  }

  if (edited === null) return <div className="cmp row flex-wrap" role="alert" data-compare-unreadable>
    {t('This tab’s draft could not be read. Discard it to start again.',
      'Bu sekmedeki taslak okunamadı. Yeniden başlamak için taslaktan vazgeçin.')}
    <button type="button" className="secondary" data-compare-discard onClick={discard}>{t('Discard draft','Taslaktan vazgeç')}</button>
  </div>

  return <form className="cmp" data-comparison onSubmit={e => { e.preventDefault(); void save() }}>
    <div className="cmp-actions">
      <div className="cmp-caption">
        {view ? <span className="row font-medium" role="status" data-compare-version={view.version}>
          {saved && <CheckCircleIcon weight="fill" className="text-accent" size={19}/>}
          {saved ? t('Saved', 'Kaydedildi') + ' · ' : ''}{t('Version','Sürüm')} {view.version}
        </span> : <span className="row flex-wrap font-medium">{t('Comparison draft','Karşılaştırma taslağı')}
          {edited && !storageError && <span role="status" className="text-sm font-normal text-accent" data-compare-draft>
            {t('Kept in this tab','Bu sekmede korundu')}
          </span>}
        </span>}
        <span className="text-ink/70">{t('Offline simulation · No spending','Çevrimdışı prova · Harcama yok')}</span>
      </div>
      {!view && edited && <button type="button" data-compare-discard className="cmp-discard" disabled={pending}
        onClick={discard}>{t('Discard draft','Taslaktan vazgeç')}</button>}
      <select data-compare-history aria-label={t('Saved comparisons','Kayıtlı karşılaştırmalar')}
        disabled={pending || !versions.length} value={view?.request_id ?? ''}
        onChange={e => {
          setView(versions.find(item => item.request_id === e.target.value))
          setSaved(false)
          setError(undefined)
        }}>
        <option value="">{versions.length ? t('Current draft','Güncel taslak') : t('No saved versions','Kayıtlı sürüm yok')}</option>
        {versions.map(item => <option key={item.request_id} value={item.request_id}>
          {item.plan} · {item.take} · v{item.version} · {new Date(item.created_at).toLocaleString(language, {dateStyle:'short', timeStyle:'short'})}
        </option>)}
      </select>
      {view ? <button key="new" type="button" data-compare-new className="primary" onClick={e => {
        e.preventDefault()
        if (edited && !window.confirm(t('Replace this tab’s draft with a copy of this version? Your unsaved edits will be lost.',
          'Bu sürümün kopyası sekmedeki taslağın yerini alsın mı? Kaydedilmemiş değişiklikleriniz silinecek.'))) return
        keep({draft: active, manual: selected.map(v => v.provider), request_id: null})
        setView(undefined)
        setSaved(false)
      }}><CopySimpleIcon size={19}/>{t('New version','Yeni sürüm')}</button> :
        <button key="save" type="submit" data-compare-save className="primary" disabled={pending || !valid || !draft.prompt.trim()}>
          <FloppyDiskIcon size={19}/>{saving ? t('Saving…','Kaydediliyor…') : t('Simulate and save','Prova yap ve kaydet')}
        </button>}
    </div>
    {storageError && <p role="alert" className="cmp-message">
      {t('This tab could not update the draft. Changes may be lost when you leave.',
        'Sekme taslağı güncelleyemedi. Ayrıldığınızda değişiklikler kaybolabilir.')}
    </p>}
    {!view && !valid && <p role="alert" className="cmp-message" data-compare-unavailable>
      {t('Check unavailable takes or routes before saving. Choose another option or remove the selection.',
        'Kaydetmeden önce kullanılamayan deneme veya rotaları kontrol edin. Başka bir seçenek belirleyin veya seçimi kaldırın.')}
    </p>}
    {view && view.revision !== revision && <p role="status" className="cmp-message">
      {t('Earlier scene revision','Önceki sahne sürümü')} · {view.revision}. {t('Start a new version to use the current revision.', 'Güncel sürümle çalışmak için yeni sürüm açın.')}
    </p>}
    {error !== undefined && <p role="alert" className="cmp-message">
      {error === 409 ? t('The scene, route or local file changed. Check your selection before saving.', 'Sahne, rota veya yerel dosya değişti. Kaydetmeden önce seçimi kontrol edin.')
        : error === 422 ? t('Check the shot, take and prompt fields.', 'Plan, deneme ve komut alanlarını kontrol edin.')
        : t('Could not save locally. Check the connection and retry.', 'Yerel kayıt başarısız. Bağlantıyı kontrol edip tekrar deneyin.')}
    </p>}
    <div className="cmp-shared">
      <label>{t('Shared prompt','Ortak komut')}
        <textarea data-compare-prompt required maxLength={4000} rows={3} value={active.prompt}
          readOnly={pending || !!view} onChange={e => change({prompt: e.target.value})}
          placeholder={t('Describe the shot, movement and cut…', 'Planı, hareketi ve kesmeyi anlatın…')}/>
      </label>
      <fieldset className="cmp-settings" disabled={pending || !!view}>
        <label>{t('Shot','Plan')}<input data-compare-plan required maxLength={32} pattern={code}
          value={active.plan} onChange={e => changeShot(e.target.value, draft.take)}/></label>
        <label>{t('Take','Deneme')}<input data-compare-take required maxLength={32} pattern={code}
          value={active.take} onChange={e => changeShot(draft.plan, e.target.value)}/></label>
        <label>{t('Seconds','Saniye')}<input type="number" data-compare-seconds required min={1} max={60} step={1}
          value={active.seconds} onChange={e => change({seconds: e.target.value === '' ? '' : e.target.valueAsNumber})}/></label>
        <label>{t('Aspect','Oran')}<select data-compare-aspect value={active.aspect} onChange={e => change({aspect: e.target.value})}>
          {aspects.map(aspect => <option key={aspect}>{aspect}</option>)}
        </select></label>
      </fieldset>
    </div>

    <div className="cmp-bar">
      <div className="cmp-providers" role="group" aria-label={t('Providers', 'Sağlayıcılar')}>
        {active.variants.map(v => <button key={v.provider} type="button" data-compare-provider={v.provider}
          aria-pressed={v.enabled} onClick={() => update(v.provider, {enabled: !v.enabled})}
          disabled={pending || !!view || (v.enabled ? selected.length === 1 : !routes.some(r => r.provider === v.provider))}>
          <span aria-hidden="true"/>{names[v.provider]}
        </button>)}
      </div>
      <Transport key={JSON.stringify(selected.map(v => [v.provider, v.clip_id]))} columns={columns}/>
    </div>
    <p className="cmp-explainer">
      {t('These takes are from the archive. The settings below only simulate cost. No video is generated.',
        'Bu denemeler arşivden gelir. Aşağıdaki ayarlar yalnızca maliyet provası içindir. Yeni video üretilmez.')}
    </p>
    <div className="cmp-columns" data-size={selected.length} ref={columns}>
      {selected.map(v => <Column key={v.provider} variant={v} media={media} shot={active.plan} take={active.take}
        simulated={view?.variants.find(item => item.provider === v.provider)} locked={pending || !!view}
        clips={clips.filter(c => c.provider === v.provider)} routes={routes.filter(r => r.provider === v.provider)}
        onChange={patch => update(v.provider, patch)}>
        {!view && <LocalTake
          labels={{project:projectId, work:workId, revision, plan:active.plan, take:active.take,
            provider:v.provider, model:v.model}}
          disabled={pending} available={matches(v)} selected={v.clip_id}
          onChecking={setChecking} onLink={(catalog, id) => {
            onCatalog(catalog)
            update(v.provider, {clip_id:id})
          }}/>}
      </Column>)}
    </div>
  </form>
}

function Column({variant: v, media, shot, take, simulated, clips, routes, locked, onChange, children}: {
  children: React.ReactNode
  variant: Variant; media: string; shot: string; take: string; simulated?: Estimate
  clips: Clip[]; routes: Route[]; locked: boolean; onChange: (change: Partial<Variant>) => void
}) {
  const {language, t} = useLanguage()
  const clip = clips.find(c => c.id === v.clip_id)
  const differences = [
    clip?.plan && clip.plan !== shot && t('shot','plan'),
    clip?.take && clip.take !== take && t('take','deneme'),
    clip?.model && clip.model !== v.model && t('model','model'),
  ].filter(Boolean)
  const id = v.provider
  const modes: Record<string,string> = {
    text_or_frames: t('Text or frames','Metin veya kare'), multi_reference: t('Multiple references','Çoklu referans'),
    unlimited: 'Unlimited', standard: t('Standard','Standart'),
  }
  const label = (r: Choice) => `${r.model} · ${r.height}p · ${modes[r.mode] ?? r.mode}`
  const available = routes.some(r => routeId(r) === routeId(v))
  const kinds: Record<string,string> = {text: t('Text','Metin'), frames: t('Frames','Kareler'), video: 'Video', images: t('Images','Görseller')}
  return <section className="cmp-column" data-compare-column={id} aria-label={names[id]}>
    <div className="row flex-wrap justify-between">
      <h3>{names[id]}</h3>
      <span className="numbers text-sm text-accent" data-compare-estimate={id}>
        {simulated ? t('Est.','Tahmin') + ' ' + (simulated.estimate == null ? t('Unknown','Bilinmiyor') : simulated.estimate + ' USD')
          : t('Not estimated','Hesaplanmadı')}
      </span>
    </div>
    {clip ? <Screen key={clip.id} clip={clip} provider={id} src={media + encodeURIComponent(clip.id)}/> :
      <div className="cmp-empty">
        <FilmStripIcon size={28}/>
        {v.clip_id ? t('Linked take unavailable','Bağlı deneme kullanılamıyor') :
          clips.length && !locked ? t('Select an archived take','Arşivden deneme seçin') :
          t('No linked take for this provider. You can still compare settings.', 'Bu sağlayıcıya bağlı deneme yok. Ayarları yine de karşılaştırabilirsiniz.')}
      </div>}
    <div className="cmp-source">
      <select data-compare-clip={id} aria-label={names[id] + ' · ' + t('Archived take','Arşiv denemesi')}
        value={v.clip_id ?? ''} disabled={(!clips.length && !v.clip_id) || locked} onChange={e => onChange({clip_id: e.target.value || null})}>
        {v.clip_id && !clip && <option value={v.clip_id} disabled>{t('Unavailable','Kullanılamıyor')}</option>}
        <option value="">{t('No archive clip','Arşiv klibi yok')}</option>
        {clips.map(c => <option key={c.id} value={c.id}>{c.title[language]}{c.model ? ' · ' + c.model : ''}</option>)}
      </select>
      {children}
      {clip && <p>
        {t('Source','Kaynak')} · {clip.plan ?? '—'} / {clip.take ?? '—'} · {clip.model || t('Model unknown','Model bilinmiyor')}
        <span className="block numbers">{clip.width} × {clip.height} · {(clip.frames / clip.fps).toFixed(2)} s</span>
        {differences.length > 0 && <span className="row text-accent" data-compare-mismatch={id}>
          <WarningCircleIcon size={16}/>{t('Differs','Farklı')} · {differences.join(', ')}
        </span>}
      </p>}
    </div>
    <div className="cmp-fields">
      <label>{t('Simulation route','Prova rotası')}
        <select data-compare-route={id} value={routeId(v)} disabled={locked} onChange={e => {
          const picked = routes.find(r => routeId(r) === e.target.value)
          if (picked) onChange({model: picked.model, height: picked.height, mode: picked.mode})
        }}>
          {!available && <option value={routeId(v)} disabled>{label(v)} · {t('Unavailable','Kullanılamıyor')}</option>}
          {routes.map(r => <option key={routeId(r)} value={routeId(r)}>{label(r)}</option>)}
        </select>
      </label>
      <div className="cmp-difference">
        <span>{v.override.trim() ? t('Custom prompt','Özel komut') : t('Shared prompt','Ortak komut')}</span>
        {simulated && <span>{kinds[simulated.reference_kind] ?? simulated.reference_kind}</span>}
      </div>
      <label>{t('Prompt override','Farklı komut')}
        <textarea data-compare-override={id} rows={2} maxLength={4000} readOnly={locked}
          placeholder={t('Leave blank to use the shared prompt','Ortak komut için boş bırakın')}
          value={v.override} onChange={e => onChange({override: e.target.value})}/>
      </label>
      <label>{t('Seed','Tohum değeri')}
        <input data-compare-seed={id} type="number" min={0} max={2147483647} step={1} readOnly={locked}
          placeholder={t('Unspecified','Belirtilmedi')} value={v.seed ?? ''}
          onChange={e => onChange({seed: e.target.value === '' ? null : e.target.valueAsNumber})}/>
      </label>
      <label>{t('Review notes','İnceleme notları')}
        <textarea data-compare-note={id} rows={2} maxLength={1000} readOnly={locked} value={v.note}
          placeholder={t('What changed in this take?', 'Bu denemede ne değişti?')} onChange={e => onChange({note: e.target.value})}/>
      </label>
    </div>
  </section>
}

function Screen({clip, provider, src}: {clip: Clip; provider: Provider; src: string}) {
  const {language, t} = useLanguage()
  const [error, setError] = useState(false)
  return <div className="cmp-screen">
    <video data-compare-video={provider} src={src} aria-label={names[provider] + ' · ' + clip.title[language]}
      muted controls playsInline preload="metadata" disableRemotePlayback onError={() => setError(true)}/>
    {error && <div className="cmp-empty" role="alert"><WarningCircleIcon size={23}/>
      {t('Local take unavailable.', 'Yerel denemeye erişilemiyor.')}</div>}
  </div>
}

function clock(value: number) {
  const tenths = Math.floor(value * 10)
  return `${Math.floor(tenths / 600)}:${String(Math.floor(tenths / 10) % 60).padStart(2, '0')}.${tenths % 10}`
}

// Native controls remain independent. During linked playback the longest
// stream supplies media time, so buffering never advances a separate clock.
function Transport({columns}: {columns: RefObject<HTMLDivElement | null>}) {
  const {t} = useLanguage()
  const [position, setPosition] = useState(0)
  const [duration, setDuration] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [failed, setFailed] = useState(false)
  const tracks = useRef<HTMLVideoElement[]>([])
  const frame = useRef(0)
  const generation = useRef(0)
  const linked = useRef(false)

  function stop(except?: HTMLVideoElement) {
    generation.current++
    linked.current = false
    cancelAnimationFrame(frame.current)
    for (const v of tracks.current) if (v !== except) v.pause()
    setPlaying(false)
  }

  useEffect(() => {
    const videos = Array.from(columns.current?.querySelectorAll<HTMLVideoElement>('video[data-compare-video]') ?? [])
    const ready = () => {
      tracks.current = videos.filter(v => !v.error && Number.isFinite(v.duration) && v.duration > 0)
        .sort((a, b) => b.duration - a.duration)
      // A slow local read must not leave an already selected player behind.
      const waiting = videos.some(v => !v.error && !tracks.current.includes(v))
      setDuration(waiting ? 0 : tracks.current[0]?.duration ?? 0)
    }
    const independent = (event: Event) => {
      if (linked.current) stop(event.currentTarget as HTMLVideoElement)
    }
    const unavailable = () => { stop(); ready() }
    ready()
    for (const v of videos) {
      v.addEventListener('durationchange', ready)
      v.addEventListener('loadedmetadata', ready)
      v.addEventListener('error', unavailable)
      v.addEventListener('pointerdown', independent)
      v.addEventListener('keydown', independent)
    }
    return () => {
      generation.current++
      cancelAnimationFrame(frame.current)
      for (const v of videos) {
        v.pause()
        v.removeEventListener('durationchange', ready)
        v.removeEventListener('loadedmetadata', ready)
        v.removeEventListener('error', unavailable)
        v.removeEventListener('pointerdown', independent)
        v.removeEventListener('keydown', independent)
      }
    }
  }, [columns])

  function seek(seconds: number) {
    stop()
    setPosition(seconds)
    for (const v of tracks.current) v.currentTime = Math.min(seconds, v.duration)
  }

  async function toggle() {
    const [lead, ...others] = tracks.current
    if (!lead) return
    if (playing) { seek(lead.currentTime); return }
    const start = position >= lead.duration ? 0 : position
    seek(start)
    const run = generation.current
    linked.current = true
    setPlaying(true)
    setFailed(false)
    try {
      await Promise.all(tracks.current.filter(v => start < v.duration).map(v => v.play()))
    } catch {
      if (run === generation.current) { stop(); setFailed(true) }
      return
    }
    function tick() {
      if (run !== generation.current) return
      if (lead.ended || lead.paused) { seek(lead.ended ? lead.duration : lead.currentTime); return }
      const now = lead.currentTime
      setPosition(now)
      for (const v of others) {
        // Shorter clips hold their last frame. Never roll them back to the start.
        const target = Math.min(now, v.duration)
        if (!v.seeking && Math.abs(v.currentTime - target) > .09) v.currentTime = target
      }
      frame.current = requestAnimationFrame(tick)
    }
    tick()
  }

  return <div className="cmp-player">
    <button type="button" data-compare-reset disabled={!duration} onClick={() => seek(0)}
      aria-label={t('Return to start','Başa dön')}><SkipBackIcon weight="fill" size={17}/></button>
    <button type="button" data-compare-play disabled={!duration} aria-pressed={playing} onClick={() => void toggle()}
      aria-label={playing ? t('Pause all','Tümünü duraklat') : t('Play all','Tümünü oynat')}>
      {playing ? <PauseIcon weight="fill" size={19}/> : <PlayIcon weight="fill" size={19}/>}
      <span>{playing ? t('Pause all','Duraklat') : t('Play all','Birlikte oynat')}</span>
    </button>
    <input type="range" data-compare-seek min={0} max={duration} step="0.01" value={position}
      disabled={!duration} aria-label={t('Shared timeline','Ortak zaman çizgisi')} aria-valuetext={clock(position)}
      onChange={e => seek(e.target.valueAsNumber)}/>
    <span className="numbers">{clock(position)} / {clock(duration)}</span>
    {failed && <p role="alert">{t('Playback stopped. Check the local clips.', 'Oynatma durdu. Yerel klipleri kontrol edin.')}</p>}
  </div>
}
