import { useState } from 'react'
import { ArrowUpRightIcon, ColumnsIcon, CaretLeftIcon, CaretRightIcon } from '@phosphor-icons/react'
import { useResource } from './api'
import { useLanguage } from './language'
import { Loading } from './shared'
import type { Catalog } from './Library'

import type { EditorialDecision } from './ContinuityEvidence'

type Copy = {en:string; tr:string}
type Moment = {url:string; frame:number; label:Copy; fps:number; kind:'source'|'guide'|'reference'}
type Case = {
  decision?:EditorialDecision
  id:string; number:number; project:string; title:Copy
  history:Copy; basis:'director'|'production'|'brief'; observation:Copy; recommendation:Copy
  focus?:{left:number;top:number;fraction:number}
  pairs:{title:Copy; left:Moment; right:Moment}[]
}
type Board = {allowed:false; cases:Case[]; unavailable:number}

function Still({photo}:{photo:Moment}) {
  const {t,language:l} = useLanguage()
  const [failed,fail] = useState(false)
  const label = photo.label[l]
  const frame = t('Frame','Kare')+' '+photo.frame
  return <figure className="min-w-0">
    <div className="grid aspect-video place-items-center overflow-hidden rounded-md bg-black">
      {failed ? <p role="alert" className="text-sm text-white">{t('Frame unavailable','Kareye erişilemiyor')}</p>
        : <a className="block size-full min-h-0 focus-visible:-outline-offset-4" href={photo.url} target="_blank"
          rel="noopener" aria-label={t('Open full frame','Kareyi tam boyutta aç')+' · '+label+' · '+frame}>
          <img className="size-full object-contain" src={photo.url} alt={label} onError={()=>fail(true)}/>
        </a>}
    </div>
    <figcaption className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-sm">
      <span className="font-medium sm:text-base">{label}</span>
      <span className="numbers text-xs text-ink/75 sm:text-sm">{frame} · {(photo.frame/photo.fps).toFixed(2)} s</span>
    </figcaption>
  </figure>
}

function DetailStrip({item,index,select}:{item:Case;index:number;select:(i:number)=>void}) {
  const {t,language:l} = useLanguage()
  if (!item.focus || item.pairs.length<2) return null
  const {left,top,fraction} = item.focus
  return <section className="mt-4" data-review-focus>
    <h3 className="mb-2 text-sm">{t('Motion detail · consecutive frames','Hareket ayrıntısı · ardışık kareler')}</h3>
    <div className="grid gap-4 sm:grid-cols-2">
      {(['left','right'] as const).map(side=><div key={side}>
        <p className="mb-1 text-sm text-ink/80">{item.pairs[0][side].label[l]}</p>
        <div className="flex gap-1.5">
          {item.pairs.map((pair,i)=>{
            const photo=pair[side]
            return <button key={i} className="numbers min-w-0 flex-1 text-sm aria-pressed:text-accent"
              onClick={()=>select(i)} aria-pressed={index===i} aria-label={photo.label[l]+' · '+photo.frame}>
              <span className="relative block aspect-video overflow-hidden rounded-sm bg-black">
                <img alt="" className="absolute max-w-none" style={{width:100/fraction+'%',left:-100*left/fraction+'%',top:-100*top/fraction+'%'}} src={photo.url}/>
              </span>{photo.frame}
            </button>
          })}
        </div>
      </div>)}
    </div>
  </section>
}

function Comparison({item,project,detail}:{item:Case;project:string;detail:boolean}) {
  const {t,language:l} = useLanguage()
  const [index,select] = useState(0)
  const pair = item.pairs[index]
  const sources = {
    director:t('Director feedback','Yönetmen görüşü'),
    production:t('Production review','Yapım değerlendirmesi'),
    brief:t('Original brief','Özgün çekim tarifi')
  }
  const heading = 'text-xs font-semibold uppercase tracking-[.1em] text-ink/70'
  return <article className="border-t border-silver py-7 sm:py-9" data-director-card={item.number}>
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div>
        <div className="numbers text-sm font-medium text-accent">{project} · {t('Case','Kayıt')} {item.number}</div>
        <h2 className="mt-1 text-2xl sm:text-3xl">{item.title[l]}</h2>
      </div>
      {!detail && <a className="row min-h-11 text-sm hover:underline" href={'#collected/director/'+item.number}>
        {t('Open case','Kaydı aç')}<ArrowUpRightIcon/></a>}
    </div>
    {item.pairs.length>1 && <div role="group" aria-label={t('Frame comparisons','Kare karşılaştırmaları')}
      className="mb-3 flex flex-wrap gap-1.5">
      {item.pairs.map((p,i)=><button key={i} className="min-h-11 rounded-md border border-silver px-3 text-sm
          hover:border-field aria-pressed:border-ink aria-pressed:bg-ink aria-pressed:text-paper"
        data-director-pair={i} aria-pressed={index===i} onClick={()=>select(i)}>{p.title[l]}</button>)}
    </div>}
    <div data-review-images className="grid grid-cols-2 gap-2 sm:gap-4" aria-live="polite">
      <Still key={'a'+pair.left.url} photo={pair.left}/>
      <Still key={'b'+pair.right.url} photo={pair.right}/>
    </div>
    <DetailStrip item={item} index={index} select={select}/>
    <div className="mt-5 grid gap-5 border-t border-silver pt-5 md:grid-cols-3 md:gap-7">
      <section><h3 className={heading}>{sources[item.basis]}</h3>
        <p className="mt-2 leading-relaxed">{item.history[l]}</p></section>
      <section><h3 className={heading}>{t('Frame evidence','Görüntü kanıtı')}</h3>
        <p className="mt-2 leading-relaxed">{item.observation[l]}</p></section>
      <section><h3 className={heading+' !text-accent'}>{item.decision ? t('Director decision','Yönetmen kararı') : t('Recommendation','Öneri')}</h3>
        {item.decision && <time className="mt-2 block text-sm text-ink/75" data-accepted={item.number}
          dateTime={new Date(item.decision.recorded_at*1000).toISOString()}>
          {t('Accepted','Kabul edildi')} · {new Date(item.decision.recorded_at*1000).toLocaleString(l,{dateStyle:'medium',timeStyle:'short'})}
        </time>}
        <p className="mt-2 leading-relaxed">{item.recommendation[l]}</p></section>
    </div>
  </article>
}

