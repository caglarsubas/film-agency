import { useState } from 'react'
import { CaretDownIcon, MagnifyingGlassIcon, PathIcon } from '@phosphor-icons/react'
import { type Application, type Rule, type Route, type Trial, useResource, useMutation } from './api'
import { Action, Alert, Loading } from './shared'

const modes: Record<string, string> = {
  standard: 'Standart', unlimited: 'Unlimited',
  multi_reference: 'Çoklu referans', text_or_frames: 'Metin veya kare',
}
const tariffs: Record<string, string> = {
  output_plus_reference: 'Çıktı ve video referansının süresi',
  seconds: 'Çıktı süresi',
  route_quote: 'Rotaya özel teklif',
  seconds_or_tokens: 'Saniye veya token',
  subscription: 'Abonelik kapsamında',
}
const states: Record<string, string> = {
  dry_run: 'Prova', claimed: 'Ayrıldı', uncertain: 'Belirsiz', sent: 'Gönderildi',
  running: 'Sürüyor', failed: 'Başarısız', completed: 'Tamamlandı',
}
function provider(id: string) {
  return id[0].toUpperCase() + id.slice(1)
}

export function Routes({base, attempt, initial}: {base: string; attempt: number; initial: Trial[]}) {
  const routes = useResource<Route[]>('/api/routes')
  const [selected, setSelected] = useState<number>()
  const [trials, setTrials] = useState(initial)
  const mutation = useMutation<Trial>(base + '/simulate', attempt)
  if (!routes.data) return <Loading {...routes}/>
  const index = selected ?? routes.data.findIndex(r => r.provider === 'brioi' && r.origin === 'M3')
  const route = routes.data[index]
  return <section className="surface">
    <h2>Rota provası · {attempt}. başvuru</h2>
    <p className="note mt-2">Sağlayıcıya istek gönderilmez. Örnek tarifeler yalnız hesaplama testi içindir. Harcama sınırı 0 USD.</p>
    <form className="my-5 space-y-4" onSubmit={e => {
      e.preventDefault()
      if (mutation.pending || !route || route.origin !== 'M3') return
      const {model, height, mode} = route
      mutation.submit({model, height, mode}, trial =>
        setTrials([trial, ...trials.filter(item => item.trial_id !== trial.trial_id)]))
    }}>
      <div className="space-y-2">
        <label htmlFor="route">Sağlayıcı ve model</label>
        <select id="route" name="route" value={index} disabled={mutation.pending} onChange={e => {
          setSelected(Number(e.target.value))
          mutation.clearError()
        }}>
          <option disabled value={-1}>Rota seç</option>
          {routes.data.map((r, i) => <option key={i} value={i} disabled={r.origin !== 'M3'}>
            {provider(r.provider)} · {r.model} · {r.height}p · {r.origin === 'M3' ? modes[r.mode] : 'Katalog bekleniyor'}
          </option>)}
        </select>
      </div>
      {route && <dl className="note grid grid-cols-[auto_1fr] gap-x-5 gap-y-1.5 rounded-lg bg-paper p-4">
        <dt>Mod</dt><dd className="text-ink">{modes[route.mode]}</dd>
        <dt>Hesaplama</dt><dd className="text-ink">{tariffs[route.pricing]}</dd>
      </dl>}
      <Alert message={mutation.error?.message}/>
      <Action disabled={!route || mutation.pending || route.origin !== 'M3'}>
        <PathIcon size={18}/>{mutation.pending ? 'İşleniyor…' : 'Provayı çalıştır'}
      </Action>
    </form>
    <div className="border-t border-line pt-5" aria-live="polite">
      <h3>Prova geçmişi</h3>
      {!trials.length && <p className="note mt-2">İlk provadan sonra iş ve deneme kayıtları burada görünür.</p>}
      <div className="divide-y divide-line">
        {trials.map(t => <details className="py-3" key={t.trial_id} data-trial-id={t.trial_id}>
          <summary className="row justify-between">
            <div>
              <span className="font-medium">{provider(t.provider)} · {t.model}</span>
              <p className="note">{states[t.state] ?? t.state} · {t.height}p · {modes[t.mode]}</p>
            </div>
            <CaretDownIcon className="caret shrink-0" size={16}/>
          </summary>
          <dl className="note mt-3 space-y-2 rounded-lg bg-paper p-4">
            <div><dt>Örnek tahmin</dt><dd className="mono text-ink">{t.estimate == null ? 'Bilinmiyor' : t.estimate + ' USD'}</dd></div>
            <div><dt>İş kimliği</dt><dd className="mono break-all text-ink">{t.job_id}</dd></div>
            <div><dt>Deneme kimliği</dt><dd className="mono break-all text-ink">{t.trial_id}</dd></div>
            <div><dt>Tekrar anahtarı</dt><dd className="mono break-all text-ink">{t.replay_key ?? 'Yok'}</dd></div>
          </dl>
        </details>)}
      </div>
    </div>
  </section>
}

const fields = [
  ['question','Kontrol sorusu'], ['method','Yöntem'], ['proof','Kanıt'],
  ['accept','Kabul koşulu'], ['verify','Doğrulama'],
] as const
const lower = (s: string) => s.toLocaleLowerCase('tr-TR')

export function Rules({application}: {application: Application}) {
  const rules = useResource<Rule[]>('/api/rules')
  const [query, setQuery] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  if (!rules.data) return <Loading {...rules}/>
  const active = new Set(application.active)
  const matches = rules.data.filter(r => (!activeOnly || active.has(r.id)) &&
    lower([r.id, r.title, ...fields.map(([key]) => r[key])].join(' ')).includes(lower(query.trim())))
  return <section className="surface">
    <h2>Kurallar · {application.attempt}. başvuru</h2>
    <p className="note mt-1">{rules.data.length} kuralın {active.size} tanesi bu başvuruda etkin.</p>
    <label htmlFor="search" className="mb-2 mt-5">Kural ara</label>
    <div className="relative">
      <MagnifyingGlassIcon size={18} className="absolute left-3 top-3 text-muted"/>
      <input type="search" id="search" className="pl-10" placeholder="Kural numarası veya anahtar kelime"
        value={query} onChange={e => setQuery(e.target.value)}/>
    </div>
    <div className="row my-4 flex-wrap justify-between">
      <label className="row cursor-pointer text-[13px] font-normal">
        <input type="checkbox" className="size-4 accent-sea" checked={activeOnly} onChange={e => setActiveOnly(e.target.checked)}/>
        Yalnız etkin kurallar
      </label>
      <span className="mono text-muted" aria-live="polite">{matches.length} sonuç</span>
    </div>
    {!matches.length && <p className="note">Eşleşme yok. Aramayı değiştir veya filtreyi kaldır.</p>}
    {matches.map(rule => <details key={rule.id} data-rule-id={rule.id} className="border-t border-line">
      <summary className="row gap-3 py-4 hover:text-sea">
        <span className={`mono shrink-0 rounded px-2 py-1 ${active.has(rule.id) ? 'bg-wash text-sea' : 'bg-paper text-muted'}`}>{rule.id}</span>
        <span className="font-medium">{rule.title}
          {!active.has(rule.id) && <span className="note block">Bu başvuruda etkin değil</span>}
        </span>
        <CaretDownIcon className="caret ml-auto shrink-0" size={16}/>
      </summary>
      <dl className="space-y-3 pb-5">
        {fields.map(([key, label]) => <div key={key}>
          <dt className="text-[13px] font-semibold">{label}</dt>
          <dd className="note">{rule[key]}</dd>
        </div>)}
      </dl>
    </details>)}
  </section>
}
