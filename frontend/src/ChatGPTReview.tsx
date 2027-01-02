import { useState } from 'react'
import { ArrowClockwiseIcon, CopySimpleIcon, LockKeyIcon } from '@phosphor-icons/react'
import { api, useResource } from './api'
import { useLanguage } from './language'

const endpoint = '/api/v1/desktop/review'
const focuses = ['framing', 'continuity', 'motion'] as const
type Focus = typeof focuses[number]
export type Correction = 'lock_wide' | 'show_shoes' | 'right_hand' | 'ferry_direction' | 'hold_line'

interface Review {
  context_id: string
  revision: 'v2' | 'v3'
  proposal_version: number
  models: {slug: string; display_name: string}[]
  weekly_limit_pct: 10 | null
  catalog_checked_at: string | null
  mode: 'offline' | 'unavailable'
  latest: null | {
    request_id: string
    model: string
    focus: Focus
    status: 'prepared' | 'running' | 'pending' | 'blocked' | 'cancelled'
    correction: Correction | null
    source: 'simulation' | 'subscription' | null
  }
}

interface Props {
  context: Pick<Review,'context_id' | 'proposal_version'> & {revision: string}
  labels: Record<Correction,string>
  refreshContext: () => void
}

const slug = (value: unknown): value is string => typeof value === 'string' && /^[a-zA-Z0-9._:-]{1,128}$/.test(value)
const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/
function matches(r: Review, {context, labels}: Props) {
  if (r?.context_id !== context.context_id || !/^[0-9a-f]{64}$/.test(r.context_id) ||
      r.revision !== context.revision || !['v2','v3'].includes(r.revision) ||
      r.proposal_version !== context.proposal_version || !['offline','unavailable'].includes(r.mode) ||
      !Array.isArray(r.models) || !r.models.every(m => slug(m?.slug) &&
        typeof m.display_name === 'string' && !!m.display_name.trim() && m.display_name.length <= 160) ||
      new Set(r.models.map(m => m.slug)).size !== r.models.length) return false
  const last = r.latest
  if (last === null) return true
  return typeof last?.request_id === 'string' && uuid.test(last.request_id) &&
    slug(last.model) && focuses.includes(last.focus) &&
    ['prepared','running','pending','blocked','cancelled'].includes(last.status) &&
    (last.status === 'prepared' || last.status === 'cancelled'
      ? last.source === null
      : last.source === 'simulation' || last.source === 'subscription') &&
    (last.status === 'pending'
      ? !!last.correction && Object.hasOwn(labels,last.correction)
      : last.correction === null)
}

function Simulation({id, busy}: {id:string; busy:boolean}) {
  const {t} = useLanguage()
  const [copied, setCopied] = useState<'idle'|'yes'|'manual'>('idle')
  if (!uuid.test(id)) return null
  const command = 'node clients/chatgpt-review.mjs --simulate ' + id
  async function copy() {
    try { await navigator.clipboard.writeText(command); setCopied('yes') }
    catch { setCopied('manual') }
  }
  return <details className="mt-3">
    <summary className="cursor-pointer text-sm">{t('Simulate from the Mac terminal', 'Mac terminalinden dene')}</summary>
    <p className="note mt-3 text-sm">{t(
      'For an offline simulation, run this in the project folder on your Mac, then refresh.',
      'Çevrimdışı deneme için bu komutu Mac’inizde proje klasöründe çalıştırıp yenileyin.')}</p>
    <code className="mt-2 block select-all rounded bg-panel p-3 text-sm [overflow-wrap:anywhere]">{command}</code>
    <button type="button" className="secondary mt-3 mr-2 text-sm" onClick={copy} disabled={busy}>
      <CopySimpleIcon size={17}/>{copied === 'yes' ? t('Copied','Kopyalandı') : t('Copy simulation command','Deneme komutunu kopyala')}
    </button>
    {copied === 'manual' && <p className="note mt-2 text-sm" role="status">
      {t('Select and copy the command above.', 'Yukarıdaki komutu seçip kopyalayın.')}</p>}
  </details>
}

