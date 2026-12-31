import { useEffect, useState } from 'react'
import { CaretDownIcon, LockKeyIcon, MagnifyingGlassIcon, PathIcon } from '@phosphor-icons/react'
import { api, type Application, type Rule, type Route, type Trial, useResource, useMutation } from './api'
import { Action, Alert, Loading } from './shared'
import { useLanguage } from './language'
import englishRules from './rules.en.json'

const ruleById = new Map(englishRules.map(rule => [rule.id, rule]))

function provider(id: string) {
  return id[0].toUpperCase() + id.slice(1)
}

interface Pilot {
  view: 'draft'
  pilot_id: string
  version: number
  synthetic: boolean
  allowed: boolean
  network: boolean
  submissions: number
  max_live_spend_usd: string
  reference_kind: string
  prompt: string
  seconds: number
  height: number
  aspect: string
  blockers: string[]
  variants: Array<Pick<Route, 'provider' | 'model' | 'mode'> & {
    take: number
    model_id: string
    allowed: boolean
    blockers: string[]
  }>
}

interface AccessReport {
  view: 'access'
  version: 1
  pilot_id: string
  state: 'fresh' | 'stale' | 'unavailable'
  checked_at: string | null
  cap_blocked?: string[]
  allowed: false
  network: false
  max_live_spend_usd: '0'
  items: Array<Pick<Route, 'provider' | 'model'> & {
    access: 'verified' | 'authenticated' | 'unverified' | 'denied'
    catalog: 'listed' | 'unknown' | 'missing'
    price_usd: string | null
    price_scope: 'public' | 'account_rate' | 'unknown'
    reason: string
    allowed: false
  }>
}

const accessReasons = new Set(['unavailable', 'not_configured', 'unauthorized', 'invalid_response',
  'model_missing', 'model_unavailable', 'pilot_unsupported', 'public_price', 'account_rate',
  'account_only', 'price_unverified', 'unlimited_covered', 'unlimited_unverified', 'unlimited_unavailable'])

// Keep the provider-specific meaning of a successful check in sync with provider_access._row.
function validCheck(row:AccessReport['items'][number]) {
  const {provider, access, catalog, reason, price_scope, price_usd} = row
  if (Object.keys(row).length !== 8 || !accessReasons.has(reason) ||
      !['verified','authenticated','unverified','denied'].includes(access) ||
      !['listed','unknown','missing'].includes(catalog)) return false
  if (price_usd !== null && (catalog !== 'listed' || typeof price_usd !== 'string' ||
      !/^(?:0|[1-9]\d{0,4})(?:\.\d{1,12})?$/.test(price_usd) || Number(price_usd) <= 0)) return false
  if (price_scope === 'account_rate' || reason === 'account_rate') {
    return price_usd !== null && price_scope === reason && (
      (provider === 'brioi' && access === 'verified') ||
      (provider === 'loopling' && access === 'authenticated'))
  }
  if (price_scope !== (price_usd === null ? 'unknown' : 'public')) return false
  if (provider === 'higgsfield') {
    return price_usd === null && (access === 'verified'
      ? reason === 'unlimited_covered' && catalog === 'listed'
      : access === 'unverified' && reason !== 'unlimited_covered')
  }
  if (reason.startsWith('unlimited_')) return false
  if (provider === 'brioi') {
    const verifiedReason = price_usd ? 'public_price' : 'price_unverified'
    return access !== 'authenticated' && (access === 'verified') === (reason === verifiedReason)
  }
  return provider === 'loopling' && access !== 'verified' &&
    (reason !== 'account_only' || (access === 'authenticated' && price_usd !== null)) &&
    (access !== 'authenticated' || !['not_configured','unauthorized'].includes(reason))
}

