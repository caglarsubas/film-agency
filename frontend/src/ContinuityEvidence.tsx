import { useLanguage } from './language'

const topics = {
  set_change:['Set change','Mekân değişimi'],
  coverage:['Shot coverage','Plan kapsamı'],
  action:['Action','Hareket'],
  inventory:['Prop count','Aksesuar sayısı'],
  blocking:['Actor positions','Oyuncu konumları'],
  set_marking:['Set markings','Set işaretleri'],
  handoff:['Object transfer','Nesne aktarımı'],
  occlusion:['Obstructed view','Görüş engeli'],
  timing:['Timing','Zamanlama'],
  wardrobe:['Wardrobe','Kostüm'],
  cut_pose:['Pose across the cut','Kesme anındaki duruş'],
  expression:['Expression','Yüz ifadesi'],
  eyeline:['Eyeline','Bakış yönü'],
  duration:['Duration','Süre'],
  framing:['Framing','Kadraj'],
  gesture:['Gesture','Jest'],
  release:['Release','Bırakma anı'],
  reflection:['Reflection','Yansıma'],
  reaction:['Reaction','Tepki'],
  contact:['Physical contact','Fiziksel temas'],
} as const

export type EditorialDecision = {status:'accepted'; number:number; recorded_at:number}

export type ContinuityCue = {
  decision?:EditorialDecision
  scope:'source'|'proposed'|'edit'|'limited'|'review'
  check:keyof typeof topics
  frames:number[]
  fps:number
  length:number
  guide_frames?:number[]
  inventory?:{expected:number; opening:number; closing:number}
  target_frames?:number
}

export default function ContinuityEvidence({cue,video}:{
  cue:ContinuityCue; video:HTMLVideoElement|null
}) {
  const {t} = useLanguage()
  const headings = {
    source:t('Issue in source take','Kaynak çekimde sorun'),
    proposed:t('Issue in proposed cut','Önerilen kurguda sorun'),
    edit:t('Issue in earlier edit','Önceki kurguda sorun'),
    limited:t('Limited evidence','Sınırlı kanıt'),
    review:t('Needs director review','Yönetmen incelemesi gerekiyor'),
  }
  const {inventory,guide_frames:guide,target_frames:target} = cue
  const [en,tr] = topics[cue.check]
  const frames = cue.frames.filter(n=>Number.isInteger(n) && n>=0 && n<cue.length).slice(0,6)
  const seek = (n:number) => {
    if (!video || video.readyState<HTMLMediaElement.HAVE_METADATA || video.error) return
    const time = (n+0.5)/cue.fps
    if (!Number.isFinite(time) || time<0 || time>=video.duration) return
    video.pause()
    video.currentTime = time
  }
  return <section data-continuity={cue.scope} className="mt-3 space-y-2 rounded-md border border-silver bg-panel p-3 text-sm">
    <h3 className="flex flex-wrap items-baseline justify-between gap-x-3 font-medium">
      <span className="text-accent">{cue.decision
        ? <a className="underline" href={'#collected/director/'+cue.decision.number}>
          {t('Director decision','Yönetmen kararı')} · {cue.decision.number}</a>
        : headings[cue.scope]}</span>
      <span>{t(en,tr)}</span>
    </h3>
    {cue.scope==='limited' && <p className="note">{t('No independent source issue established.',
      'Kaynakta bağımsız bir sorun doğrulanmadı.')}</p>}
    {inventory && <div className="numbers flex flex-wrap gap-x-5">
      <span>{t('Expected','Beklenen')} {inventory.expected} → {inventory.expected-1}</span>
      <span>{t('Observed','Gözlenen')} {inventory.opening} → {inventory.closing}</span>
    </div>}
    {target!==undefined && <p className="numbers">
      {t('Source','Kaynak')} {cue.length} · {t('Target','Hedef')} {target} {t('frames','kare')}
      {target>cue.length && <> · {target-cue.length} {t('frames short','kare eksik')}</>}
    </p>}
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t('Source frames','Kaynak kareleri')}>
      <span className="note">{t('Source frames','Kaynak kareleri')}</span>
      {frames.map(n=><button key={n} type="button" className="secondary numbers min-h-11 min-w-11 px-3 text-sm"
        data-source-frame={n} aria-label={t('Pause at frame','Karede duraklat')+' '+n}
        disabled={!video || !(cue.fps>0) || (n+0.5)/cue.fps>=video.duration} onClick={()=>seek(n)}>{n}</button>)}
    </div>
    {!!guide?.length && <p className="note numbers" data-guide-frames>
      {t('Earlier edit context · frames','Önceki kurgu bağlamı · kareler')} {guide.join(', ')}
    </p>}
  </section>
}
