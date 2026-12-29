import { useId, useMemo, useState } from 'react'
import { FunnelSimpleIcon } from '@phosphor-icons/react'
import type { Version } from './Comparison'
import type { Clip } from './Library'
import { VersionReview } from './VersionReview'
import { useLanguage } from './language'

type Props = {
  versions: Version[]
  clips: Clip[]
  view?: Version
  disabled: boolean
  onSelect: (version?: Version) => void
}

const all = {plan: '', take: '', model: ''}

export function ComparisonHistory({versions, view, clips, disabled, onSelect}: Props) {
  const {language, t} = useLanguage()
  const panel = useId()
  const [open, setOpen] = useState(false)
  const [filters, setFilters] = useState(all)
  const {plan, take, model} = filters
  const filtered = !!(plan || take || model)

  // Use the entire scene history for each menu. Older models remain searchable
  // even when their routes or linked clips are no longer available.
  const choices = useMemo(() => {
    const {compare} = new Intl.Collator(language, {numeric: true})
    const unique = (values: string[]) => Array.from(new Set(values)).sort(compare)
    return {
      plan: unique(versions.map(v => v.plan)),
      take: unique(versions.map(v => v.take)),
      model: unique(versions.flatMap(v => v.variants.map(item => item.model))),
    }
  }, [versions, language])

  const results = useMemo(() => versions.filter(v =>
    (!plan || v.plan === plan) && (!take || v.take === take) &&
    (!model || v.variants.some(item => item.model === model))
  ), [versions, plan, take, model])
  const outside = view && !results.some(item => item.request_id === view.request_id)
  const date = useMemo(() => new Intl.DateTimeFormat(language,
    {dateStyle:'short', timeStyle:'short'}), [language])
  const label = (v: Version) => [v.plan, v.take, 'v' + v.version, date.format(new Date(v.created_at))].join(' · ')

  function menu(key: keyof typeof all, title: string, placeholder: string) {
    return <label>{title}
      <select data-compare-filter={key} value={filters[key]}
        onChange={event => setFilters({...filters, [key]: event.target.value})}>
        <option value="">{placeholder}</option>
        {choices[key].map(value => <option key={value} value={value}>{value}</option>)}
      </select>
    </label>
  }

  return <>
    {versions.length > 0 && <>
      <button type="button" className="cmp-filter-toggle" data-compare-filters
        aria-expanded={open} aria-controls={panel} disabled={disabled} data-active={filtered}
        onClick={() => setOpen(!open)}>
        <FunnelSimpleIcon size={18} weight={filtered ? 'fill' : 'regular'}/>
        {t('Filter versions','Sürümleri filtrele')}
        <span className="numbers" data-compare-count aria-live="polite">{results.length} / {versions.length}</span>
      </button>
      <fieldset className="cmp-filters" id={panel} hidden={!open} disabled={disabled}
        aria-label={t('Version filters','Sürüm filtreleri')}>
        {menu('plan', t('Shot','Plan'), t('All shots','Tüm planlar'))}
        {menu('take', t('Take','Deneme'), t('All takes','Tüm denemeler'))}
        {menu('model', t('Model','Model'), t('All models','Tüm modeller'))}
        <button type="button" className="cmp-filter-reset" data-compare-filter-reset
          disabled={!filtered} onClick={() => setFilters(all)}>
          {t('Clear filters','Filtreleri temizle')}
        </button>
      </fieldset>
    </>}
    <select data-compare-history aria-label={t('Saved comparisons','Kayıtlı karşılaştırmalar')}
      disabled={disabled || !versions.length} value={view?.request_id ?? ''}
      onChange={e => onSelect(results.find(item => item.request_id === e.target.value))}>
      <option value="">{versions.length ? t('Current draft','Güncel taslak') : t('No saved versions','Kayıtlı sürüm yok')}</option>
      {outside && <option value={view.request_id} hidden disabled>{label(view)}</option>}
      {results.map(item => <option key={item.request_id} value={item.request_id}>{label(item)}</option>)}
    </select>
    {filtered && (outside || !results.length) && <div className="cmp-filter-message" role="status">
      {!results.length && <span data-compare-empty>{t('No matching versions.', 'Eşleşen sürüm yok.')}</span>}
      {outside && <span data-compare-outside>{t('The open version is outside these filters.',
        'Açık sürüm bu filtrelerin dışında.')}</span>}
    </div>}
    {view && versions.length > 1 && <VersionReview key={view.request_id} current={view}
      versions={versions} results={results} label={label} clips={clips}/>}
  </>
}
