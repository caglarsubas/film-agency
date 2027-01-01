import { useState, type ReactNode } from 'react'
import { CaretDownIcon, LockKeyIcon } from '@phosphor-icons/react'
import { useLanguage } from './language'
import type { CorrectionPlan, Plan, Work } from './Repairs'

const roles = {direction:'qwen3-vl:8b-instruct',continuity:'gemma3:4b'} as const
type Critic = {
  role:keyof typeof roles; model:string; verdict:'issue'|'consistent'|'uncertain'
  frame:number; observation:string; fix:string
}
const signalNames = {
  eyeline:{en:'Eyeline',tr:'Bakış yönü'}, lift:{en:'Head angle',tr:'Baş açısı'},
  reaction:{en:'Reaction',tr:'Tepki'}, preservation:{en:'Preserved details',tr:'Korunan ayrıntılar'},
  stability:{en:'Stability',tr:'Görüntü kararlılığı'},
  door_gap:{en:'Door closure',tr:'Kapının kapanması'}, pull:{en:'Visible pull',tr:'Çekme hareketi'},
  approach:{en:'Approach',tr:'Yaklaşma'}, timing:{en:'Reaction timing',tr:'Tepki zamanı'},
  boarding:{en:'Boarding sequence',tr:'Biniş sırası'},
  entry:{en:'Entry path',tr:'Giriş yolu'}, recipient:{en:'Recipient',tr:'Alıcı'},
  contact:{en:'Contact',tr:'Temas'}, order:{en:'Action order',tr:'Hareket sırası'},
  object:{en:'Object state',tr:'Nesnenin durumu'}, reach:{en:'Reach target',tr:'Uzanılan hedef'},
  gesture:{en:'Gesture',tr:'El hareketi'}, handoff:{en:'Handoff',tr:'Teslim'},
  position:{en:'Position',tr:'Konum'},
}
const isAction = (s:Signal)=>!['eyeline','lift','reaction','preservation','stability','door_gap','pull','boarding','approach','timing'].includes(s.kind)
const signalStates = {
  flag:{en:'Needs review',tr:'İnceleme gerekli'}, supported:{en:'Supported by measurements',tr:'Ölçüm destekliyor'},
  uncertain:{en:'Uncertain',tr:'Belirsiz'},
}
type Signal = {kind:keyof typeof signalNames; state:keyof typeof signalStates; frames:number[]; note:string}
export type Round = {
  kind:'guide'|'challenge'|'alternate'; clip:string; start:number; end_exclusive:number
  samples:number[]; critics:Critic[]; editing:string; qc:string; sound:string; light:string; red_cue:number|null
  signals?:Signal[]
}
export type AgentReview = {
  key:string; correction_key:string; route:'revise'|'inspect'|'protect'|'director'; reason:string
  rounds:Round[]; revision:string|null; variants:CorrectionPlan['variants']; requires_director:true; allowed:false
}

const note=(s:string)=>typeof s==='string' && !!s.trim() && [...s].length<=600 && !s.includes('\0')

function validSignals({signals,start,end_exclusive}:Round) {
  if (signals===undefined) return true
  return Array.isArray(signals) && signals.length>0 && signals.length<=16 &&
    signals.every(s=>s && Object.keys(s).length===4 && typeof s.kind==='string' && Object.hasOwn(signalNames,s.kind) &&
      typeof s.state==='string' && Object.hasOwn(signalStates,s.state) && note(s.note) &&
      Array.isArray(s.frames) && s.frames.length<=6 && (s.frames.length>0 || s.state==='uncertain') &&
      s.frames.every((f,i)=>Number.isSafeInteger(f) && f>=start && f<end_exclusive && (!i || f>s.frames[i-1]))) &&
    signals.filter(isAction).length<=6 && new Set(signals.map(s=>s.kind)).size===signals.length
}

const evidence=(r:Round)=>JSON.stringify(r.signals?.map(s=>[s.kind,s.state,s.frames,s.note]))

