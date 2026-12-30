import { useState } from 'react'
import { CaretDownIcon, LockKeyIcon, MagnifyingGlassIcon, PathIcon } from '@phosphor-icons/react'
import { type Application, type Rule, type Route, type Trial, useResource, useMutation } from './api'
import { Action, Alert, Loading } from './shared'
import { useLanguage } from './language'
import englishRules from './rules.en.json'

const ruleById = new Map(englishRules.map(rule => [rule.id, rule]))

function provider(id: string) {
  return id[0].toUpperCase() + id.slice(1)
}

interface Pilot {
  view: 'draft'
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

function PilotPreview({modes}: {modes: Record<string, string>}) {
  const {t} = useLanguage()
  const preview = useResource<Pilot>('/api/routes?view=draft')
  const pilot = preview.data
  if (!pilot) return <Loading {...preview}/>
  if (pilot.view !== 'draft' || pilot.version !== 1 || pilot.synthetic !== true ||
      pilot.allowed !== false || pilot.network !== false || pilot.reference_kind !== 'text' ||
      !Array.isArray(pilot.variants) || pilot.variants.length !== 3 ||
      pilot.variants.some(v => v.allowed !== false)) {
    return <p role="alert">{t('The offline pilot could not be verified.', 'Çevrimdışı pilot doğrulanamadı.')}</p>
  }

  const reasons: Record<string, string> = {
    pilot_panel_binding_required: t('The pilot needs a panel record.', 'Pilotun panel kaydıyla eşleşmesi gerekiyor.'),
    live_status_and_preflight_required: t('A current decision and a preflight check are required.', 'Güncel karar ve işleme özel ön kontrol gerekiyor.'),
    live_transport_disabled: t('Provider connections are disabled.', 'Sağlayıcı bağlantıları kapalı.'),
    generation_not_authorized: t('Generation is not authorized.', 'Üretim izni yok.'),
    catalog_unverified: t('The model catalog is unverified.', 'Model kataloğu doğrulanmadı.'),
    account_entitlement_unverified: t('Account access is unverified.', 'Hesabın erişim hakkı doğrulanmadı.'),
    unlimited_unverified: t('Unlimited coverage is unverified.', 'Unlimited kapsamı doğrulanmadı.'),
    pricing_unverified: t('Pricing is unverified.', 'Tarife doğrulanmadı.'),
    spend_not_authorized: t('Spending is not authorized.', 'Harcama izni yok.'),
  }
  const blockers = new Map(pilot.blockers.map(code => [code, [] as string[]]))
  for (const variant of pilot.variants) {
    for (const code of variant.blockers) {
      blockers.set(code, [...(blockers.get(code) ?? []), provider(variant.provider)])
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
