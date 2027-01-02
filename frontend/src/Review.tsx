import { useEffect, useState } from 'react'
import { CaretDownIcon, ClipboardTextIcon, LockKeyIcon, MagnifyingGlassIcon, PathIcon } from '@phosphor-icons/react'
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
    request_sha256: string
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

function validTimestamp(value:string|null) {
  return typeof value === 'string' && Date.parse(value) <= Date.now() &&
    new Date(value).toISOString().slice(0, 19) + '+00:00' === value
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
  if (!validTimestamp(report.checked_at)) return false
  if (report.state === 'stale') return true
  return report.state === 'fresh' && report.items.every((row, i) => {
    const target = pilot.variants[i]
    return row?.allowed === false && row.provider === target.provider && row.model === target.model && validCheck(row)
  })
}

type CheckTime = Pick<AccessReport, 'checked_at'|'state'>

// A hidden tab can miss its timer. Recheck when it returns, without polling.
function useExpired(report?:CheckTime) {
  const [expired, setExpired] = useState<CheckTime>()
  const start = Date.parse(report?.checked_at ?? '')
  const end = start + 15 * 60 * 1000
  useEffect(() => {
    if (report?.state !== 'fresh' || !Number.isFinite(start)) return
    const recheck = () => {
      if (Date.now() >= end || Date.now() < start) setExpired(report)
    }
    const timer = window.setTimeout(() => setExpired(report), end - Date.now())
    document.addEventListener('visibilitychange', recheck)
    window.addEventListener('pageshow', recheck)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', recheck)
      window.removeEventListener('pageshow', recheck)
    }
  }, [report, start, end])
  return report?.state === 'fresh' && (expired === report || Date.now() < start || Date.now() >= end)
}