export function validAgentReview(plan:Plan,work:Work,unavailable:boolean|undefined,
  validStudy:(probe:string|null,variants:CorrectionPlan['variants'],original:string)=>boolean) {
  const a=plan.agent_review, c=plan.correction
  if (a===undefined) return true
  if (!a || !c || unavailable || a.allowed!==false || a.requires_director!==true ||
      typeof a.key!=='string' || !/^[a-f0-9]{64}$/.test(a.key) || a.correction_key!==c.key ||
      !note(a.reason) || !['revise','inspect','protect','director'].includes(a.route) ||
      (a.route==='director')!==(c.mode==='decision') || (a.route==='protect')!==(c.mode==='preserve') ||
      !Array.isArray(a.rounds) || a.rounds.length<2 || a.rounds.length>3 || !Array.isArray(a.variants)) return false
  const guide=a.rounds[0]
  const valid=a.rounds.every((r,i)=>{
    if (!r || r.kind!==['guide','challenge','alternate'][i] || !Number.isSafeInteger(r.start) ||
        !Number.isSafeInteger(r.end_exclusive) || !validSignals(r) || ![r.editing,r.qc,r.sound,r.light].every(note) ||
        (r.red_cue!==null && (!Number.isSafeInteger(r.red_cue) || r.red_cue<r.start || r.red_cue>=r.end_exclusive)) ||
        !Array.isArray(r.samples) || r.samples.length<2 || r.samples.length>8 ||
        !r.samples.every((n,j)=>Number.isSafeInteger(n) && n>=r.start && n<r.end_exclusive && (!j || n>r.samples[j-1])) ||
        !Array.isArray(r.critics) || r.critics.length!==2 || !r.critics.every((v,j)=>v &&
          v.role===(j===0 ? 'direction' : 'continuity') && v.model===roles[v.role] &&
          ['issue','consistent','uncertain'].includes(v.verdict) && r.samples.includes(v.frame) &&
          note(v.observation) && note(v.fix) && c.checks.some(check=>check.owner===v.role && check.test===v.fix))) return false
    if (r.kind==='alternate') return !r.signals?.some(isAction) && plan.coverage?.some(item=>item.id===r.clip && item.shot===c.shot &&
      item.use!=='exclude' && r.start===item.start && r.end_exclusive===item.end_exclusive)
    return r.clip===work.clip && r.start>=0 && r.end_exclusive<=work.frames && r.start<plan.end_exclusive &&
      r.end_exclusive>plan.start && r.start===guide.start && r.end_exclusive===guide.end_exclusive &&
      (i===0 || (r.red_cue===guide.red_cue && evidence(r)===evidence(guide) &&
        !r.samples.some(n=>guide.samples.includes(n))))
  })
  if (!valid) return false
  if (a.route!=='revise') return a.revision===null && !a.variants.length
  if (guide.signals?.some(s=>s.state!=='supported')) return false
  const repeatedCue=guide.red_cue!==null && guide.red_cue===a.rounds[1].red_cue
  return !plan.review_only && (repeatedCue || guide.critics.some(v=>v.verdict==='issue')) && !!c.probe &&
    validStudy(a.revision,a.variants,c.probe)
}

