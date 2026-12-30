import { useState } from 'react'
import { ArrowClockwiseIcon, PlusIcon } from '@phosphor-icons/react'
import { api, RequestError, session, useResource } from './api'
import { useLanguage } from './language'
import type { Clip } from './Library'

type Draft = {
  request_id:string; severity:'blocker'|'major'|'minor'|'note'; owner:string; observation:string
}
type Finding = Draft & {
  cut_frame:number; status:'open'|'rechecked'; last_event_id:string; updated_at:string
}
type Cut = {frame:number; left:string; right:string}

function readDraft(key:string):Draft | undefined {
  try {
    const d = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    if (d && typeof d.owner === 'string' && d.owner.length <= 80 &&
      typeof d.observation === 'string' && d.observation.length <= 1000 &&
      ['blocker','major','minor','note'].includes(d.severity) &&
      typeof d.request_id === 'string' && /^[a-f0-9-]{36}$/.test(d.request_id)) return d
  } catch { /* Ignore unreadable tab data. */ }
}

function useSeverities() {
  const {t} = useLanguage()
  return {blocker:t('Blocker','Engelleyici'), major:t('Major','Önemli'), minor:t('Minor','Küçük'), note:t('Note','Öneri')}
}

function FindingEditor({storageKey, pending, disabled, save}:{
  storageKey:string; pending:boolean; disabled:boolean; save:(draft:Draft)=>Promise<boolean>
}) {
  const {t} = useLanguage()
  const levels = useSeverities()
  const [draft, setDraft] = useState(()=>readDraft(storageKey))
  const [storageError, warn] = useState(false)
  const [editing, edit] = useState(!!draft)
  const value = draft ?? {severity:'note', owner:'', observation:''}
  function change(fields:Partial<Draft>) {
    const next = {...value, ...fields, request_id:crypto.randomUUID()}
    setDraft(next)
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(next))
      warn(false)
    } catch { warn(true) }
  }
  function clear() {
    try {
      // A slow response must never remove a later edit after a tab switch.
      if (readDraft(storageKey)?.request_id === draft?.request_id) sessionStorage.removeItem(storageKey)
    } catch { warn(true) }
    setDraft(undefined)
    edit(false)
  }
  if (!editing) return <button type="button" data-finding-add className="row min-h-11 font-medium text-accent"
    onClick={()=>edit(true)}><PlusIcon size={18}/>{t('Add finding','Bulgu ekle')}</button>
  const valid = !!(draft?.owner.trim() && draft.observation.trim())
  return <form className="space-y-3 py-3" onSubmit={async e=>{
    e.preventDefault()
    if (draft && valid && !pending && !disabled && await save(draft)) clear()
  }}>
    <div className="finding-fields">
      <label>{t('Severity','Önem derecesi')}
        <select className="mt-1" data-finding-severity value={value.severity} disabled={pending}
          onChange={e=>change({severity:e.target.value as Draft['severity']})}>
          {Object.entries(levels).map(([id,label])=><option key={id} value={id}>{label}</option>)}
        </select>
      </label>
      <label>{t('Owner','Sorumlu')}
        <input data-finding-owner className="mt-1" value={value.owner} maxLength={80} required autoComplete="off"
          placeholder={t('Name or role','Ad veya görev')} disabled={pending} onChange={e=>change({owner:e.target.value})}/>
      </label>
    </div>
    <label>{t('Observation','Gözlem')}
      <textarea data-finding-observation className="mt-1" rows={3} value={value.observation} maxLength={1000} required
        placeholder={t('What changes across the cut?', 'Kesme sırasında ne değişiyor?')}
        disabled={pending} onChange={e=>change({observation:e.target.value})}/>
    </label>
    <p className="text-ink/70">{t('Saved findings are visible across sessions on this Mac.',
      'Kayıtlı bulgular bu Mac’teki diğer oturumlarda da görünür.')}</p>
    {storageError && <p role="alert">{t('This tab cannot keep a draft. Save before leaving.',
      'Sekme taslağı koruyamıyor. Ayrılmadan önce kaydedin.')}</p>}
    <div className="row flex-wrap">
      <button type="submit" className="primary" data-finding-save disabled={disabled||pending||!valid}>
        {t('Save finding','Bulguyu kaydet')}</button>
      <button type="button" className="secondary" disabled={pending} onClick={()=>{
        if (!draft || window.confirm(t('Discard this unsaved finding?', 'Bu kaydedilmemiş bulgu silinsin mi?'))) clear()
      }}>{draft ? t('Discard','Sil') : t('Cancel','Vazgeç')}</button>
    </div>
  </form>
}

