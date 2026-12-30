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

function matchesPilot(report: AccessReport, pilot: Pilot) {
  if (report?.view !== 'access' || report.version !== 1 || report.pilot_id !== pilot.pilot_id ||
      !/^[a-f0-9]{64}$/.test(report.pilot_id) || report.allowed !== false || report.network !== false ||
      report.max_live_spend_usd !== '0' || !Array.isArray(report.items) ||
      report.items.length !== pilot.variants.length) return false
  if (report.state === 'unavailable') return report.checked_at === null
  if (!report.checked_at || !Number.isFinite(Date.parse(report.checked_at)) ||
      new Date(report.checked_at).toISOString().replace('.000Z', '+00:00') !== report.checked_at ||
      Date.parse(report.checked_at) > Date.now()) return false
  if (report.state === 'stale') return true
  return report.state === 'fresh' && report.items.every((row, i) => {
    const target = pilot.variants[i]
    if (row?.allowed !== false || row.provider !== target.provider || row.model !== target.model ||
        !['verified','authenticated','unverified','denied'].includes(row.access) ||
        !['listed','unknown','missing'].includes(row.catalog)) return false
    if (row.provider === 'higgsfield' && (row.price_usd !== null ||
        (row.access === 'verified') !== (row.reason === 'unlimited_covered') ||
        (row.access === 'verified' && row.catalog !== 'listed'))) return false
    if (row.provider === 'loopling' && row.access === 'verified') return false
    const accountRate = row.price_scope === 'account_rate'
    if (accountRate !== (row.reason === 'account_rate')) return false
    if (accountRate && !((row.provider === 'brioi' && row.access === 'verified') ||
        (row.provider === 'loopling' && row.access === 'authenticated'))) return false
    return row.price_usd === null ? row.price_scope === 'unknown' :
      (row.price_scope === 'public' || accountRate) && row.catalog === 'listed' && typeof row.price_usd === 'string' &&
      /^(?:0|[1-9]\d{0,4})(?:\.\d{1,12})?$/.test(row.price_usd) && Number(row.price_usd) > 0
  })
}

function expiresAt(report: AccessReport) {
  return Date.parse(report.checked_at!) + 15 * 60 * 1000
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

function PilotPreview({modes}: {modes: Record<string, string>}) {
  const {t} = useLanguage()
  const preview = useResource<Pilot>('/api/routes?view=draft')
  const pilot = preview.data
  const [access, setAccess] = useState<AccessReport | 'loading' | 'failed'>()
  // An open preview can outlive the saved check. Expire locally, without polling.
  useEffect(() => {
    if (typeof access !== 'object' || access.state !== 'fresh') return
    const timer = window.setTimeout(() => setAccess(current =>
      current === access ? {...access, state:'stale', items:[]} : current), expiresAt(access) - Date.now())
    return () => window.clearTimeout(timer)
  }, [access])
  if (!pilot) return <Loading {...preview}/>
  if (pilot.view !== 'draft' || pilot.version !== 1 || pilot.synthetic !== true ||
      pilot.allowed !== false || pilot.network !== false || pilot.reference_kind !== 'text' ||
      !Array.isArray(pilot.variants) || pilot.variants.length !== 3 ||
      pilot.variants.some(v => v.allowed !== false)) {
    return <p role="alert">{t('The offline pilot could not be verified.', 'Çevrimdışı pilot doğrulanamadı.')}</p>
  }

  const readAccess = async () => {
    if (access === 'loading') return
    setAccess('loading')
    try {
      const report = await api<AccessReport>('/api/routes?view=access')
      if (!matchesPilot(report, pilot)) setAccess('failed')
      else if (report.state === 'fresh' && expiresAt(report) <= Date.now()) setAccess({...report, state:'stale', items:[]})
      else setAccess(report)
    } catch {
      setAccess('failed')
    }
  }
  const fresh = typeof access === 'object' && access.state === 'fresh' ? access.items : []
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
    spend_not_authorized: t('Spending is not authorized.', 'Harcama izni yok.'),
  }
  const blockers = new Map(pilot.blockers.map(code => [code, [] as string[]]))
  for (const variant of pilot.variants) {
    const row = fresh.find(item => item.provider === variant.provider)
    for (const code of variant.blockers) {
      if ((code === 'catalog_unverified' && row?.catalog === 'listed') ||
          (code === 'account_entitlement_unverified' && row?.access === 'verified') ||
          (code === 'unlimited_unverified' && row?.access === 'verified' && row.reason === 'unlimited_covered')) continue
      const reason = code === 'pricing_unverified' && row?.price_usd ? 'account_quote_required' : code
      blockers.set(reason, [...(blockers.get(reason) ?? []), provider(variant.provider)])
    }
  }
  return <div className="space-y-3 border-t border-silver pt-4">
    <div className="row flex-wrap justify-between">
      <span className="font-medium">{t('Shared prompt · Text only', 'Ortak istem · Yalnızca metin')}</span>
      <span className="note numbers">{pilot.seconds} {t('s', 'sn')} · {pilot.aspect} · {pilot.height}p</span>
    </div>
    <blockquote lang="en" className="border-l-2 border-accent pl-3">{pilot.prompt}</blockquote>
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
        {access === 'loading' && <p>{t('Reading saved checks…', 'Kayıtlı kontroller okunuyor…')}</p>}
        {access === 'failed' && <p role="alert">{t('Cannot verify the saved check. Reopen to try again.',
          'Kayıtlı kontrol doğrulanamadı. Tekrar denemek için kapatıp açın.')}</p>}
        {typeof access === 'object' && <AccessSummary report={access}/>}
        <p className="note">{t('Local records only. Generation and spending remain disabled.',
          'Yalnızca yerel kayıtlar okunur. Üretim ve harcama kapalı.')}</p>
      </div>
    </details>
    <details>
      <summary className="row min-h-11 font-medium hover:text-accent">
        <LockKeyIcon size={18} className="shrink-0"/>
        {t('Why live generation is blocked', 'Canlı üretim neden kapalı?')}
        <CaretDownIcon size={16} className="caret ml-auto shrink-0"/>
      </summary>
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
  const modes: Record<string, string> = {
    standard: t('Standard','Standart'), unlimited: t('Unlimited','Sınırsız'),
    multi_reference: t('Multiple references','Çoklu referans'), text_or_frames: t('Text or frames','Metin veya kare'),
  }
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
      onToggle={e => { if (e.currentTarget.open) setPreviewOpened(true) }}>
      <summary className="row justify-between py-3 hover:text-accent">
        <span>
          <span className="block font-medium">{t('Three-provider pilot preview', 'Üç sağlayıcılı pilot önizlemesi')}</span>
          <span className="note block">{t('Synthetic example independent of the selected project. Nothing is sent.',
            'Seçili yapımdan bağımsız sentetik örnek. Gönderim yapılmaz.')}</span>
        </span>
        <CaretDownIcon size={18} className="caret shrink-0"/>
      </summary>
      {previewOpened && <PilotPreview modes={modes}/>}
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