// Kling is covered by an authenticated Loopling key when the exact pilot
// card is available. Key quota and current generation capacity are separate.
function coveredByKey(row: AccessReport['items'][number]) {
  return row.provider === 'loopling' && row.model === 'Kling 4.5' && row.access === 'authenticated' &&
    row.catalog === 'listed' && row.price_usd !== null && ['account_only', 'account_rate'].includes(row.reason)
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
            : coveredByKey(row) ? t('Covered by API key', 'API anahtarı kapsamında')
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

function ApprovalChecklist({pilot}: {pilot:Pilot}) {
  const {t} = useLanguage()
  const [open, setOpen] = useState(false)
  return <details data-pilot-checklist onToggle={e => setOpen(e.currentTarget.open)}>
    <summary className="row min-h-11 font-medium hover:text-accent">
      <ClipboardTextIcon size={18} className="shrink-0"/>
      {t('Pilot approval checklist', 'Pilot onay listesi')}
      <CaretDownIcon size={16} className="caret ml-auto shrink-0"/>
    </summary>
    {open && <div className="space-y-3 border-l-2 border-silver pb-2 pl-4">
      <Preparation pilot={pilot}/>
      <div className="row flex-wrap justify-between gap-x-4">
        <div className="row flex-wrap gap-x-4 text-sm font-medium text-accent">
          <a href="#pilot-rehearsal" className="py-2 underline underline-offset-4">{t('Offline rehearsal','Çevrimdışı prova')}</a>
          <a href="#pilot-videos" className="py-2 underline underline-offset-4">{t('Pilot results','Pilot sonuçları')}</a>
        </div>
        <button type="button" disabled className="secondary"><LockKeyIcon/>{t('Production locked','Üretim kapalı')}</button>
      </div>
    </div>}
  </details>
}

interface PreparationReport extends Pick<AccessReport, 'version'|'pilot_id'|'allowed'|'network'|'max_live_spend_usd'|'state'|'checked_at'> {
  view:'preparation'; work:string; plan:string; revision:string; submissions:0
  review:'awaiting_human_review'|'unverified'; release:'unverified'
  items:Array<{
    provider:string; model:string; request_sha256:string
    access:'unlimited'|'model_list'|'catalog_key'|'unverified'
    quote:'zero_credit_quote'|'public_estimate'|'account_rate'|'unverified'
    price_usd:string|null; required_headroom_usd:string|null
    limit:'insufficient'|'unverified'|'not_applicable'
  }>
  total_usd:string|null; headroom_usd:string|null
}

// Preserve fractional cents. Round each provider up separately before adding key requirements.
function amount(value:string|null) {
  if (typeof value !== 'string' || !/^(?:0|[1-9]\d{0,5})(?:\.\d{1,12})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole + fraction.padEnd(12, '0'))
}

function matchesPreparation(data:PreparationReport, pilot:Pilot) {
  if (data?.view !== 'preparation' || Object.keys(data).length !== 17 || data.version !== 1 ||
      data.pilot_id !== pilot.pilot_id || data.work !== 'demo-D01-S04' || data.plan !== 'PILOT480' ||
      data.revision !== 'v2' || data.allowed !== false || data.network !== false || data.submissions !== 0 ||
      data.max_live_spend_usd !== '0' || data.release !== 'unverified' ||
      !['awaiting_human_review','unverified'].includes(data.review) ||
      !['fresh','stale','unavailable'].includes(data.state) ||
      !Array.isArray(data.items) || data.items.length !== pilot.variants.length) return false
  if (data.state === 'unavailable') {
    if (data.checked_at !== null) return false
  } else if (!validTimestamp(data.checked_at)) return false

  const cent = 10000000000n
  let total = 0n, required = 0n
  for (const [i, row] of data.items.entries()) {
    const variant = pilot.variants[i]
    if (!row || Object.keys(row).length !== 8 || variant.provider !== row.provider ||
        variant.model !== row.model || variant.request_sha256 !== row.request_sha256 ||
        !/^[a-f0-9]{64}$/.test(row.request_sha256)) return false
    if (data.state !== 'fresh' && (row.access !== 'unverified' || row.quote !== 'unverified')) return false
    if (i === 0) {
      if (!['unlimited','unverified'].includes(row.access) ||
          !['zero_credit_quote','unverified'].includes(row.quote) ||
          (row.quote === 'zero_credit_quote' && row.access !== 'unlimited') ||
          row.limit !== 'not_applicable' || row.price_usd !== null || row.required_headroom_usd !== null) return false
      continue
    }
    const access = i === 1 ? 'model_list' : 'catalog_key'
    if (row.access !== 'unverified' && row.access !== access) return false
    if (row.quote === 'unverified') {
      if (row.price_usd !== null || row.required_headroom_usd !== null || row.limit !== 'unverified') return false
      continue
    }
    if (row.access !== access || !['insufficient', 'unverified'].includes(row.limit) ||
        (row.quote !== 'account_rate' && !(i === 1 && row.quote === 'public_estimate'))) return false
    const rate = amount(row.price_usd)
    if (!rate || rate >= 100_000n * 10n ** 12n) return false
    const minimum = (rate + cent - 1n) / cent * cent
    if (amount(row.required_headroom_usd) !== minimum || !/\.\d{2}$/.test(row.required_headroom_usd!)) return false
    total += rate
    required += minimum
  }
  return data.items.every(row => row.quote !== 'unverified')
    ? amount(data.total_usd) === total && amount(data.headroom_usd) === required && /\.\d{2}$/.test(data.headroom_usd!)
    : data.total_usd === null && data.headroom_usd === null
}

function Preparation({pilot}: {pilot:Pilot}) {
  const {t} = useLanguage()
  const {data, error} = useResource<PreparationReport>('/api/routes?view=preparation')
  const stale = useExpired(data)
  if (!error && !data) return <p role="status">{t('Reading the checklist…', 'Onay listesi okunuyor…')}</p>
  if (!data || !matchesPreparation(data, pilot)) return <p className="note" role="alert">{t(
    'Could not verify this checklist. Close and reopen it to retry.',
    'Bu onay listesi doğrulanamadı. Yeniden denemek için kapatıp açın.')}</p>
  const price = (value:string) => t(value, value.replace('.', ',')) + ' USD'
  const quotes = {
    zero_credit_quote:t('Zero-credit quote','Sıfır kredilik teklif'),
    public_estimate:t('Public estimate','Genel tahmin'),
    account_rate:t('Account rate','Hesap tarifesi'),
    unverified:t('Quote pending','Teklif bekleniyor'),
  }
  const grants = {
    unlimited:t('Unlimited','Unlimited'), model_list:t('Listed for this key','Anahtarın model listesinde'),
    catalog_key:t('Covered by API key','API anahtarı kapsamında'), unverified:t('Access unverified','Erişim doğrulanmadı'),
  }
  const current = data.state === 'fresh' && !stale
  const checks: Record<string, string> = {
    higgsfield: t('Verify Unlimited coverage at zero credits. Keep paid fallback off.',
      'Sıfır kredilik Unlimited teklifini doğrulayın. Ücretli geçişi kapalı tutun.'),
    brioi: t('No price lock. Verify Budget-only routing with no fallback. Check that the hard cap matches the pilot limit and the full quota is unused.',
      'Fiyat sabitlenemiyor. Yalnızca Budget grubunu kullanın ve diğer gruplara geçişi kapalı tutun. Anahtarın harcama sınırının pilot limitiyle eşleştiğini ve kotanın hiç kullanılmadığını doğrulayın.'),
    loopling: t('Check a fresh MCP quote for one clip against the remaining quota on the dedicated pilot key.',
      'Tek klip için güncel MCP teklifini pilota ayrılan anahtarın kalan kotasıyla karşılaştırın.'),
  }
  return <div className="space-y-3 text-sm">
    <p>{data.review === 'awaiting_human_review'
      ? t('The archived v2 record shows a pending review and no shooting release.', 'Arşivdeki v2 kaydında inceleme beklemede ve çekim izni yok.')
      : t('Review and shooting release for v2 are unverified.', 'v2 için inceleme ve çekim izni doğrulanmadı.')}</p>
    <p className="note">{t('13.2 · The v2 mapping test allows zero jobs and no spending. Under 16.5, a change to the budget needs a new review.',
      '13.2 · v2 eşleme testinde üretim ve harcama sınırı sıfırdır. 16.5 uyarınca bütçe değişirse yeni inceleme gerekir.')}</p>
    {!current
      ? <p className="note">{t('No current provider checks. Reopen after a local refresh.',
        'Güncel sağlayıcı kontrolü yok. Yerel yenilemeden sonra tekrar açın.')}</p>
      : <p className="note numbers">{t('Local checks expire','Yerel kontrolün bitişi')} · {
          new Date(Date.parse(data.checked_at!) + 15 * 60 * 1000).toISOString().slice(11, 19)} UTC</p>}
    <p>{t('The private director sheet for this pilot on this Mac shows approved limits, key usage and Loopling quote status.',
      'Onaylanan limitleri, anahtar kullanımını ve Loopling teklifinin durumunu bu Mac’teki özel yönetmen dosyasından kontrol edin.')}</p>
    <ol className="divide-y divide-silver border-y border-silver" aria-label={t('Required checks by take','Çekim bazında gerekli kontroller')}>
      {pilot.variants.map(({provider: id, model, take}, index) => {
        const row = current ? data.items[index] : null
        return <li key={id} className="grid grid-cols-[auto_1fr] gap-3 py-3" data-preparation-provider={id}>
          <span className="numbers text-accent">T{String(take).padStart(2, '0')}</span>
          <div className="min-w-0 space-y-1">
            <p className="font-medium">{provider(id)} · {model}{id === 'brioi' && ' Budget'}</p>
            <p>{checks[id]}</p>
            {row && <>
              <p className="numbers note">{grants[row.access]} · {quotes[row.quote]}{row.price_usd && ' · ' + price(row.price_usd)}
                {row.required_headroom_usd && <> · {t('Required quota','Gerekli kota')} {price(row.required_headroom_usd)}</>}</p>
              {row.limit !== 'not_applicable' && <p className={row.limit === 'insufficient' ? 'text-accent' : 'note'}>
                {row.limit === 'insufficient' ? t('Insufficient key quota','Anahtar kotası yetersiz') :
                  t('Quota check in private sheet','Kota kontrolü özel dosyada')}</p>}
            </>}
          </div>
        </li>
      })}
    </ol>
    {current && <>
      {data.total_usd && data.headroom_usd && <p className="numbers font-medium">
        {t('Estimated total','Tahmini toplam')} {price(data.total_usd)} · {t('Required quota across keys','Anahtarlar için toplam gerekli kota')} {price(data.headroom_usd)}
      </p>}
      <p className="note">{t('Required quota is the minimum available balance each key needs at the estimated rate.',
        'Gerekli kota, tahmini tarifeye göre her anahtarda bulunması gereken en düşük kullanılabilir tutardır.')}</p>
    </>}
    <p>{t('10.1 · Kling audio is always on. Review muted and log any audio. Audio use and delivery require separate approval.',
      '10.1 · Kling her zaman ses üretir. Sesi kapatarak inceleyin ve varsa sesi kayda geçirin. Ses kullanımı ve teslimi ayrı onay gerektirir.')}</p>
    <p className="note">{t('Before each take, check capacity and pricing, obtain final director approval and run preflight.',
      'Her çekimden önce kapasiteyi ve fiyatı doğrulayın, yönetmenin nihai onayını alın ve ön kontrolü çalıştırın.')}</p>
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
  const report = typeof access === 'object' ? access : undefined
  const expired = useExpired(report)
  if (!pilot) return <Loading {...preview}/>
  if (pilot.view !== 'draft' || pilot.version !== 1 || pilot.synthetic !== true ||
      pilot.allowed !== false || pilot.network !== false || pilot.reference_kind !== 'text' ||
      !/^[a-f0-9]{64}$/.test(pilot.pilot_id) || pilot.max_live_spend_usd !== '0' || pilot.submissions !== 0 || pilot.seconds !== 5 ||
      pilot.height !== 480 || pilot.aspect !== '16:9' || !Array.isArray(pilot.blockers) ||
      typeof pilot.prompt !== 'string' || !pilot.prompt.trim() ||
      (submittedPrompt !== undefined && pilot.prompt !== submittedPrompt) ||
      !Array.isArray(pilot.variants) || pilot.variants.length !== 3 ||
      pilot.variants.some((v,i) => v?.allowed !== false || !/^[a-f0-9]{64}$/.test(v.request_sha256) || !Array.isArray(v.blockers) || v.take !== i+1 ||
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
      else setAccess(report)
    } catch {
      setAccess('failed')
    }
  }
  const fresh = !expired && report?.state === 'fresh' ? report : undefined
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
          (code === 'account_entitlement_unverified' && row && (row.access === 'verified' || coveredByKey(row))) ||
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
    {submittedPrompt !== undefined && <ApprovalChecklist pilot={pilot}/>}
    <details data-provider-access onToggle={e => { if (e.currentTarget.open) void readAccess() }}>
      <summary className="row min-h-11 font-medium hover:text-accent">
        <MagnifyingGlassIcon size={18} className="shrink-0"/>
        {t('Provider access and pricing', 'Sağlayıcı erişimi ve fiyatlar')}
        <CaretDownIcon size={16} className="caret ml-auto shrink-0"/>
      </summary>
      <div aria-live="polite" className="space-y-2 pb-3">
        {status}
        {report && <AccessSummary report={expired ? {...report, state:'stale', items:[], cap_blocked:undefined} : report}/>}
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