export function Continuity({clip, url, reviewKey, cutFrame, cuts, verified, choose, jump}:{
  clip:Clip; url:string; reviewKey:string; cutFrame:number; cuts:Cut[]; verified:boolean
  choose:(frame:number)=>void; jump:(index:number)=>void
}) {
  const {t,language} = useLanguage()
  const levels = useSeverities()
  const path = url + '/continuity'
  const {data,error,reload} = useResource<{items:Finding[]}>(path+'?review_key='+encodeURIComponent(reviewKey))
  const [pending,setPending] = useState(false)
  const [failure,fail] = useState<number>()
  const items = data?.items ?? []
  const current = items.filter(f=>f.cut_frame===cutFrame)
  const noted = [...new Set(items.map(f=>f.cut_frame))].sort((a,b)=>a-b)
  const storageKey = [session,path,reviewKey,cutFrame].join('/')
  const frames = (n:number) => (n-1)+' → '+n
  const refresh = () => {fail(undefined); reload()}
  async function write(endpoint:string, body:object) {
    if (pending || !data) return false
    setPending(true)
    fail(undefined)
    try {
      await api<Finding>(endpoint, {method:'POST',body:JSON.stringify({...body, review_key:reviewKey})})
      reload()
      return true
    } catch (cause) {
      fail(cause instanceof RequestError ? cause.status : 0)
      return false
    } finally { setPending(false) }
  }
  return <section data-continuity className="continuity" aria-label={t('Continuity','Süreklilik')}>
    <div className="row flex-wrap justify-between">
      <h3 className="text-lg">{t('Continuity','Süreklilik')}</h3>
      <div className="row min-w-0 max-w-full">
        {!!noted.length && <select className="text-sm" data-finding-jump value=""
          aria-label={t('Jump to a finding','Bulguya git')} onChange={e=>{
            const frame = Number(e.target.value)
            const index = clip.markers.findIndex(m=>m.frame===frame)
            if (index>0) {choose(frame); jump(index)}
          }}>
          <option value="" disabled>{t('Cuts with findings','Bulgulu kesmeler')} ({noted.length})</option>
          {noted.map(n=><option key={n} value={n}>{frames(n)} · {items.filter(f=>f.cut_frame===n && f.status==='open').length} {t('open','açık')}</option>)}
        </select>}
        <button type="button" className="grid size-11 shrink-0 place-items-center" disabled={pending}
          aria-label={t('Refresh findings','Bulguları yenile')} onClick={refresh}><ArrowClockwiseIcon size={18}/></button>
      </div>
    </div>
    <div className="cut-options" role="group" aria-label={t('Choose a cut','Kesme seç')}>
      {cuts.map(c=><button type="button" key={c.frame} data-cut-frame={c.frame}
        aria-pressed={cutFrame===c.frame} onClick={()=>choose(c.frame)}>
        <span className="numbers font-medium">{t('Frames','Kareler')} {frames(c.frame)}</span>
        <span className="block text-ink/75">{c.left} → {c.right}</span>
      </button>)}
    </div>
    <div aria-live="polite">
      {pending ? <p>{t('Saving…','Kaydediliyor…')}</p>
        : error ? <p>{t('Findings unavailable. Check the clip and reload the page.',
          'Bulgulara erişilemiyor. Klibi kontrol edip sayfayı yenileyin.')}</p>
        : !data ? <p>{t('Loading findings…','Bulgular yükleniyor…')}</p>
        : !current.length && <p className="text-ink/70">{t('No findings recorded for this cut.',
          'Bu kesme için kayıtlı bulgu yok.')}</p>}
    </div>
    {failure!==undefined && <p role="alert" className="my-2 text-accent">
      {failure===409 ? t('The clip or finding changed. Refresh before trying again.',
        'Klip veya bulgu değişti. Tekrar denemeden önce yenileyin.')
      : t('Could not save. Check the clip and try again.', 'Kayıt başarısız. Klibi kontrol edip yeniden deneyin.')}</p>}
    {current.map(f=><article key={f.request_id} data-finding data-status={f.status} className="finding">
      <div className="row flex-wrap gap-x-3">
        <strong className="font-medium text-accent">{levels[f.severity]}</strong>
        <span><span className="text-ink/70">{t('Owner','Sorumlu')} · </span>{f.owner}</span>
        <span className="ml-auto text-ink/70">{f.status==='open' ? t('Open','Açık') : t('Rechecked','Yeniden incelendi')}</span>
      </div>
      <p className="mt-1.5 whitespace-pre-wrap text-base">{f.observation}</p>
      <div className="row flex-wrap justify-between">
        <time className="text-ink/70" dateTime={f.updated_at}>{new Date(f.updated_at).toLocaleString(language,
          {dateStyle:'medium', timeStyle:'short'})}</time>
        <button type="button" data-finding-toggle className="min-h-11 font-medium text-accent disabled:opacity-60"
          disabled={pending || (f.status==='open' && !verified)}
          onClick={()=>write(path+'/'+f.request_id+'/status', {request_id:crypto.randomUUID(),
            last_event_id:f.last_event_id, status:f.status==='open'?'rechecked':'open'})}>
          {f.status==='open' ? t('Mark rechecked','Yeniden incelendi olarak işaretle') : t('Reopen','Yeniden aç')}
        </button>
      </div>
    </article>)}
    {!!current.length && <p className="my-2 text-ink/70">{verified
      ? t('A recheck records your review of these frames. It grants no approval.',
        'Yeniden inceleme bu kareleri kontrol ettiğinizi kaydeder. Onay vermez.')
      : t('Both frame positions must be verified before recording a recheck.',
        'Yeniden inceleme için iki kare konumu da doğrulanmalı.')}</p>}
    <FindingEditor key={storageKey} storageKey={storageKey} pending={pending} disabled={!data}
      save={draft=>write(path,{...draft,cut_frame:cutFrame})}/>
  </section>
}