export function ChatGPTReview(props: Props) {
  const {t, language} = useLanguage()
  const read = useResource<Review>(endpoint)
  const [saved, setSaved] = useState<Review>()
  const [model, setModel] = useState('')
  const [focus, setFocus] = useState<Focus>('framing')
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const view = saved ?? read.data
  const valid = view && matches(view,props)
  const loading = busy || (!view && !read.error)
  const last = valid ? view.latest : null
  const available = valid && view.mode === 'offline' && view.weekly_limit_pct === 10 && view.models.length > 0 &&
    typeof view.catalog_checked_at === 'string' && Number.isFinite(Date.parse(view.catalog_checked_at))
  const selected = available && view.models.some(m => m.slug === model) ? model : ''
  const waiting = last?.status === 'prepared' || last?.status === 'running'
  const topics = {framing:t('Framing','Kadraj'), continuity:t('Continuity','Devamlılık'), motion:t('Motion','Hareket')}
  const statuses = {
    prepared: t('Ready for offline simulation', 'Çevrimdışı denemeye hazır'),
    running: t('Review in progress', 'İnceleme sürüyor'),
    cancelled: t('Review cancelled', 'İnceleme iptal edildi'),
    blocked: last?.source === 'subscription'
      ? t('ChatGPT subscription review blocked', 'ChatGPT aboneliğiyle inceleme durduruldu')
      : t('Offline simulation blocked', 'Çevrimdışı deneme durduruldu'),
    pending: last?.source === 'simulation'
      ? t('Simulated suggestion · No model call', 'Örnek öneri · Model çağrısı yapılmadı')
      : t('ChatGPT suggestion · Awaiting director review', 'ChatGPT önerisi · Yönetmen incelemesini bekliyor'),
  }

  // A lost reply might already have changed the local record. Require a new read before another action.
  async function change(action:'prepare'|'simulate'|'cancel') {
    if (!valid || loading || failed || last?.status === 'running') return
    const preparing = action === 'prepare'
    if (preparing ? !selected || waiting : last?.status !== 'prepared') return
    const body = !preparing && last ? {request_id:last.request_id} : {
      context_id:view.context_id, revision:view.revision, base_version:view.proposal_version,
      catalog_checked_at:view.catalog_checked_at, request_id:crypto.randomUUID(), model:selected, focus,
    }
    setBusy(true)
    try {
      const result = await api<Review>(endpoint + (preparing ? '' : '/' + action), {method:'POST', body:JSON.stringify(body)})
      if (!matches(result,props) || result.catalog_checked_at !== view.catalog_checked_at ||
        result.latest?.request_id !== body.request_id ||
        result.latest.model !== (preparing ? selected : last?.model) ||
        result.latest.focus !== (preparing ? focus : last?.focus) ||
        result.latest.status !== ({prepare:'prepared',cancel:'cancelled',simulate:'pending'} as const)[action] ||
        (action === 'simulate' && result.latest.source !== 'simulation')) throw Error()
      setSaved(result)
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  function refresh() {
    if (failed || !valid) return props.refreshContext()
    setSaved(undefined)
    read.reload()
  }

  return <section data-chatgpt-review aria-labelledby="chatgpt-title" className="border-b border-silver py-5">
    <div className="row flex-wrap justify-between gap-2">
      <h2 id="chatgpt-title">{t('ChatGPT review', 'ChatGPT incelemesi')}</h2>
      <button type="button" className="secondary text-sm" disabled={loading} onClick={refresh}
        aria-label={t('Refresh ChatGPT review', 'ChatGPT incelemesini yenile')}>
        <ArrowClockwiseIcon size={17}/>{t('Refresh', 'Yenile')}
      </button>
    </div>
    <div aria-busy={loading} aria-live="polite">
      <div className="note row mt-1 flex-wrap gap-x-3 text-sm">
        <span className="numbers text-accent">PILOT480 · {props.context.revision}</span>
        <span className="row"><LockKeyIcon size={16}/>{t('Live generation locked', 'Canlı üretim kapalı')}</span>
      </div>
      {failed || read.error || (view && !valid)
        ? <p className="mt-3" role="alert">{t('Refresh to verify the current review before trying again.',
            'Yeniden denemeden önce güncel incelemeyi doğrulamak için yenileyin.')}</p>
        : !view ? <p className="note mt-2">{t('Checking review…','İnceleme kontrol ediliyor…')}</p>
        : <>
          {available && view.catalog_checked_at
            ? <p className="note numbers mt-2 text-sm">
                {t('Pictal weekly limit','Pictal haftalık sınırı')} {language === 'tr' ? '%10' : '10%'}
                {' · '}{t('Catalog checked','Katalog kontrolü')} <time dateTime={view.catalog_checked_at}>
                  {new Date(view.catalog_checked_at).toLocaleString(language,{dateStyle:'medium',timeStyle:'short'})}
                </time>
              </p>
            : <p className="note mt-2">{t('The local catalog or weekly limit could not be verified.',
              'Yerel katalog veya haftalık sınır doğrulanamadı.')}</p>}
          {last && <div className="mt-4 border-l-2 border-accent pl-3" data-review-status={last.status}>
            <p className="font-medium">{statuses[last.status]}</p>
            <p className="note mt-1 break-all text-sm">{view.models.find(m => m.slug === last.model)?.display_name ?? last.model}
              {' · '}{topics[last.focus]}</p>
            {last.correction && <p className="mt-1">{props.labels[last.correction]}</p>}
            {last.status === 'blocked' && <p className="mt-2 text-sm">
              {last.source === 'subscription' ? t(
                'No suggestion was accepted. Studio won’t retry automatically. A new live review needs separate director approval.',
                'Öneri kabul edilmedi. Stüdyo otomatik olarak yeniden denemeyecek. Yeni bir canlı inceleme için yönetmenin ayrıca onay vermesi gerekir.')
                : t('No model was called. Studio won’t retry automatically.',
                  'Model çağrısı yapılmadı. Stüdyo otomatik olarak yeniden denemeyecek.')}
            </p>}
            {available && last.status === 'prepared' && <>
              <p className="note mt-2 text-sm">{t(
                'Use a fixed example for this focus. No model call or credits.',
                'Seçilen odak için sabit bir örnek gösterilir. Model çağrısı ve kredi kullanımı yoktur.')}</p>
              <button type="button" className="primary mt-3 mr-2 text-sm" disabled={loading}
                onClick={() => change('simulate')}>{t('Run offline simulation','Çevrimdışı dene')}</button>
            </>}
            {last.status === 'prepared' && <button type="button" className="secondary mt-3 text-sm"
              disabled={loading} onClick={() => change('cancel')}>{t('Cancel review','İncelemeyi iptal et')}</button>}
            {available && last.status === 'prepared' && <Simulation key={last.request_id} id={last.request_id} busy={loading}/>}
          </div>}
          {available && !waiting && <div className="mt-4 grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
            <label className="min-w-0 text-sm">{t('Review model','İnceleme modeli')}
              <select className="mt-1.5" value={selected} disabled={busy} onChange={e => setModel(e.target.value)}>
                <option disabled value="">{t('Choose a model','Model seçin')}</option>
                {view.models.map(m => <option key={m.slug} value={m.slug}>{m.display_name}</option>)}
              </select>
            </label>
            <label className="min-w-0 text-sm">{t('Review focus','İnceleme odağı')}
              <select className="mt-1.5" value={focus} disabled={busy} onChange={e => setFocus(e.target.value as Focus)}>
                {focuses.map(key => <option key={key} value={key}>{topics[key]}</option>)}
              </select>
            </label>
            <button className="primary min-h-[46px]" type="button" disabled={busy || !selected} onClick={() => change('prepare')}>
              {t('Prepare review','İncelemeyi hazırla')}
            </button>
          </div>}
          {(available || last) && <p className="note mt-3 text-sm">{t(
            'Preparation stays on this Mac. The director makes the final decision.',
            'Hazırlık bu Mac’te kalır. Son karar yönetmendedir.')}</p>}
        </>}
    </div>
  </section>
}
