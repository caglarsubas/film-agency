import {useState} from 'react'
import {Still} from './BoundaryReview'
import type {Clip} from './Library'
import {useLanguage} from './language'

type Case = {
  frame:number; status:'present'|'resolved'|'review'|'version_gap'
  feedback:string; observed:string; next:string; source:string
}
type Measurement = {frame:number; through:number; value:number; kind:string; take_id?:string}
export type Analysis = {state:'unavailable'} | {
  state:'measured'; version:2; comparisons:Case[]; cues:Measurement[]
  captions:number|null; audio_windows:number|null; speech_windows:number|null
  voice_windows:number|null; source_frames:number|null
}

export function CutAnalysis({data,clip,playback,seek}:{
  data:Analysis; clip:Clip; playback:string; seek:(frame:number)=>void
}) {
  const {t}=useLanguage()
  const [filter,choose]=useState('all')
  const [position,show]=useState<number>()
  if (data.state==='unavailable') return <p role="alert">
    {t('The second scan is unavailable. Check the sources and edit version.',
       'İkinci tarama kullanılamıyor. Kaynakları ve kurgu sürümünü denetleyin.')}</p>
  const status={
    present:t('Observed','Gözlendi'),review:t('Review','İncele'),resolved:t('Resolved in sample','Örnekte giderildi'),
    version_gap:t('Different versions','Farklı sürümler')
  }
  const frame=t('Frame','Kare')
  function describe(c:Measurement) {
    const n=c.value
    const s:Record<string,string>={
      change:t('Picture change','Görüntü değişimi')+' · '+n+' / 255',
      one_frame:t('Single-frame brightness change','Tek karelik parlaklık değişimi')+' · '+n+' / 255',
      border:n?t('Side borders appear','Yan kenarlar beliriyor'):t('Side borders disappear','Yan kenarlar kayboluyor'),
      caption_speed:t('Reading speed','Okuma hızı')+' · '+n+t(' characters/s',' karakter/sn'),
      caption_width:t('Long caption line','Uzun altyazı satırı')+' · '+n,
      caption_overlap:t('Caption overlap','Altyazı çakışması')+' · '+n+' s',
      caption_overrun:t('Caption past end','Süre aşımı')+' · '+n+' s',
      caption_inset:t('Caption below usual position','Altyazı olağan konumun altında')+' · ≈'+n+' px',
      voice_lead:t('Voice before caption','Altyazıdan önce ses')+' · '+n+' f',
      voice_margin:t('Voice above background','Konuşma ve fon farkı')+' · '+n+' dB',
      speech_trim:t('Line at risk with a trim from zero','Baştan kırpma repliği kesebilir')+' · '+n+' f',
      speech_span:t('Line longer than guide','Replik kılavuzdan uzun')+' · '+n+' f',
      action_trim:t('Action continues past guide','Hareket kılavuzu aşıyor')+' · '+n+' f',
      guide_length:t('Take shorter than guide','Deneme kılavuzdan kısa')+' · '+n+' f',
      late_ramp:t('Gain change starts after action','Ses ayarı hareketten sonra başlıyor')+' · '+n+' f',
      source_scale:t('Source height','Kaynak yüksekliği')+' · '+n+' → '+clip.height+' px',
      audio_drop:t('Level drop','Seviye düşüşü')+' · '+n+' dB',
      audio_rise:t('Level rise','Seviye artışı')+' · '+n+' dB',
      audio_unclear:t('Small level change','Küçük seviye farkı')+' · '+n+' dB'
    }
    return s[c.kind] ?? c.kind
  }
  const groups=[
    ['all',t('All measurements','Tüm ölçümler'),/.*/],
    ['cut',t('Picture changes','Görüntü değişimleri'),/^(change|one_frame|border)$/],
    ['source',t('Source size','Kaynak boyutu'),/^source_/],
    ['voice',t('Audio and subtitles','Ses ve altyazı'),/^(audio|late|voice|caption)_/],
    ['trim',t('Rehearsal timing','Prova zamanlaması'),/^(speech|action|guide)_/],
  ] as const
  const pattern=groups.find(g=>g[0]===filter)![2]
  const cases=data.comparisons
  const list=data.cues.filter(c=>pattern.test(c.kind))
  const n=position ?? cases[0]?.frame ?? list[0]?.frame
  const na=t('Unchecked','Denetlenmedi')
  return <section data-cut-analysis>
    <div className="row flex-wrap justify-between">
      <h3 className="text-lg">{t('After-cut review','Çekim sonrası inceleme')} · v2</h3>
      <span className="text-sm text-ink/70">{t('Local measurements · No approval','Yerel ölçümler · Onay verilmez')}</span>
    </div>
    <p className="text-sm text-ink/75 my-2">
      {t('Frames with known source height','Kaynak yüksekliği bilinen kareler')} · {data.source_frames ?? na} / {clip.frames}
      {'　'}{t('Captions','Altyazılar')} · {data.captions ?? na}
      {'　'}{t('Audio anchors','Ses noktaları')} · {data.audio_windows ?? na}
      {'　'}{t('Spoken intervals','Replik aralıkları')} · {data.speech_windows ?? na}
    </p>
    {n!==undefined && <div className="board-stills" key={n} data-analysis-frames>
      {(['first','middle','last'] as const).map((slot,i)=>{
        const at=n+i-1
        return at>=0 && at<clip.frames && <Still key={slot} slot={slot} frame={at} fps={clip.fps}
          label={frame+' '+at} url={playback} onSeek={seek}/>
      })}
    </div>}
    <p className="mt-3 text-sm text-ink/75">{t(
      'Frames show the selected edit. Rehearsal observations refer to separate takes. A measurement can reflect an intentional effect or sound bridge.',
      'Kareler seçili kurgudandır. Prova gözlemleri ayrı denemelere aittir. Ölçüm, bilinçli bir efekt veya ses köprüsünü gösterebilir.')}</p>
    <div className="analysis-columns">
      <div>
        <h4 className="mb-3 font-medium">{t('Historical feedback','Geçmiş geri bildirimler')} · {cases.length}</h4>
        {!cases.length && <p>{t('No feedback comparison on this version.','Bu sürümde geçmiş karşılaştırması yok.')}</p>}
        {cases.map((r,i)=><details className="analysis-case" key={i} data-analysis-case>
          <summary onClick={()=>show(r.frame)}>
            <span className="text-accent">{status[r.status]} · {frame} {r.frame}</span>
            <span className="mt-1 block">{r.feedback}</span>
          </summary>
          <p>{r.observed}</p>
          <p className="my-2 font-medium">{r.next}</p>
          <p className="text-ink/65">{r.source}</p>
          <button type="button" className="text-accent min-h-11" onClick={()=>show(r.frame)}>
            {t('Show frames','Kareleri göster')} ↑</button>
        </details>)}
      </div>
      <div>
        <label>{t('Inspect measurements','Ölçümleri incele')}
          <select value={filter} data-analysis-filter onChange={e=>{
            choose(e.target.value)
            const test=groups.find(g=>g[0]===e.target.value)![2]
            show(data.cues.find(c=>test.test(c.kind))?.frame)
          }}>
            {groups.map(([id,label,test])=><option key={id} value={id}>{label} ({data.cues.filter(c=>test.test(c.kind)).length})</option>)}
          </select>
        </label>
        <div className="analysis-list">
          {list.map((c,index)=><button type="button" key={index} onClick={()=>show(c.frame)}
            data-analysis-cue={c.kind} aria-pressed={n===c.frame}>
            <span className="block text-ink/70">{frame} {c.frame}{c.through!==c.frame && '–'+c.through}{c.take_id && ' · '+c.take_id}</span>
            {describe(c)}
          </button>)}
          {!list.length && <p>{t('No measurements in this view.','Bu görünümde ölçüm yok.')}</p>}
        </div>
      </div>
    </div>
  </section>
}