function matchesPilot(report: AccessReport, pilot: Pilot) {
  const caps = report?.cap_blocked
  if (report?.view !== 'access' || Object.keys(report).length !== (caps === undefined ? 9 : 10) ||
      report.version !== 1 || report.pilot_id !== pilot.pilot_id ||
      !/^[a-f0-9]{64}$/.test(report.pilot_id) || report.allowed !== false || report.network !== false ||
      report.max_live_spend_usd !== '0' || !Array.isArray(report.items) ||
      report.items.length !== pilot.variants.length) return false
  if (caps !== undefined) {
    if (report.state !== 'fresh' || !Array.isArray(caps) || !caps.length) return false
    const expected = report.items.filter(row => row?.price_scope === 'account_rate' && caps.includes(row.provider))
    if (expected.length !== caps.length || expected.some((row, i) => row.provider !== caps[i])) return false
  }
  if (report.state === 'unavailable') return report.checked_at === null
  if (!report.checked_at || !Number.isFinite(Date.parse(report.checked_at)) ||
      new Date(report.checked_at).toISOString().replace('.000Z', '+00:00') !== report.checked_at ||
      Date.parse(report.checked_at) > Date.now()) return false
  if (report.state === 'stale') return true
  return report.state === 'fresh' && report.items.every((row, i) => {
    const target = pilot.variants[i]
    return row?.allowed === false && row.provider === target.provider && row.model === target.model && validCheck(row)
  })
}

function expiresAt(report: AccessReport) {
  return Date.parse(report.checked_at!) + 15 * 60 * 1000
}

function expired(report:AccessReport):AccessReport {
  return {...report, state:'stale', items:[], cap_blocked:undefined}
}

function AccessSummary({report}: {report: AccessReport}) {
  const {language, t} = useLanguage()
  if (report.state === 'unavailable') return <p className="note">
    {t('No saved check for this pilot.', 'Bu pilot için kayıtlı bir kontrol yok.')}
  </p>
  const time = new Date(report.checked_at!).toLocaleString(language, {dateStyle:'medium', timeStyle:'short', timeZone:'UTC'})
  const access = {
    verified: t('Model access verified', 'Model erişimi doğrulandı'),
    authenticated: t('Account verified, model access pending', 'Hesap doğrulandı, model erişimi belirsiz'),
    unverified: t('Access unverified', 'Erişim doğrulanmadı'),
    denied: t('Access denied', 'Erişim reddedildi'),
  }
  const catalog = {
    listed: t('Listed', 'Katalogda var'),
    missing: t('Missing from catalog', 'Katalogda yok'),
    unknown: t('Catalog unverified', 'Katalog doğrulanmadı'),
  }
  return <div className="note">
    <p>{t('Checked', 'Kontrol zamanı')} <time dateTime={report.checked_at!}>{time} UTC</time></p>
    {report.state === 'stale' ? <p>{t('This check has expired. Access and prices need a new check.',
      'Kontrolün süresi doldu. Erişim ve fiyatlar yeniden doğrulanmalı.')}</p> : <>
      <dl className="divide-y divide-silver">
        {report.items.map(row => <div key={row.provider} className="py-2">
          <dt className="font-medium text-ink">{provider(row.provider)} · {row.model}</dt>
          <dd>{row.provider === 'higgsfield' && row.access === 'verified'
            ? t('Unlimited covers this pilot', 'Bu pilot Unlimited kapsamında')
            : access[row.access]} · {catalog[row.catalog]}</dd>
          {row.reason === 'pilot_unsupported' && <dd>{t('Pilot settings unsupported.', 'Pilot ayarları desteklenmiyor.')}</dd>}
          {row.reason === 'model_unavailable' && <dd>{t('Model unavailable.', 'Model kullanılamıyor.')}</dd>}
          {row.price_usd && <dd className="numbers">{row.price_scope === 'account_rate'
            ? t('Account rate for 5 s', '5 sn için hesap tarifesi')
            : t('Public price for 5 s', '5 sn için genel fiyat')} · {
            t(row.price_usd, row.price_usd.replace('.', ','))} USD</dd>}
          {report.cap_blocked?.includes(row.provider) && <dd className="text-accent">{t(
            'The remaining API key quota cannot cover this 5 s take.',
            'API anahtarının kalan kotası bu 5 saniyelik denemeye yetmiyor.')}</dd>}
          {row.provider !== 'higgsfield' && !row.price_usd && <dd>{t('Public price unavailable.', 'Genel fiyat bilinmiyor.')}</dd>}
        </div>)}
      </dl>
      {report.items.some(item => item.price_scope === 'public') && <p>{t('Account rates may differ from public prices.',
        'Hesap tarifesi genel fiyattan farklı olabilir.')}</p>}
      {report.items.some(item => item.price_scope === 'account_rate') && <p>{t('A separate quote is still required.',
        'Ayrıca fiyat teklifi gerekiyor.')}</p>}
    </>}
  </div>
}

