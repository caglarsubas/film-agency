import { useState } from 'react'
import { ColumnsIcon, XIcon } from '@phosphor-icons/react'
import type { Version } from './Comparison'
import type { Clip } from './Library'
import { names, providers, useRouteLabels } from './comparisonLabels'
import { useLanguage } from './language'

type Props = {
  current: Version
  versions: Version[]
  results: Version[]
  label: (version: Version) => string
  clips: Clip[]
}

// Undefined means the provider was absent. Null is a selected provider's
// unspecified setting. Neither is interchangeable with zero or an empty note.
type Value = string | number | null | undefined
type Row = {
  id: string
  title: string
  base: Value
  current: Value
  format?: (value: string) => string
  empty?: string
}

function useRows(base: Version, current: Version, clips: Clip[]) {
  const {language, t} = useLanguage()
  const {mode, kind} = useRouteLabels()
  const shared: Row[] = [
    {id:'revision', title:t('Scene revision','Sahne sürümü'), base:base.revision, current:current.revision},
    {id:'plan', title:t('Shot','Plan'), base:base.plan, current:current.plan},
    {id:'take', title:t('Take','Deneme'), base:base.take, current:current.take},
    {id:'seconds', title:t('Duration','Süre'), base:base.seconds, current:current.seconds, format:n => n + ' s'},
    {id:'aspect', title:t('Aspect','Oran'), base:base.aspect, current:current.aspect},
    {id:'prompt', title:t('Shared prompt','Ortak komut'), base:base.prompt, current:current.prompt},
  ]
  const groups: {key:string; title:string; side?:string; rows:Row[]}[] = [
    {key:'shared', title:t('Shared settings','Ortak ayarlar'), rows:shared},
  ]
  for (const provider of providers) {
    const a = base.variants.find(v => v.provider === provider)
    const b = current.variants.find(v => v.provider === provider)
    if (!a && !b) continue
    const clipTitle = (id: string) => {
      const clip = clips.find(c => c.provider === provider && c.id === id)
      return clip ? [clip.title[language], clip.model].filter(Boolean).join(' · ') : t('Unavailable','Kullanılamıyor')
    }
    const side = !a ? t('Open version only','Yalnız açık sürüm') : !b ? t('Reference only','Yalnız referans') : undefined
    groups.push({key:provider, title:names[provider], side, rows:[
      {id:'model', title:t('Model','Model'), base:a?.model, current:b?.model},
      {id:'note', title:t('Review notes','İnceleme notları'), base:a?.note, current:b?.note,
        empty:t('No notes','Not yok')},
      {id:'height', title:t('Resolution','Çözünürlük'), base:a?.height, current:b?.height, format:n => n + 'p'},
      {id:'mode', title:t('Mode','Mod'), base:a?.mode, current:b?.mode, format:mode},
      {id:'seed', title:t('Seed','Tohum değeri'), base:a?.seed, current:b?.seed},
      {id:'override', title:t('Prompt override','Farklı komut'), base:a?.override, current:b?.override,
        empty:t('Uses shared prompt','Ortak komutu kullanır')},
      {id:'reference_kind', title:t('Reference type','Referans türü'), base:a?.reference_kind, current:b?.reference_kind, format:kind},
      {id:'clip_id', title:t('Archive clip','Arşiv klibi'), base:a?.clip_id, current:b?.clip_id, format:clipTitle,
        empty:t('No available link','Erişilebilir bağlantı yok')},
      {id:'estimate', title:t('Simulated cost','Prova tahmini'), base:a?.estimate, current:b?.estimate,
        format:n => n + ' USD', empty:t('Unknown','Bilinmiyor')},
    ]})
  }
  return groups
}