export function AgentReviewPanel({item,evidence,children}:{
  item:AgentReview; evidence:(r:Round)=>ReactNode; children:ReactNode
}) {
  const {t,language}=useLanguage()
  const [open,toggle]=useState(false)
  const [selected,select]=useState('guide')
  const round=item.rounds.find(r=>r.kind===selected) ?? item.rounds[0]
  const route={
    director:t('Director decision needed','Yönetmen kararı gerekiyor'),
    protect:t('Preserve the action','Hareketi koru'),
    inspect:t('Inspect the evidence','Kanıtı incele'),
    revise:t('Revision proposed','Düzeltme önerildi'),
  }[item.route]
  const pass={
    guide:t('Guide','Kılavuz'), challenge:t('Second sample','İkinci örneklem'),
    alternate:t('Archive comparison','Arşiv karşılaştırması'),
  }
  const critic={direction:t('Direction','Reji'),continuity:t('Continuity','Devamlılık')}
  const verdict={
    issue:t('Possible issue','Olası sorun'), consistent:t('Looks consistent','Tutarlı görünüyor'),
    uncertain:t('Uncertain','Belirsiz'),
  }
  const changed=round.kind!=='alternate' && item.rounds[1].critics.some((v,i)=>v.verdict!==item.rounds[0].critics[i].verdict)
  return <section className="mt-3 rounded-md border border-silver bg-panel px-4 sm:px-5" data-agent-review={item.route}>
    <h3><button type="button" data-agent-toggle aria-expanded={open} onClick={()=>toggle(!open)}
      className="row min-h-12 w-full justify-between gap-3 py-3 text-left text-base font-medium">
      <span className="row flex-wrap gap-x-3 gap-y-1">
        {t('Local agent review','Yerel ajan incelemesi')}
        <span className="text-sm text-accent">{route}</span>
      </span>
      <CaretDownIcon className={open ? 'shrink-0 rotate-180' : 'shrink-0'}/>
    </button></h3>
    {open && <div className="space-y-4 border-t border-silver py-4 text-sm">
      <div>
        <p className="font-medium">{t('Producer recommendation','Yapımcı önerisi')}</p>
        <p className="mt-1 leading-relaxed" lang="en">{item.reason}</p>
        <p className="row mt-2 text-accent"><LockKeyIcon className="shrink-0" size={16}/>
          {t('Final approval stays with you. Nothing was submitted.',
            'Son onay sizde. Hiçbir istek gönderilmedi.')}</p>
      </div>
      <label className="block">{t('Review pass','İnceleme turu')}
        <select className="mt-1.5" data-agent-round value={round.kind} onChange={e=>select(e.target.value)}>
          {item.rounds.map((r,i)=><option key={r.kind} value={r.kind}>
            {i+1} · {pass[r.kind]} · {r.samples.length} {t('frames','kare')}
          </option>)}
        </select>
      </label>
      <div aria-live="polite">
        <p className="note">{round.kind==='alternate'
          ? t('The models reviewed frames from an existing clip. Frame numbers refer to the archive source.',
            'Modeller mevcut bir kaydın karelerini inceledi. Kare numaraları arşiv kaynağına aittir.')
          : t('The models interpreted selected frames. The second pass uses different samples of the same footage.',
            'Modeller seçili kareleri yorumladı. İkinci turda aynı görüntüden farklı kareler kullanıldı.')}</p>
        {changed && <p className="mt-2 font-medium text-accent" data-agent-changed>
          {t('A finding changed in the second pass. Compare both samples.',
            'İkinci turda bir bulgu değişti. İki örneklemi karşılaştırın.')}</p>}
        {round.critics[0].verdict!==round.critics[1].verdict && <p className="mt-2 text-accent" data-agent-disagree>
          {t('The reviewers reached different conclusions.','İnceleyenler farklı sonuçlara ulaştı.')}</p>}
      </div>
      <div className="grid items-start gap-5 sm:grid-cols-2">
        {evidence(round)}
        <div className="space-y-4">
          {round.critics.map(v=><section key={v.role} data-agent-critic={v.role}>
            <h4 className="row flex-wrap justify-between gap-1 font-medium">
              <span>{critic[v.role]} · F{v.frame}</span><span className="text-accent">{verdict[v.verdict]}</span>
            </h4>
            <p className="note mt-1 text-xs">{v.model}</p>
            <p className="mt-2 leading-relaxed" lang="en">{v.observation}</p>
            <p className="mt-2 border-l-2 border-accent pl-3 leading-relaxed" >
              <span className="note block text-xs">{t('Shot check','Plan denetimi')}</span>
              <span lang="en">{v.fix}</span>
            </p>
          </section>)}
        </div>
      </div>
      {round.signals && <section className="space-y-2 border-t border-silver pt-4">
        <h4 className="font-medium">{round.signals.some(isAction)
          ? t('Action evidence','Hareket kanıtları') : t('Frame measurements','Kare ölçümleri')}</h4>
        {round.signals.some(isAction) && <p className="note">{t(
          'Two local observers inspect different frames without seeing the required outcome. Check their descriptions against the footage.',
          'İki yerel gözlemci beklenen sonucu görmeden farklı kareleri inceler. Açıklamaları görüntüyle karşılaştırın.')}</p>}
        <p className="note">{t('Cropping and occlusion can distort measurements. Check the marked frames before deciding.',
          'Kırpma ve örtüşme ölçümleri yanıltabilir. Karar vermeden önce işaretli kareleri kontrol edin.')}</p>
        <dl className="grid gap-3 sm:grid-cols-2">
          {round.signals.map(s=><div className="min-w-0" key={s.kind} data-agent-signal={s.kind}>
            <dt className="font-medium">{signalNames[s.kind][language]} · <span className="text-accent">{isAction(s) && s.state==='supported'
              ? t('Both views agree','İki görünüm uyumlu') : signalStates[s.state][language]}</span></dt>
            <dd className="mt-1 break-words leading-relaxed" lang="en">{s.note}</dd>
            <dd className="note numbers mt-1 text-xs">{s.frames.length ? s.frames.map(f=>'F'+f).join(' · ')
              : t('No reliable frame','Güvenilir kare yok')}</dd>
          </div>)}
        </dl>
      </section>}
      <dl className="grid gap-4 border-t border-silver pt-4 sm:grid-cols-2">
        {([['sound',t('Voice & sound','Seslendirme ve ses')], ['light',t('Lighting & color','Işık ve renk')],
          ['editing',t('Editing','Kurgu')], ['qc',t('Quality control','Kalite kontrol')]] as const)
          .map(([field,name])=><div key={field} data-agent-check={field}>
            <dt className="font-medium">{name}</dt>
            <dd className="mt-1 leading-relaxed" lang="en">{round[field]}</dd>
          </div>)}
      </dl>
      {children}
    </div>}
  </section>
}