function useRouteModes():Record<string, string> {
  const {t} = useLanguage()
  return {
    standard: t('Standard','Standart'), unlimited: t('Unlimited','Sınırsız'),
    multi_reference: t('Multiple references','Çoklu referans'), text_or_frames: t('Text or frames','Metin veya kare'),
  }
}

const targets = [['higgsfield', 'Seedance 2.5', 'seedance_2_5', 'unlimited'],
  ['brioi', 'HappyWan', 'happywan', 'standard'], ['loopling', 'Kling 4.5', 'kling-4.5', 'text_or_frames']]

export function PilotPreview({submittedPrompt}: {submittedPrompt?:string}) {
  const modes = useRouteModes()
  const {t} = useLanguage()
  const preview = useResource<Pilot>('/api/routes?view=draft')
  const pilot = preview.data
  const [access, setAccess] = useState<AccessReport | 'loading' | 'failed'>()
  // An open preview can outlive the saved check. Expire locally, without polling.
  useEffect(() => {
    if (typeof access !== 'object' || access.state !== 'fresh') return
    const expire = () => {
      if (expiresAt(access) <= Date.now() || Date.parse(access.checked_at!) > Date.now()) {
        setAccess(current => current === access ? expired(access) : current)
      }
    }
    const timer = window.setTimeout(expire, expiresAt(access) - Date.now())
    document.addEventListener('visibilitychange', expire)
    window.addEventListener('pageshow', expire)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', expire)
      window.removeEventListener('pageshow', expire)
    }
  }, [access])
  if (!pilot) return <Loading {...preview}/>
  if (pilot.view !== 'draft' || pilot.version !== 1 || pilot.synthetic !== true ||
      pilot.allowed !== false || pilot.network !== false || pilot.reference_kind !== 'text' ||
      pilot.max_live_spend_usd !== '0' || pilot.submissions !== 0 || pilot.seconds !== 5 ||
      pilot.height !== 480 || pilot.aspect !== '16:9' || !Array.isArray(pilot.blockers) ||
      typeof pilot.prompt !== 'string' || !pilot.prompt.trim() ||
      (submittedPrompt !== undefined && pilot.prompt !== submittedPrompt) ||
      !Array.isArray(pilot.variants) || pilot.variants.length !== 3 ||
      pilot.variants.some((v,i) => v?.allowed !== false || !Array.isArray(v.blockers) || v.take !== i+1 ||
        v.provider !== targets[i][0] || v.model !== targets[i][1] ||
        v.model_id !== targets[i][2] || v.mode !== targets[i][3])) {
    return <p role="alert">{t('The offline pilot could not be verified.', 'Çevrimdışı pilot doğrulanamadı.')}</p>
  }

  const readAccess = async () => {
    if (access === 'loading') return
    setAccess('loading')
    try {
      const report = await api<AccessReport>('/api/routes?view=access')
      if (!matchesPilot(report, pilot)) setAccess('failed')
      else if (report.state === 'fresh' && expiresAt(report) <= Date.now()) setAccess(expired(report))
      else setAccess(report)
    } catch {
      setAccess('failed')
    }
  }
  const fresh = typeof access === 'object' && access.state === 'fresh' && expiresAt(access) > Date.now()
    ? access : undefined
  const reasons: Record<string, string> = {
    pilot_panel_binding_required: t('The pilot needs a current shooting release.', 'Pilot için güncel çekim kararı gerekiyor.'),
    live_status_and_preflight_required: t('A current decision and a preflight check are required.', 'Güncel karar ve işleme özel ön kontrol gerekiyor.'),
    live_transport_disabled: t('Live generation is disabled.', 'Canlı üretim kapalı.'),
    generation_not_authorized: t('Generation is not authorized.', 'Üretim izni yok.'),
    catalog_unverified: t('The model catalog is unverified.', 'Model kataloğu doğrulanmadı.'),
    account_entitlement_unverified: t('Model access for this account is unverified.', 'Bu hesapla modele erişim doğrulanmadı.'),
    unlimited_unverified: t('Unlimited coverage is unverified.', 'Unlimited kapsamı doğrulanmadı.'),
    pricing_unverified: t('Pricing is unverified.', 'Tarife doğrulanmadı.'),
    account_quote_required: t('An account-specific quote is required.', 'Hesaba özel fiyat teklifi gerekiyor.'),
    account_rate_unverified: t('Account pricing is unverified.', 'Hesap tarifesi doğrulanmadı.'),
    cap_blocked: t('The remaining API key quota is too low for this take.', 'Bu deneme için API anahtarının kalan kotası yetersiz.'),
    capacity_unverified: t('Available generation capacity needs a fresh check.', 'Kullanılabilir üretim kapasitesi yeniden kontrol edilmeli.'),
    pilot_unsupported: t('Pilot settings unsupported.', 'Pilot ayarları desteklenmiyor.'),
    model_unavailable: t('Model unavailable.', 'Model kullanılamıyor.'),
    model_missing: t('Model missing from this catalog or account.', 'Model bu katalogda veya hesapta bulunamadı.'),
    unlimited_unavailable: t('Unlimited is unavailable.', 'Unlimited kullanılamıyor.'),
    spend_not_authorized: t('Spending is not authorized.', 'Harcama izni yok.'),
  }
  const blockers = new Map(pilot.blockers.map(code => [code, [] as string[]]))
  blockers.set('capacity_unverified', [])
  for (const variant of pilot.variants) {
    const row = fresh?.items.find(item => item.provider === variant.provider)
    const required = [...variant.blockers]
    if (fresh?.cap_blocked?.includes(variant.provider)) required.push('cap_blocked')
    if (row?.price_scope === 'public') required.push('account_rate_unverified')
    if (row && ['model_missing','pilot_unsupported','model_unavailable'].includes(row.reason)) required.push(row.reason)
    for (const code of required) {
      if ((code === 'catalog_unverified' && row?.catalog === 'listed') ||
          (code === 'account_entitlement_unverified' && row?.access === 'verified') ||
          (code === 'unlimited_unverified' && row?.access === 'verified' && row.reason === 'unlimited_covered')) continue
      const reason = code === 'pricing_unverified' && row?.price_usd ? 'account_quote_required'
        : code === 'unlimited_unverified' && row?.reason === 'unlimited_unavailable' ? 'unlimited_unavailable' : code
      blockers.set(reason, [...(blockers.get(reason) ?? []), provider(variant.provider)])
    }
  }
  const status = access === 'loading' ? <p>{t('Reading saved checks…', 'Kayıtlı kontroller okunuyor…')}</p>
    : access === 'failed' ? <p role="alert">{t('Cannot verify the saved check. Reopen to try again.',
      'Kayıtlı kontrol doğrulanamadı. Tekrar denemek için kapatıp açın.')}</p> : null
  return <div className="space-y-3 border-t border-silver pt-4">
    <div className="row flex-wrap justify-between">
      <span className="font-medium">{t('Shared prompt · Text only', 'Ortak istem · Yalnızca metin')}</span>
      <span className="note numbers">{pilot.seconds} {t('s', 'sn')} · {pilot.aspect} · {pilot.height}p</span>
    </div>
    {submittedPrompt === undefined &&
      <blockquote lang="en" className="border-l-2 border-accent pl-3">{pilot.prompt}</blockquote>}
    <ol className="divide-y divide-silver" aria-label={t('Planned takes', 'Planlanan çekimler')}>
      {pilot.variants.map(v => <li key={v.take} className="grid grid-cols-[auto_1fr] gap-3 py-2">
        <span className="numbers text-accent">T{String(v.take).padStart(2, '0')}</span>
        <div className="min-w-0">
          <p className="font-medium">{provider(v.provider)} · {v.model}</p>
          <p className="note break-words">{v.model_id} · {modes[v.mode] ?? v.mode}</p>
        </div>
      </li>)}
    </ol>
    <details data-provider-access onToggle={e => { if (e.currentTarget.open) void readAccess() }}>
      <summary className="row min-h-11 font-medium hover:text-accent">
        <MagnifyingGlassIcon size={18} className="shrink-0"/>
        {t('Provider access and pricing', 'Sağlayıcı erişimi ve fiyatlar')}
        <CaretDownIcon size={16} className="caret ml-auto shrink-0"/>
      </summary>
      <div aria-live="polite" className="space-y-2 pb-3">
        {status}
        {typeof access === 'object' && <AccessSummary report={access}/>}
        <p className="note">{t('Local records only. Generation and spending remain disabled.',
          'Yalnızca yerel kayıtlar okunur. Üretim ve harcama kapalı.')}</p>
      </div>
    </details>
    <details data-provider-blockers onToggle={e => { if (e.currentTarget.open) void readAccess() }}>
      <summary className="row min-h-11 font-medium hover:text-accent">
        <LockKeyIcon size={18} className="shrink-0"/>
        {t('Why live generation is blocked', 'Canlı üretim neden kapalı?')}
        <CaretDownIcon size={16} className="caret ml-auto shrink-0"/>
      </summary>
      {status}
      <ul className="note list-disc space-y-1 pl-5 pb-3">
        {Array.from(blockers, ([code, names]) => <li key={code}>
          {names.length > 0 && names.length < pilot.variants.length && <span className="text-ink">{names.join(', ')} · </span>}
          {reasons[code] ?? t('An additional check is pending.', 'Ek kontrol bekleniyor.')}
        </li>)}
      </ul>
    </details>
  </div>
}