function ReviewTable({base, current, clips}: Pick<Props, 'current'|'clips'> & {base: Version}) {
  const {t} = useLanguage()
  const groups = useRows(base, current, clips)
  const [only, setOnly] = useState(false)
  const normalize = (v: Value) => typeof v === 'string' && v.trim() === '' ? '' : v
  const changed = (row: Row) => normalize(row.base) !== normalize(row.current)
  const count = groups.reduce((n, group) => n + group.rows.filter(changed).length, 0)
  const value = (row: Row, raw: Value) => {
    if (raw === undefined) return <span className="review-muted">{t('Not selected','Seçilmedi')}</span>
    if (raw === null || String(raw).trim() === '') {
      return <span className="review-muted">{row.empty ?? t('Unspecified','Belirtilmedi')}</span>
    }
    return row.format ? row.format(String(raw)) : raw
  }
  const header = (v: Version, title: string) => <th scope="col">
    <span className="review-muted">{title}</span>
    <span className="block numbers">{v.plan} · {v.take} · v{v.version}</span>
  </th>
  const title = t('Version comparison','Sürüm karşılaştırması')
  return <div data-version-review>
    <div className="review-summary">
      <span role="status" className="numbers">{count
        ? t(`${count} changed ${count === 1 ? 'field' : 'fields'}`, `${count} alan değişti`)
        : t('No differences in the displayed fields.', 'Gösterilen alanlarda fark yok.')}</span>
      <label><input type="checkbox" data-review-only checked={only} onChange={e => setOnly(e.target.checked)}/>
        {t('Changes only','Yalnızca farklar')}</label>
    </div>
    {(!only || count > 0) && <div className="review-scroll" key={base.request_id + only}
      tabIndex={0} role="region" aria-label={title}>
      {groups.map(group => {
        const rows = only ? group.rows.filter(changed) : group.rows
        if (!rows.length) return null
        return <table className="review-table" key={group.key} aria-label={group.title}
          data-review-provider={group.key === 'shared' ? undefined : group.key}>
          <thead><tr>
            <th scope="col">{group.title}
              {group.side && <span className="review-muted block">{group.side}</span>}
            </th>
            {header(base, t('Reference','Referans'))}
            {header(current, t('Open version','Açık sürüm'))}
          </tr></thead>
          <tbody>
            {rows.map(row => <tr key={row.id} data-review-row={group.key + '.' + row.id} data-changed={changed(row)}>
              <th scope="row">{row.title}
                {changed(row) && <span className="sr-only"> · {t('Changed','Değişti')}</span>}
              </th>
              <td data-review-value="base">{value(row, row.base)}</td>
              <td data-review-value="current">{value(row, row.current)}</td>
            </tr>)}
          </tbody>
        </table>
      })}
    </div>}
  </div>
}

export function VersionReview({current, versions, results, label, clips}: Props) {
  const {t} = useLanguage()
  const [reference, setReference] = useState('')
  const options = results.filter(v => v.request_id !== current.request_id)
  const base = versions.find(v => v.request_id === reference && v.request_id !== current.request_id)
  const outside = base && !options.includes(base)
  return <section className="cmp-review" aria-label={t('Compare versions','Sürümleri karşılaştır')}>
    <div className="review-pick">
      <label><span className="row"><ColumnsIcon size={18}/>{t('Compare with','Karşılaştır')}</span>
        <select data-review-base value={reference} disabled={!base && !options.length}
          onChange={e => setReference(e.target.value)}>
          <option value="">{options.length || base ? t('Choose a reference version','Referans sürüm seçin')
            : t('Clear filters to see other versions','Diğer sürümler için filtreleri temizleyin')}</option>
          {outside && <option hidden disabled value={reference}>{label(base)}</option>}
          {options.map(v => <option key={v.request_id} value={v.request_id}>{label(v)}</option>)}
        </select>
      </label>
      {base && <button type="button" className="cmp-discard row" onClick={() => setReference('')}>
        <XIcon size={16}/>{t('Close comparison','Karşılaştırmayı kapat')}</button>}
    </div>
    {outside && <p role="status" className="cmp-message">
      {t('The reference is outside these filters.', 'Referans bu filtrelerin dışında.')}
    </p>}
    {base && <ReviewTable base={base} current={current} clips={clips}/>}
  </section>
}
