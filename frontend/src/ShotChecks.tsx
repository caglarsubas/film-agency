import { useState } from 'react'
import { ArrowClockwiseIcon, CaretRightIcon, ScissorsIcon } from '@phosphor-icons/react'
import { type Rule, useResource } from './api'
import type { Clip } from './Library'
import { useLanguage } from './language'
import englishRules from './rules.en.json'

type Field = 'intent'|'entry'|'exit'|'camera'|'lighting'|'continuity'
type Guide = Field|'timing'|'handoff'|'reference'|'review'
type Cut = {frame:number; missing:('previous_exit'|'entry')[]; open:number; blockers:number; rechecked:number}
type Shot = {
  frame:number; end_exclusive:number; version:number; missing:Field[]
  after_cut?:{review_items:number; candidates:number; signals:{kind:string}[]|null}
  reference:'verified'|'none'|'changed'; incoming:Cut|null
}
type Report = {
  shots:Shot[]; review_key:string; guidance:Record<Guide,string[]>; panel:'unchecked'; allowed:false
}
type Brief = {version:number; entry:string; exit:string; continuity:string; take_missing:boolean}
type Props = {
  endpoint:string; clip:Clip; labels:Record<Field,string>; open:(i:number)=>void; review:(i:number)=>void
  versions:Map<number,Brief>; drafts:Set<number>; refresh?:()=>void
}

function CompareNotes({before,after}:{before?:Brief; after?:Brief}) {
  const {t}=useLanguage()
  if (!before?.exit && !after?.entry && !before?.continuity && !after?.continuity) return null
  return <details className="check-pair" data-check-pair>
    <summary className="cursor-pointer font-medium text-accent">{t('Compare cut notes','Kesme notlarını karşılaştır')}</summary>
    <div className="mt-2 grid gap-4 sm:grid-cols-2">
      {([ [before,'exit',t('Previous closing action','Önceki bitiş hareketi')],
          [after,'entry',t('Opening action','Başlangıç hareketi')] ] as const).map(([side,key,title])=>
        <div key={key}>
          <p className="font-medium">{title}{side && ' · v'+side.version}</p>
          <p className="whitespace-pre-wrap">{side?.[key] || t('No note','Not yok')}</p>
          <p className="mt-2 font-medium">{t('Continuity anchors','Süreklilik ayrıntıları')}</p>
          <p className="whitespace-pre-wrap">{side?.continuity || t('No note','Not yok')}</p>
        </div>)}
    </div>
  </details>
}

function Pointers({report,labels}:{report:Report; labels:Props['labels']}) {
  const {language,t}=useLanguage()
  const rules=useResource<Rule[]>('/api/rules')
  const names:Record<Guide,string>={...labels,timing:t('Timing','Zamanlama'),
    handoff:t('Incoming cut','Giriş kesmesi'),reference:t('Reference take','Referans deneme'),
    review:t('Footage review','Görüntü incelemesi')}
  const [topic,choose]=useState<Guide>('handoff')
  const ids=report.guidance[topic]
  const catalog=rules.data?.filter(r=>ids.includes(r.id))
  return <details className="check-guidance">
    <summary className="cursor-pointer font-medium">{t('Related Pre-production Review rules','İlgili Çekim Öncesi kuralları')}</summary>
    <label className="mt-2 block">{t('Review topic','İnceleme konusu')}
      <select data-check-topic value={topic} onChange={e=>choose(e.target.value as Guide)}>
        {(Object.keys(names) as Guide[]).map(key=><option key={key} value={key}>
          {names[key]} · {report.guidance[key].join(', ')}
        </option>)}
      </select>
    </label>
    {rules.error || (catalog && catalog.length!==ids.length) ?
      <button type="button" className="secondary my-2" onClick={rules.reload}>{t('Reload rules','Kuralları yenile')}</button> :
      catalog?.map(source=>{
        const rule=(language==='en' && englishRules.find(r=>r.id===source.id)) || source
        return <div key={rule.id} data-check-rule={rule.id} className="my-3">
          <h4 className="font-medium">{rule.id} · {rule.title}</h4>
          <dl className="mt-1 grid gap-2 sm:grid-cols-2">
            <div><dt className="text-ink/70">{t('Before shooting','Çekimden önce')}</dt><dd>{rule.question}</dd></div>
            <div><dt className="text-ink/70">{t('When footage exists','Görüntü hazır olduğunda')}</dt><dd>{rule.verify}</dd></div>
          </dl>
        </div>
      })}
  </details>
}