const link = (item:Case) => '#collected/director/'+item.number

export default function DirectorReview({route}:{route:string}) {
  const {t} = useLanguage()
  const catalog = useResource<Catalog>('/api/library')
  const board = useResource<Board>('/api/collected/director')
  const cards = board.data?.cases ?? []
  const accepted = cards.filter(c=>c.decision).length
  const detail = route!=='#collected/director'
  const visible = detail ? cards.filter(item=>link(item)===route) : cards
  const index = cards.indexOf(visible[0])
  return <div className="[overflow-wrap:anywhere]">
    <nav className="row mt-6 flex-wrap justify-between gap-2 text-sm">
      <a href={detail ? '#collected/director' : accepted ? '#collected/decisions' : '#collected/uncertain'} className="row min-h-11 hover:underline">
        <CaretLeftIcon/>{detail ? t('All comparisons','Tüm karşılaştırmalar') : t('Review videos','İnceleme videoları')}</a>
      {detail && index>=0 && <div className="row numbers">
        {index>0 && <a className="secondary size-11 p-0" href={link(cards[index-1])}
          aria-label={t('Previous case','Önceki kayıt')}><CaretLeftIcon/></a>}
        {index+1} / {cards.length}
        {index<cards.length-1 && <a className="secondary size-11 p-0" href={link(cards[index+1])}
          aria-label={t('Next case','Sonraki kayıt')}><CaretRightIcon/></a>}
      </div>}
    </nav>
    <h1 className="mt-3 font-display text-[clamp(2.4rem,4.5vw,3.8rem)] leading-none">{t('Director review','Yönetmen incelemesi')}</h1>
    <p className="note mb-5 mt-3">{t('Open a still at full size. Frames start at zero. Editorial decisions keep production locked.',
      'Kareye tıklayarak tam boyutta açın. Kareler sıfırdan başlar. Kurgu kararları üretim izni vermez.')}</p>
    {board.error ? <button className="secondary" onClick={board.reload}>{t('Retry comparison','Karşılaştırmayı yeniden dene')}</button>
    : !board.data ? <Loading reload={board.reload}/> : <>
      {!!cards.length && <p className="numbers mb-4 text-sm font-medium" data-decision-summary>
        {t('Decisions recorded','Kaydedilen kararlar')} · {accepted} / {cards.length}
        {accepted<cards.length && <a href="#collected/uncertain" className="ml-4 underline">
          {t('Awaiting review','İnceleme bekleyenler')} · {cards.length-accepted}</a>}
      </p>}
      {board.data.unavailable>0 && <p role="alert">{t('Unavailable comparisons','Erişilemeyen karşılaştırmalar')} · {board.data.unavailable}</p>}
      {!visible.length && <p data-director-empty role="status">{t('No verified comparison available.','Doğrulanmış karşılaştırma yok.')}</p>}
      {!detail && visible.length>1 && <nav className="mb-3 flex flex-wrap gap-2" aria-label={t('Cases','Kayıtlar')}>
        {visible.map(c=><a key={c.id} className="secondary text-sm hover:border-accent" href={link(c)}>
          <ColumnsIcon/>{catalog.data?.projects.find(p=>p.id===c.project)?.title ?? c.project} · {c.number}</a>)}
      </nav>}
      {visible.map(c=><Comparison item={c} key={c.id} detail={detail}
        project={catalog.data?.projects.find(p=>p.id===c.project)?.title ?? c.project}/>)}
    </>}
  </div>
}
