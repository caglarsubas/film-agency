import {useState} from 'react'
import {useLanguage} from './language'
import type {Clip} from './Library'
import {Still} from './BoundaryReview'

type Signal = {kind:'framing'|'flash'|'hold'|'internal_change'|'short_interval'; frame:number; through:number}
export type SourceNotes = {
  evidence:string[]; review:string[]; feedback:string[]; signals:Signal[]|null
  candidates:{take_id:string;take_key:string;purpose?:'picture'|'voice'}[]
}
type Props = {
  archive:SourceNotes; path:string; takes:Clip[]; playback:string; clip:Clip
  seek:(n:number)=>void; next?:()=>void
}

export function AfterCut({archive,path,takes,playback,clip,seek,next}:Props) {
  const {t,language}=useLanguage()
  const [frame,preview]=useState<number>()
  const [selected,choose]=useState<string>()
  const labels={
    framing:t('Side borders changed','Yan kenarlar değişti'),
    flash:t('Single-frame change','Tek karelik değişim'),
    hold:t('Low movement','Az hareket'),
    internal_change:t('Picture change inside range','Aralık içinde görüntü değişimi'),
    short_interval:t('Short interval','Kısa aralık')
  }
  const prompts=archive.feedback
  const marks=archive.signals
  const candidates=archive.candidates.map(c=>({...c,take:takes.find(item=>item.id===c.take_id && item.take_key===c.take_key)}))
  const active=candidates.find(c=>c.take && c.take_key===selected)
  const name=t('After-cut review','Çekim sonrası inceleme')
  return <section className="after-cut" data-after-cut aria-label={name}>
    <div className="row flex-wrap justify-between gap-x-4">
      <h3 className="font-medium">{name}</h3>
      <span className="text-ink/70">{t('Archive reconstruction · v1','Arşivden derlendi · v1')}</span>
    </div>
    {archive.review.length>0 && <div className="after-question" data-archive-flag>
      <div className="row flex-wrap justify-between">
        <strong>{t('For your review','İncelemeniz için')}</strong>
        {next && <button type="button" className="text-accent" onClick={next} data-next-flag>
          {t('Next flagged range','Sonraki işaretli aralık')} →</button>}
      </div>
      {archive.review.map((value,i)=><p key={i}>{value}</p>)}
    </div>}
    {candidates.length>0 && <div className="my-2">
      <p className="text-ink/75">{t('Preview candidates without changing the saved reference.',
        'Kaydedilen referansı değiştirmeden adayları inceleyin.')}</p>
      <div className="row flex-wrap">
        {candidates.map(({take,take_id,take_key,purpose})=><button key={take_id} type="button"
          className="secondary" disabled={!take} data-preview-candidate={take_id}
          aria-pressed={selected===take_key} onClick={()=>choose(selected===take_key ? undefined : take_key)}>
          {!take ? t('Unavailable','Kullanılamıyor') :
            (purpose==='voice' ? t('Voice only','Yalnız ses') : t('Preview','Önizle'))+' · '+take.title[language]}
        </button>)}
      </div>
      {active?.take && (active.purpose==='voice' ?
        <audio controls preload="none" className="max-w-full" key={active.take_key}
          src={path+active.take_id+'?take_key='+active.take_key} aria-label={active.take.title[language]}/> :
        <video controls playsInline preload="metadata" className="w-full" key={active.take_key} disableRemotePlayback
          src={path+active.take_id+'?take_key='+active.take_key} aria-label={active.take.title[language]}/>)}
    </div>}
    {prompts.length>0 && <details>
      <summary>{t('Checks from prior feedback','Önceki geri bildirimlerden kontroller')} · {prompts.length}</summary>
      <ul>{prompts.map((p,i)=><li key={i}>{p}</li>)}</ul>
    </details>}
    {marks!==null && <details data-measurements>
      <summary>{t('Frame changes to inspect','İncelenecek kare değişimleri')} · {marks.length}</summary>
      <p className="text-ink/70">{t('Measured on reduced frames. Camera moves, effects and intentional holds can trigger these cues.',
        'Küçültülmüş kareler ölçüldü. Kamera hareketleri, efektler ve bilinçli duraklamalar da işaretlenebilir.')}</p>
      <div className="row flex-wrap">
        {marks.map(({kind,frame:n,through},i)=><button type="button" key={i} aria-pressed={n===frame}
          className="secondary numbers" data-measure-frame={n} onClick={()=>preview(n===frame ? undefined : n)}>
          {labels[kind]} · {n}{through>n && '–'+through}
        </button>)}
      </div>
      {frame!==undefined && <div key={frame} className="board-stills" data-after-frames>
        {(['first','middle','last'] as const).map((slot,i)=>{
          const n=frame+i-1
          return n>=0 && n<clip.frames && <Still key={slot} slot={slot} url={playback} fps={clip.fps} frame={n}
            label={t('Frame','Kare')+' '+n} onSeek={seek}/>
        })}
      </div>}
    </details>}
    <details data-archive-sources>
      <summary>{t('Sources and reference scope','Kaynaklar ve referans kapsamı')} · {archive.evidence.length}</summary>
      <ul>{archive.evidence.map((p,i)=><li key={i}>{p}</li>)}</ul>
    </details>
  </section>
}
