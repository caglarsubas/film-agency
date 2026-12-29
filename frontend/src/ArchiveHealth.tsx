import { useEffect, useRef, useState } from 'react'
import { CheckCircleIcon, HardDrivesIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { api, RequestError } from './api'
import { names, type Provider } from './comparisonLabels'
import { useLanguage } from './language'
import './archiveHealth.css'

const sources = ['catalog', 'drafts', 'takes'] as const
type Source = typeof sources[number]
type Counts = {verified:number; verified_bytes:number; missing:number; changed:number; unreadable:number}
type Report = {
  source:Source; allowed:false; checked_at:number; invalid_receipts:number; untracked:number
  providers: Record<Provider|'other', Counts>
}
type Result = {state:'idle'} | {state:'checking'} | {state:'stopped'} | {state:'error'; busy:boolean} | {state:'done'; data:Report}

const issues = (c: Counts) => c.missing + c.changed + c.unreadable
const size = (bytes: number, language: string) => {
  const unit = bytes >= 1e9 ? 1e9 : bytes >= 1e6 ? 1e6 : bytes >= 1e3 ? 1e3 : 1
  return new Intl.NumberFormat(language, {maximumFractionDigits:2}).format(bytes / unit)
    + ' ' + (unit === 1e9 ? 'GB' : unit === 1e6 ? 'MB' : unit === 1e3 ? 'KB' : 'B')
}

function HealthReport({data}: {data:Report}) {
  const {language, t} = useLanguage()
  const stamp = new Date(data.checked_at * 1000)
  const labels = {...names, other:t('No provider label','Sağlayıcı etiketi yok')}
  const groups = (Object.keys(labels) as (keyof typeof labels)[]).filter(key => {
    const counts = data.providers[key]
    return counts.verified || issues(counts)
  })
  const totals = Object.values(data.providers).reduce((a, c) => ({
    verified:a.verified+c.verified, verified_bytes:a.verified_bytes+c.verified_bytes,
    missing:a.missing+c.missing, changed:a.changed+c.changed, unreadable:a.unreadable+c.unreadable,
  }), {verified:0, verified_bytes:0, missing:0, changed:0, unreadable:0})
  const attention = issues(totals) + data.invalid_receipts + data.untracked
  const metrics = {
    verified:t('Verified','Doğrulandı'), missing:t('Missing','Eksik'), changed:t('Changed','Değişmiş'),
    unreadable:t('Unreadable','Okunamıyor'), invalid_receipts:t('Invalid receipts','Geçersiz makbuz'),
    untracked:t('No receipt','Makbuzsuz'),
  }
  return <>
    <div className="health-line">
      <span role="status" className="row font-medium">
        {attention ? <><WarningCircleIcon size={18}/>{t('Needs review','Kontrol gerekli')}</>
          : totals.verified ? <><CheckCircleIcon size={18}/>{t('All checked files match','Kontrol edilen tüm dosyalar eşleşti')}</>
          : t('No records','Kayıt yok')}
      </span>
      <span className="numbers text-ink/70">{size(totals.verified_bytes,language)} {t('verified','doğrulandı')} · <time dateTime={stamp.toISOString()}>
        {stamp.toLocaleString(language,{dateStyle:'short',timeStyle:'medium'})}
      </time></span>
    </div>
    <dl className="health-metrics">
      {(Object.keys(metrics) as (keyof typeof metrics)[]).map(key => {
        const receipt = key === 'invalid_receipts' || key === 'untracked'
        const count = receipt ? data[key] : totals[key]
        return <div key={key} hidden={receipt && data.source === 'catalog'}>
          <dt>{metrics[key]}</dt>
          <dd className="numbers" data-archive-metric={key} data-issue={key !== 'verified' && count > 0}>{count}</dd>
        </div>
      })}
    </dl>
    {groups.map(key => {
      const c = data.providers[key]
      return <div className="health-line health-provider" key={key} data-archive-provider={key}>
        <strong className="font-medium">{labels[key]}</strong>
        <span className="numbers">{metrics.verified} · {c.verified} / {c.verified + issues(c)}</span>
        {(['missing','changed','unreadable'] as const).map(field => c[field] > 0 &&
          <span className="numbers text-accent" key={field}>{metrics[field]} · {c[field]}</span>)}
      </div>
    })}
  </>
}

export function ArchiveHealth() {
  const {t} = useLanguage()
  const [results, setResults] = useState<Partial<Record<Source,Result>>>({})
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const running = sources.some(key => results[key]?.state === 'checking')
  const titles = {
    catalog:t('Project catalog','Proje kataloğu'),
    drafts:t('Higgsfield drafts','Higgsfield taslakları'),
    takes:t('Imported takes','İçe aktarılan denemeler'),
  }
  const update = (key: Source, result: Result) => setResults(prev => ({...prev, [key]:result}))
  async function run() {
    if (controller.current) return
    const request = new AbortController()
    controller.current = request
    setResults({})
    for (const key of sources) {
      if (request.signal.aborted) break
      update(key, {state:'checking'})
      try {
        // Reading many GB can exceed the normal 15-second API timeout.
        const data = await api<Report>('/api/archive-health/' + key, {signal: request.signal}, 15 * 60 * 1000)
        if (data.source !== key || data.allowed !== false) throw new Error()
        if (!request.signal.aborted) update(key, {state:'done', data})
      } catch (error) {
        if (!request.signal.aborted) update(key, {state:'error', busy:error instanceof RequestError && error.status === 409})
      }
      if (request.signal.aborted) update(key, {state:'stopped'})
    }
    controller.current = null
  }
  return <div className="archive-health">
    <div className="health-line">
      <h1>{t('Archive health','Arşiv durumu')}</h1>
      <div className="row flex-wrap">
        {running && <button className="secondary" type="button" onClick={()=>controller.current?.abort()}>
          {t('Stop','Durdur')}</button>}
        <button className="primary" type="button" data-archive-run disabled={running} onClick={()=>void run()}>
          <HardDrivesIcon size={20}/>{t('Check local files','Yerel dosyaları kontrol et')}</button>
      </div>
    </div>
    <p className="health-copy">{t(
      'Check local MP4 sizes and SHA-256 hashes against the catalog and receipts. Each source is checked separately, without writing files. Large files may take several minutes.',
      'Yerel MP4 dosyalarının boyutu ve SHA-256 özeti katalog ve makbuzlarla karşılaştırılır. Her kaynak ayrı ve salt okunur denetlenir. Büyük dosyalarda kontrol birkaç dakika sürebilir.')}</p>
    {sources.map(key => {
      const result: Result = results[key] ?? {state:'idle'}
      return <section key={key} data-archive-source={key} data-state={result.state} aria-busy={result.state === 'checking'}>
        <h2>{titles[key]}</h2>
        {result.state === 'done' ? <HealthReport data={result.data}/> :
          <p role="status" className={result.state === 'error' ? 'text-accent' : 'text-ink/70'}>
            {result.state === 'idle' ? t('Not checked','Kontrol edilmedi')
              : result.state === 'checking' ? t('Reading local files…','Yerel dosyalar okunuyor…')
              : result.state === 'stopped' ? t('Check stopped','Kontrol durduruldu')
              : result.busy ? t('Another check is running. Try again later.','Başka bir kontrol sürüyor. Daha sonra tekrar deneyin.')
              : t('Could not finish. Check the local folder and try again.',
                'Kontrol tamamlanamadı. Yerel klasörü kontrol edip tekrar deneyin.')}
          </p>}
      </section>
    })}
    <p className="health-copy">{t(
      'A project link cannot replace a missing archive copy. Counts can overlap across sources. These checks do not confirm a backup on another drive.',
      'Bir proje bağlantısı kayıp arşiv kopyasının yerini tutmaz. Aynı video birden fazla kaynakta sayılabilir. Bu kontrol başka bir diskte yedek olduğunu doğrulamaz.')}</p>
  </div>
}