export function Routes({base, attempt, initial}: {base: string; attempt: number; initial: Trial[]}) {
  const {t, submission} = useLanguage()
  const modes = useRouteModes()
  const tariffs: Record<string, string> = {
    output_plus_reference: t('Output and reference video duration','Çıktı ve video referansının süresi'),
    seconds: t('Output duration','Çıktı süresi'),
    route_quote: t('Route quote','Rotaya özel teklif'),
    seconds_or_tokens: t('Seconds or tokens','Saniye veya token'),
    subscription: t('Included in subscription','Abonelik kapsamında'),
  }
  const states: Record<string, string> = {
    dry_run: t('Dry run','Prova'), claimed: t('Reserved','Ayrıldı'), uncertain: t('Uncertain','Belirsiz'),
    sent: t('Sent','Gönderildi'), running: t('Running','Sürüyor'), failed: t('Failed','Başarısız'),
    completed: t('Complete','Tamamlandı'),
  }
  const routes = useResource<Route[]>('/api/routes')
  const [previewOpened, setPreviewOpened] = useState(false)
  const [selected, setSelected] = useState<number>()
  const [trials, setTrials] = useState(initial)
  const mutation = useMutation<Trial>(base + '/simulate', attempt)
  if (!routes.data) return <Loading {...routes}/>
  const index = selected ?? routes.data.findIndex(r => r.provider === 'brioi' && r.origin === 'M3')
  const route = routes.data[index]
  return <section className="surface">
    <details data-pilot-preview className="mb-6 rounded-md bg-silver/20 px-4"
      onToggle={e => { setPreviewOpened(e.currentTarget.open) }}>
      <summary className="row justify-between py-3 hover:text-accent">
        <span>
          <span className="block font-medium">{t('Three-provider pilot preview', 'Üç sağlayıcılı pilot önizlemesi')}</span>
          <span className="note block">{t('Synthetic example independent of the selected project. Nothing is sent.',
            'Seçili yapımdan bağımsız sentetik örnek. Gönderim yapılmaz.')}</span>
        </span>
        <CaretDownIcon size={18} className="caret shrink-0"/>
      </summary>
      {previewOpened && <PilotPreview/>}
    </details>
    <h2>{t('Route test', 'Rota provası')} · {submission(attempt)}</h2>
    <p className="note mt-2">{t(
      'Test a route locally with sample rates. No request goes to a provider. Spending limit is 0 USD.',
      'Sağlayıcıya istek gönderilmez. Örnek tarifeler yalnız hesaplama testi içindir. Harcama sınırı 0 USD.')}</p>
    <form className="my-5 space-y-4" onSubmit={e => {
      e.preventDefault()
      if (mutation.pending || !route || route.origin !== 'M3') return
      const {model, height, mode} = route
      mutation.submit({model, height, mode}, trial =>
        setTrials([trial, ...trials.filter(item => item.trial_id !== trial.trial_id)]))
    }}>
      <div className="space-y-2">
        <label htmlFor="route">{t('Provider and model', 'Sağlayıcı ve model')}</label>
        <select id="route" name="route" value={index} disabled={mutation.pending} onChange={e => {
          setSelected(Number(e.target.value))
          mutation.clearError()
        }}>
          <option disabled value={-1}>{t('Choose a route','Rota seç')}</option>
          {routes.data.map((r, i) => <option key={i} value={i} disabled={r.origin !== 'M3'}>
            {provider(r.provider)} · {r.model} · {r.height}p{r.origin !== 'M3' && t(' · Catalog pending',' · Katalog bekleniyor')}
          </option>)}
        </select>
      </div>
      {route && <dl className="note grid grid-cols-[auto_1fr] gap-x-5 gap-y-1.5 rounded-md bg-silver/20 p-4">
        <dt>{t('Mode','Mod')}</dt><dd className="text-ink">{modes[route.mode]}</dd>
        <dt>{t('Pricing','Hesaplama')}</dt><dd className="text-ink">{tariffs[route.pricing]}</dd>
      </dl>}
      <Alert message={mutation.error?.message}/>
      <Action disabled={!route || mutation.pending || route.origin !== 'M3'}>
        <PathIcon size={20}/>{mutation.pending ? t('Testing…','İşleniyor…') : t('Run test','Provayı çalıştır')}
      </Action>
    </form>
    <div className="border-t border-silver pt-5" aria-live="polite">
      <h3>{t('Test history','Prova geçmişi')}</h3>
      {!trials.length && <p className="note mt-2">{t('Run a test to see its job and trial details here.','İlk provadan sonra iş ve deneme kayıtları burada görünür.')}</p>}
      <div className="divide-y divide-silver">
        {trials.map(trial => <details className="py-3" key={trial.trial_id} data-trial-id={trial.trial_id}>
          <summary className="row justify-between">
            <div>
              <span className="font-medium">{provider(trial.provider)} · {trial.model}</span>
              <p className="note">{states[trial.state] ?? trial.state} · {trial.height}p · {modes[trial.mode]}</p>
            </div>
            <CaretDownIcon className="caret shrink-0" size={16}/>
          </summary>
          <dl className="note mt-3 space-y-2 rounded-md bg-silver/20 p-4">
            <div><dt>{t('Sample estimate','Örnek tahmin')}</dt><dd className="numbers text-ink">{trial.estimate == null ? t('Unknown','Bilinmiyor') : trial.estimate + ' USD'}</dd></div>
            <div><dt>{t('Job ID','İş kimliği')}</dt><dd className="numbers break-all text-ink">{trial.job_id}</dd></div>
            <div><dt>{t('Trial ID','Deneme kimliği')}</dt><dd className="numbers break-all text-ink">{trial.trial_id}</dd></div>
            <div><dt>{t('Idempotency key','Tekrar anahtarı')}</dt><dd className="numbers break-all text-ink">{trial.replay_key ?? t('None','Yok')}</dd></div>
          </dl>
        </details>)}
      </div>
    </div>
  </section>
}

