import { useState } from 'react'
import { useResource } from './api'
import { useLanguage } from './language'
import { Loading } from './shared'
import { names, providers, type Provider } from './comparisonLabels'
import { Viewer, type Catalog } from './Library'

export default function ArchivedTakes() {
  const {t} = useLanguage()
  const library = useResource<Catalog>('/api/library')
  const [provider, selectProvider] = useState<Provider>()
  const [work, selectWork] = useState('')
  if (!library.data) return <Loading {...library}/>
  const sources = library.data.projects.flatMap(project => project.works.map(w => ({
    id:project.id + '/' + w.id,
    name:project.title + (project.works.length > 1 ? ' · ' + w.title : ''),
    takes:w.clips.filter(c => c.group === 'take' && c.take_key && c.provider)
  })))
  const totals = providers.map(id => ({
    id, count:sources.reduce((sum, s) => sum + s.takes.filter(c => c.provider === id).length, 0)
  }))
  const selected = provider ?? totals.find(p => p.count)?.id
  const works = sources.map(s => ({...s, takes:s.takes.filter(c=>c.provider === selected)})).filter(s => s.takes.length)
  const current = works.find(w => w.id === work) ?? works[0]
  return <article data-archived-takes>
    <h1 className="mt-6 font-display text-[clamp(2.6rem,5vw,4.2rem)] leading-none">{t('Archived takes','Arşiv denemeleri')}</h1>
    <p className="note my-3">{t('Project takes grouped by provider. Choose a project, then select a take to watch.',
      'Denemeler sağlayıcıya göre gruplandı. Önce yapımı, sonra izlemek istediğiniz denemeyi seçin.')}</p>
    <div className="row my-5 flex-wrap justify-between gap-4 border-y border-silver py-4">
      <div className="row flex-wrap" role="group" aria-label={t('Provider','Sağlayıcı')}>
        {totals.map(p => <button key={p.id} className="secondary aria-pressed:border-accent aria-pressed:text-accent"
          data-archive-provider={p.id} aria-pressed={p.id === selected}
          onClick={()=>selectProvider(p.id)} disabled={!p.count}>
          {names[p.id]} <span className="numbers">{p.count}</span>
        </button>)}
      </div>
      {current && <select aria-label={t('Project and scene','Proje ve sahne')} className="sm:max-w-sm"
        value={current.id} onChange={e=> selectWork(e.target.value)}>
        {works.map(w => <option key={w.id} value={w.id}>{w.name} · {w.takes.length}</option>)}
      </select>}
    </div>
    {current ? <Viewer key={selected + '/' + current.id} path={'/api/library/' + current.id + '/clips/'}
      selectionKey={'archive/' + selected + '/' + current.id} clips={current.takes}/> :
      <p role="status">{t('No project takes with a provider label are available.',
        'Sağlayıcısı bilinen bir proje denemesi yok.')}</p>}
  </article>
}
