import {useState} from 'react'
import {Still} from './BoundaryReview'
import type {Clip} from './Library'
import {useLanguage} from './language'

type Status = 'conflict'|'review'|'version_gap'|'consistent'
type Point = {
  frame:number; expected:string; actual:string|null; result:Status
  visibility:'clear'|'offscreen'|'occluded'|'ambiguous'|'version_gap'
}
type Case = {
  status:Status; subject:string; feedback:string; source:string; points:Point[]; next:string; observed:string
}
type Cue = {
  frame:number; previous?:number; label?:string; probe?:number
  rule?:number; minimum?:number
  kind:'unverified_count'|'edge_crop'|'insufficient'|'anchor_shift'|'span_motion'|'bright_detail'|'look_back'|'look_ahead'
  before?:number; after?:number; dx?:number; dy?:number
}
type Summary = Record<Status,number> & {
  samples:number; boundaries:number; tested:number; changes:number; rules:number; candidates:number
}
export type Semantic = {state:'unavailable'} | {
  state:'measured'; summary:Summary; cases:Case[]; cues:Cue[]
}

export function SemanticReview({data,clip,playback,seek}:{
  data:Semantic; clip:Clip; playback:string; seek:(frame:number)=>void
}) {
  const {t}=useLanguage()
  const [filter,choose]=useState<Status|'all'|'measure'>('all')
  const [index,select]=useState(0)
  const [at,focus]=useState<number>()
  if (data.state==='unavailable') return <p role="alert">{t(
    'Cannot match the continuity evidence to this edit. Check the local report.',
    'Süreklilik kanıtı kurguyla eşleşmedi. Yerel raporu denetleyin.')}</p>

  const status={
    conflict:t('Mismatch','Uyuşmazlık'),review:t('Needs review','İnceleme gerekli'),
    version_gap:t('Version gap','Sürüm farkı'),consistent:t('Consistent in sample','Örnekte uyumlu')
  }
  const visibility={
    clear:'',offscreen:t('Out of view','Kadraj dışında'),occluded:t('Obstructed','Örtülü'),
    ambiguous:t('Unclear','Belirsiz'),version_gap:status.version_gap
  }
  const order=Object.keys(status) as Status[]
  const {summary:s,cues}=data
  const labels={
    edge_crop:t('Check cropped edge','Kadraj kenarını incele'),
    insufficient:t('Insufficient evidence','Kanıt yetersiz'),
    unverified_count:t('Count unverified','Sayı doğrulanamadı'),
    anchor_shift:t('Colour position','Renk konumu'),span_motion:t('Width variation','Genişlik değişimi'),
    bright_detail:t('Highlight area','Parlak alan'),look_back:t('Check preceding view','Önceki planı incele'),
    look_ahead:t('Check following view','Sonraki planı incele')
  }
  const frame=t('Frame','Kare')
  const rows=order.flatMap(k=>data.cases.filter(c=>c.status===k && (filter==='all'||filter===k)))
  const measuring=filter==='measure'||!s.rules
  const item=measuring?undefined:rows[index]
  const cue=measuring?cues[index]:undefined
  const points=item?.points??[]
  const firstIssue=points.findIndex(p=>p.result!=='consistent')
  const start=at??Math.min(points.length-2,Math.max(0,firstIssue-1))
  const pair=cue ? [cue.previous??cue.frame-1,cue.frame] : points.slice(start,start+2).map(p=>p.frame)
  function open(i:number){select(i);focus(undefined)}
  function percent(n:number){return (n*100).toFixed(1)+'%'}
  function describe(c:Cue) {
    if(c.kind==='insufficient'||c.kind==='edge_crop') return c.label
    if(c.kind==='unverified_count') return c.label+' · '+c.before+' → '+c.after+' · '+t('expected at least ','beklenen en az ')+c.minimum
    if(c.kind==='anchor_shift') return 'Δx '+percent(c.dx!)+' · Δy '+percent(c.dy!)
    if(c.kind==='bright_detail'||c.kind==='span_motion') return percent(c.before!)+' → '+percent(c.after!)
    return c.label+' · '+c.before+' → '+c.after
  }
  return <section data-semantic>
    <div className="row flex-wrap justify-between">
      <h3 className="text-xl">{t('Semantic continuity','Anlamsal süreklilik')}</h3>
      <span className="text-sm text-ink/70">{s.samples} {t('sampled frames','örnek kare')} · {s.tested}/{s.boundaries} {t('boundaries tested for counts','sınırda sayı denetimi')}</span>
    </div>
    <p className="mt-2 text-sm text-ink/75">{s.rules ? t(
      'Compare director notes with annotated frames. A match applies only to those frames. No approval is recorded.',
      'Yönetmen notlarını işaretli karelerle karşılaştırın. Uyum yalnızca bu kareler içindir. Onay kaydedilmez.') : t(
      'No director notes mapped to this version. Only local image measurements are available.',
      'Bu sürüme yönetmen notu eşleştirilmedi. Yalnızca yerel görüntü ölçümleri var.')}</p>
    <div className="semantic-grid mt-4">
      <div>
        <label className="text-sm">{t('Show','Göster')}
          <select data-semantic-filter className="mt-1" value={measuring?'measure':filter}
            onChange={e=>{choose(e.target.value as typeof filter);open(0)}}>
            {!!s.rules && <option value="all">{t('Director checks','Yönetmen kontrolleri')} ({s.rules})</option>}
            {!!s.rules && order.map(k=><option value={k} key={k} disabled={!s[k]}>{status[k]} ({s[k]})</option>)}
            <option value="measure">{t('Image cues','Görüntü ipuçları')} ({cues.length})</option>
          </select>
        </label>
        <div className="analysis-list semantic-list text-sm">
          {measuring ? cues.map((c,i)=><button data-semantic-cue key={i} type="button" aria-pressed={index===i} onClick={()=>open(i)}>
            <span className="block text-ink/70">{frame} {c.frame} · {labels[c.kind]} {c.probe}</span>{describe(c)}
          </button>) : rows.map((r,i)=><button data-semantic-rule={r.status} key={i} type="button"
            aria-pressed={index===i} onClick={()=>open(i)}>
            <span className="block text-ink/70">{status[r.status]} · {r.points.length} {t('observations','gözlem')}</span>
            {r.subject}
          </button>)}
        </div>
      </div>
      <div className="min-w-0 text-sm leading-relaxed" aria-live="polite">
        {item && <>
          <h4 className="text-lg">{item.subject} · <span className="text-accent">{status[item.status]}</span></h4>
          <p className="mb-3">{item.feedback}</p>
        </>}
        {measuring && <p className="mb-3">{t(
          'Zero detections can mean a subject is too small or hidden. Colours and highlights can change with lighting. Inspect the footage before drawing conclusions.',
          'Algılanmayan bir kişi ya da nesne küçük veya örtülü olabilir. Işıkla renk ve parlaklık değişebilir. Karar öncesi görüntüyü inceleyin.')}</p>}
        {measuring && !cue && <p>{t('No cue met the comparison criteria. Visibility remains unverified.',
          'Karşılaştırma ölçütlerini karşılayan ipucu yok. Görünürlük doğrulanmadı.')}</p>}
        {cue?.rule!==undefined && <p className="mb-3">{data.cases[cue.rule].subject} · {data.cases[cue.rule].observed}</p>}
        <div data-semantic-pair className="semantic-pair" key={pair.join('-')}>
          {pair.map((n,i)=><Still key={n} slot={i?'after':'before'} frame={n} fps={clip.fps} url={playback}
            label={item ? status[points[start+i].result] : i?t('Later','Sonraki'):t('Earlier','Önceki')} onSeek={seek}/>)}
        </div>
        {item && <>
          <p className="my-3">{item.observed}</p>
          <div className="semantic-points">
            <div className="text-ink/70"><span>{frame}</span><span>{t('Expected','Beklenen')}</span><span>{t('Observed','Gözlenen')}</span></div>
            {points.map((p,i)=><button data-semantic-at={p.frame} key={p.frame} type="button"
              onClick={()=>focus(Math.max(0,i-1))} aria-pressed={pair.includes(p.frame)}>
              <span className="numbers">{p.frame}</span><span>{p.expected}</span>
              <span>{p.actual??visibility[p.visibility]}{p.result==='conflict'&&<strong className="block text-accent">{status.conflict}</strong>}</span>
            </button>)}
          </div>
          <p className="my-3 font-medium">{item.next}</p>
          <p className="text-ink/70">{item.source}</p>
        </>}
      </div>
    </div>
  </section>
}