export function ShotChecks({endpoint,clip,labels,open,review,versions,drafts,refresh}:Props) {
  const {t,language}=useLanguage()
  const {data,error,reload}=useResource<Report>(endpoint+'/preflight?review_key='+clip.review_key)
  const [filter,select]=useState('all')
  if (error || (data && (data.review_key!==clip.review_key || data.allowed!==false || data.panel!=='unchecked' ||
      data.shots.length!==clip.markers.length || data.shots.some((s,i)=>s.frame!==clip.markers[i].frame))))
    return <div className="row flex-wrap" role="alert">
      {t('Cannot check this edit. Verify the local source and refresh.', 'Kurgu denetlenemedi. Yerel kaynağı kontrol edip yenileyin.')}
      <button type="button" className="secondary" onClick={reload}>{t('Retry','Yeniden dene')}</button>
    </div>
  if (!data) return <p role="status">{t('Checking saved briefs…','Kayıtlı notlar denetleniyor…')}</p>

  const stale=data.shots.some(s=>{
    const brief=versions.get(s.frame)
    return s.version!==(brief?.version ?? 0) || (s.reference==='changed')!==!!brief?.take_missing
  })
  const filters=[
    ['all',t('All shots','Tüm planlar'),()=>true],
    ['notes',t('Missing notes','Eksik notlar'),(s:Shot)=>!!s.missing.length],
    ['cuts',t('Missing cut notes','Eksik kesme notları'),(s:Shot)=>!!s.incoming?.missing.length],
    ['flagged',t('Archive review flags','Arşiv inceleme işaretleri'),(s:Shot)=>!!s.after_cut?.review_items],
    ['unlinked',t('No linked reference','Bağlı referans yok'),(s:Shot)=>s.reference==='none'],
    ['candidates',t('Reference candidates','Referans adayları'),(s:Shot)=>!!s.after_cut?.candidates],
    ['framing',t('Side border changes','Yan kenar değişimleri'),(s:Shot)=>!!s.after_cut?.signals?.some(v=>v.kind==='framing')],
    ['references',t('Changed references','Değişen referanslar'),(s:Shot)=>s.reference==='changed'],
    ['open',t('Open findings','Açık bulgular'),(s:Shot)=>!!s.incoming?.open],
    ['blockers',t('Open blockers','Açık engeller'),(s:Shot)=>!!s.incoming?.blockers],
  ] as const
  const matches=filters.find(f=>f[0]===filter)![2]
  return <section data-shot-checks className="text-sm">
    <div className="row flex-wrap justify-between">
      <h3 className="text-lg">{t('Shot checks','Plan kontrolleri')}</h3>
      <button className="row min-h-11 text-accent" type="button" onClick={reload}>
        <ArrowClockwiseIcon size={17}/>{t('Refresh checks','Kontrolleri yenile')}
      </button>
    </div>
    <p className="text-ink/75">{t(
      'Latest saved versions only. Markers can be chapters or review cues. Verify actual cuts in the player. Panel unchecked. No shooting permission.',
      'Yalnız son kayıtlı sürümler taranır. İşaretler bölüm veya inceleme noktası olabilir. Kesmeleri oynatıcıda kontrol edin. Panel denetlenmedi. Çekim izni verilmez.')}</p>
    <Pointers report={data} labels={labels}/>
    {stale && <div className="row flex-wrap" role="alert">
      {t('A saved brief or reference changed. Reload the storyboard before opening a shot.',
         'Kayıt veya referans değişti. Planı açmadan önce panoyu yenileyin.')}
      {refresh && <button className="secondary" type="button" onClick={refresh}>{t('Reload storyboard','Panoyu yenile')}</button>}
    </div>}
    <label className="check-filter">{t('Show shots','Planları süz')}
      <select data-check-filter value={filter} onChange={e=>select(e.target.value)}>
        {filters.map(([id,title,test])=><option key={id} value={id}>{title} ({data.shots.filter(test).length})</option>)}
      </select>
    </label>
    <div className="check-row check-head" aria-hidden="true">
      <span>{t('Shot','Plan')}</span><span>{t('Saved brief','Kayıtlı notlar')}</span>
      <span>{t('Incoming cut','Giriş kesmesi')}</span><span>{t('Footage review','Görüntü incelemesi')}</span>
    </div>
    {!data.shots.some(matches) && <p className="py-4" role="status">{t('No shots match this filter.','Bu filtreye uyan plan yok.')}</p>}
    {data.shots.map((s,i)=>{
      if (!matches(s)) return null
      const cut=s.incoming
      const gaps=cut?.missing.map(k=>k==='entry' ? t('Opening action','Başlangıç hareketi') :
        t('Previous closing action','Önceki bitiş hareketi'))
      return <article key={s.frame} className="check-row" data-check-shot={s.frame}>
        <div>
          <button type="button" className="row min-h-11 text-left font-medium text-accent" disabled={stale}
            data-check-open onClick={()=>open(i)}>{clip.markers[i].title[language]}<CaretRightIcon className="shrink-0"/></button>
          <p className="numbers text-ink/70">{t('Frames','Kareler')} {s.frame}–{s.end_exclusive-1}
            {s.version>0 && ' · v'+s.version}</p>
          {!!s.after_cut?.review_items && <p className="text-accent" data-check-flag>
            {t('Archive review','Arşiv incelemesi')} · {s.after_cut.review_items}</p>}
          {drafts.has(s.frame) && <p className="text-accent">{t('Draft excluded','Taslak hariç')}</p>}
        </div>
        <div>
          <h4>{t('Saved brief','Kayıtlı notlar')}</h4>
          <p data-check-notes>{!s.version ? t('No saved brief','Kayıtlı not yok') :
            s.missing.length ? t('Missing','Eksik')+' · '+s.missing.map(field=>labels[field]).join(', ') :
            t('All six notes recorded','Altı not kayıtlı')}</p>
          {s.reference!=='none' && <p className={s.reference==='changed'?'text-accent':'text-ink/70'} data-check-reference>
            {s.reference==='changed' ? t('Reference changed or missing','Referans değişti veya eksik') :
              t('Reference file matches','Referans dosyası eşleşiyor')}</p>}
        </div>
        <div>
          <h4>{t('Incoming cut','Giriş kesmesi')}</h4>
          {!cut ? t('First marked shot','İlk işaretli plan') : <>
            <p>{gaps?.length ? t('Missing','Eksik')+' · '+gaps.join(', ') :
              t('Both actions recorded','İki hareket de kayıtlı')}</p>
            <button type="button" data-check-cut className="row min-h-11 text-accent" onClick={()=>review(i)}>
              <ScissorsIcon size={16}/>{t('Review','İncele')} {cut.frame-1} → {cut.frame}
            </button>
          </>}
        </div>
        <div data-check-findings>
          <h4>{t('Footage review','Görüntü incelemesi')}</h4>
          {!cut ? t('No incoming cut','Giriş kesmesi yok') : !cut.open && !cut.rechecked ?
            t('No findings recorded','Kayıtlı bulgu yok') : <>
              <p>{cut.open} {t('open','açık')} · {cut.rechecked} {t('rechecked','yeniden incelendi')}</p>
              {!!cut.blockers && <strong className="text-accent">{t('Open blockers','Açık engeller')} · {cut.blockers}</strong>}
            </>}
        </div>
        {cut && !stale && <CompareNotes before={versions.get(data.shots[i-1].frame)} after={versions.get(s.frame)}/>}
      </article>
    })}
  </section>
}