const fields = [
  ['question','Question','Kontrol sorusu'], ['method','Method','Yöntem'], ['proof','Evidence','Kanıt'],
  ['accept','Acceptance criteria','Kabul koşulu'], ['verify','Verification','Doğrulama'],
] as const

export function Rules({application}: {application: Application}) {
  const {t, language, submission} = useLanguage()
  const rules = useResource<Rule[]>('/api/rules')
  const [query, setQuery] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  if (!rules.data) return <Loading {...rules}/>
  const active = new Set(application.active)
  // The server owns the catalog, ordering and activation. Only presentation
  // text comes from the English translation, joined by the stable rule ID.
  const catalog = rules.data.map(r => language === 'en' ? ruleById.get(r.id) ?? r : r)
  const lower = (s: string) => s.toLocaleLowerCase(language)
  const matches = catalog.filter(r => (!activeOnly || active.has(r.id)) &&
    lower([r.id, r.title, ...fields.map(([key]) => r[key])].join(' ')).includes(lower(query.trim())))
  return <section className="surface">
    <h2>{t('Rules','Kurallar')} · {submission(application.attempt)}</h2>
    <p className="note mt-1">{t(`${active.size} of ${catalog.length} rules apply to this submission.`, `${catalog.length} kuralın ${active.size} tanesi bu başvuruda etkin.`)}</p>
    <label htmlFor="search" className="mb-2 mt-5">{t('Search rules','Kural ara')}</label>
    <div className="relative">
      <MagnifyingGlassIcon size={20} className="absolute left-3 top-3 text-ink/75"/>
      <input type="search" id="search" className="pl-10" placeholder={t('Rule number or keyword','Kural numarası veya anahtar kelime')}
        value={query} onChange={e => setQuery(e.target.value)}/>
    </div>
    <div className="row my-4 flex-wrap justify-between">
      <label className="row cursor-pointer font-normal">
        <input type="checkbox" className="size-4 accent-carriage" checked={activeOnly} onChange={e => setActiveOnly(e.target.checked)}/>
        {t('Active rules only','Yalnız etkin kurallar')}
      </label>
      <span className="numbers text-ink/75" aria-live="polite">{matches.length} {t(matches.length === 1 ? 'result' : 'results','sonuç')}</span>
    </div>
    {!matches.length && <p className="note">{t('No matches. Try another search or clear the filter.', 'Eşleşme yok. Aramayı değiştir veya filtreyi kaldır.')}</p>}
    {matches.map(rule => <details key={rule.id} data-rule-id={rule.id} className="border-t border-silver">
      <summary className="row gap-3 py-4 hover:text-carriage">
        <span className={`numbers shrink-0 rounded px-2 py-1 ${active.has(rule.id) ? 'bg-silver/25 text-ink' : 'text-ink/70'}`}>{rule.id}</span>
        <span className="font-medium">{rule.title}
          {!active.has(rule.id) && <span className="note block font-normal">{t('Inactive for this submission','Bu başvuruda etkin değil')}</span>}
        </span>
        <CaretDownIcon className="caret ml-auto shrink-0" size={16}/>
      </summary>
      <dl className="space-y-3 pb-5">
        {fields.map(([key, en, tr]) => <div key={key}>
          <dt className="font-medium">{t(en, tr)}</dt>
          <dd className="note">{rule[key]}</dd>
        </div>)}
      </dl>
    </details>)}
  </section>
}
