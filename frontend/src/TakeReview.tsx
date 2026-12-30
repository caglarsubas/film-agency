import {useState} from 'react'
import {ColumnsIcon} from '@phosphor-icons/react'
import {useResource} from './api'
import {Still} from './BoundaryReview'
import {useLanguage} from './language'

type Signal = {kind:string; before:number; after:number; uncertain:boolean}
type Assessment = {
  status:'issue'|'clear'|'uncertain'; frames:number[]; feedback:string; source:string; observed:string; next:string
}
type Report = {state:'unavailable'} | {
  state:'measured'; samples:number; signals:Signal[]; observations?:Omit<Signal,'uncertain'>[]; assessment:Assessment|null
}
type Props = {path:string; playback:string; fps:number; seek:(frame:number)=>void}

export function TakeReview({path,playback,fps,seek}:Props) {
  const {t} = useLanguage()
  const {data,error,reload} = useResource<{semantic:Report|null}>(path)
  const [open,toggle] = useState(false)
  const [index,choose] = useState(0)
  if (error || data?.semantic?.state==='unavailable') return <p role="alert" className="mt-3 text-sm">
    {t('Cannot verify this take report.','Deneme raporu doğrulanamadı.')}
    <button type="button" onClick={reload} className="ml-2 text-accent">{t('Retry','Yeniden dene')}</button>
  </p>
  if (!data?.semantic) return null
  const {signals,assessment,samples,observations=[]} = data.semantic
  const labels:Record<string,string> = {
    bay_shortfall:t('Check the empty background area','Arka plandaki boş alanı incele'),
    tight_opening:t('Single close-up instead of the group','Açılışta grup yerine tek kişiye yakın plan'),
    arrival_shortfall:t('Check the arriving group and luggage','Gelen grubu ve bagajı incele'),
    cast_shortfall:t('Fewer figures than expected','Beklenenden az kişi görünüyor'),
    cast_unverified:t('Group size unverified','Kişi sayısı doğrulanamadı'),
    rail_gap:t('Possible gap in overhead trim','Tavan profilinde olası boşluk'),
    rail_unverified:t('Overhead join unverified','Tavan birleşimi doğrulanamadı'),
    riser_pattern:t('Check facing steps against descent','Basamakların yönünü inişle karşılaştır'),
    stairs_unverified:t('Stair direction unverified','Merdiven yönü doğrulanamadı'),
    view_break:t('View change during a continuous shot','Kesintisiz çekimde görüntü değişimi'),
    late_flash:t('Flash after the planned frame','Flaş hedef kareden sonra'),
    body_crop:t('Check full-body framing','Boy planını kontrol et'),
    foot_shift:t('Feet move in the frame','Ayaklar kadrajda yer değiştiriyor'),
    subject_missing:t('Check the expected group','Beklenen grubu incele'),
    extra_subject:t('More than one visible subject','Birden fazla kişi görünüyor'),
    portrait_scale:t('Check the portrait framing','Yakın plan ölçeğini incele'),
    wrong_side:t('Subject on the opposite side','Kişi karşı tarafta'),
    flash_unverified:t('Flash timing unverified','Flaş zamanı doğrulanamadı'),
    body_unverified:t('Full body unverified','Boy planı doğrulanamadı'),
    pose_unverified:t('Foot placement unverified','Ayak konumu doğrulanamadı'),
    bend_unverified:t('Bend and return unverified','Eğilme ve doğrulma doğrulanamadı'),
    framing_unverified:t('Framing unverified','Kadraj doğrulanamadı'),
    side_unverified:t('Screen side unverified','Kadraj yönü doğrulanamadı'),
    flash_seen:t('Flash observed','Flaş gözlendi'),
    continuous_view:t('No camera cut detected','Kamera kesmesi saptanmadı'),
    portrait_visible:t('Close framing visible','Yakın kadraj gözlendi'),
    body_visible:t('Full figure in view','Tam boy görünüm'),
    steady_feet:t('Foot positions steady','Ayak konumları sabit'),
    window_aligned:t('Figure in the requested window','Kişi istenen camda görünüyor'),
    passenger_outside:t('Both ankles appear on the road outside the vehicle','İki ayak bileği de aracın dışında, yol üzerinde görünüyor'),
    feet_below_window:t('Check for a standing figure at the window','Cam yanında ayakta duran kişiyi incele'),
    window_mismatch:t('Figure in the other side window','Kişi diğer yan camda görünüyor'),
    window_unverified:t('Window position unverified','Cam konumu doğrulanamadı'),
    side_held:t('Subject visible on the required side at the end','Kişi sonda beklenen tarafta görünüyor'),
    side_loss:t('Check the missing figure at the end','Sonda görünmeyen kişiyi incele'),
    hold_unverified:t('Final position unverified','Son konum doğrulanamadı'),
    lead_crop:t('Check the main figure at the frame edge','Ana kişiyi kadraj sınırında incele'),
    stop_boundary:t('Review slight movement at the deadline','Hedef karedeki küçük hareketi incele'),
    late_stop:t('Feet move after the planned stop','Durma anından sonra ayak hareketi'),
    cut_count:t('Check the number of cuts','Kesme sayısını incele'),
    cut_timing:t('Cut outside the planned interval','Kesme beklenen aralığın dışında'),
    cut_on_time:t('Cut within the planned interval','Kesme beklenen aralıkta'),
    cabin_figure:t('Group includes a possible passenger','Grupta olası yolcu görünüyor'),
    subjects_visible:t('Expected count visible','Beklenen kişi sayısı görüldü'),
    subject_side:t('Subject on requested side','Kişi beklenen tarafta'),
    bend_return:t('Bend followed by a rise','Eğilme ve doğrulma gözlendi'),
    entry:t('Check the preceding view','Önceki görüntüyü kontrol et'),
    exit:t('Check the following view','Sonraki görüntüyü kontrol et'),
    local_jump:t('Abrupt local change','Bölgesel ani değişim'),
    crowd_reveal:t('More people come into view','Görünen kişi sayısı artıyor'),
    scale_reset:t('Sudden change in scale','Ani ölçek değişimi'),
    edge_crop:t('Vehicle at frame edge','Kadraj kenarında araç'),
    floor_crossing:t('Floor boundary crossed','Zemindeki sınır aşıldı'),
    missing_prop:t('Luggage unverified','Bagaj doğrulanamadı'),
    set_detail:t('Recurring set detail','Tekrarlanan dekor ayrıntısı'),
    floor_start:t('Starts beyond the floor boundary','Zemin sınırının ötesinde başlıyor'),
    screen_side:t('Check position against the fixed mark','Sabit işarete göre konumu incele'),
    grid_inventory:t('Opening prop count differs','Başlangıçtaki aksesuar sayısı farklı'),
    grid_layout:t('Opening row layout differs','Başlangıçtaki sıra düzeni farklı'),
    grid_quantity:t('Expected one vacant position','Bir konumun boşalması bekleniyordu'),
    grid_position:t('Check the bottom-right pickup','Sağ alt köşeden alımı kontrol et'),
    grid_unverified:t('Prop positions could not be compared','Aksesuar konumları karşılaştırılamadı'),
    paired_highlights:t('Check two vertical highlights','İki dikey parlamayı incele'),
    unverified_pair:t('Second person unverified','İkinci kişi doğrulanamadı'),
    head_lift:t('Rapid head lift','Başın hızla kalkması'),
    high_step:t('Sustained ankle height difference','Uzun süren ayak bileği yükseklik farkı'),
    interrupted_pullback:t('Cut during continuous pullback','Kesintisiz geri çekilme sırasında kesme'),
    texture_loss:t('Local loss of image detail','Bölgesel ayrıntı kaybı'),
    approach_stop:t('Approach ends in a pause','Yaklaşmanın sonunda duraksama'),
    blocked_view:t('Insufficient visibility','Görünürlük yetersiz'),
    short_sample:t('Short sample','Kısa örnek')
  }
  const status = {
    issue:t('Mismatch observed','Uyuşmazlık gözlendi'),
    clear:t('No mismatch observed','Uyuşmazlık gözlenmedi'),
    uncertain:t('Needs review','İnceleme gerekli')
  }
  const cues = signals.filter(s=>!s.uncertain).length
  const options = signals.map(s=>({
    label:(s.uncertain?t('Uncertain','Belirsiz'):t('Cue','İpucu'))+' · '+(labels[s.kind]??t('Check frames','Kareleri incele')),
    before:s.before, after:s.after
  }))
  observations.forEach(o=>options.push({
    label:t('Observation','Gözlem')+' · '+(labels[o.kind]??t('Check frames','Kareleri incele')),
    before:o.before, after:o.after
  }))
  if (assessment) assessment.frames.slice(1).forEach((after,i)=>options.push({
    label:t('Feedback comparison','Geri bildirim karşılaştırması'),before:assessment.frames[i],after
  }))
  const selected = options[index] ?? options[0]
  return <section className="boundary-review mt-4" data-take-review>
    <button type="button" data-take-open className="row py-3 font-medium text-accent" aria-expanded={open}
      onClick={()=>toggle(!open)}>
      <ColumnsIcon size={18}/>{t('Take continuity','Deneme sürekliliği')} · {t('Cues','İpuçları')} {cues}
      {signals.length>cues && <> · {t('Uncertain','Belirsiz')} {signals.length-cues}</>}
    </button>
    {open && <div className="space-y-3 leading-6">
      <p className="text-ink/75">{samples} {t('sampled frames','örnek kare')} · {t(
        'Automated cues guide review. A quiet scan can miss issues.',
        'Otomatik ipuçları incelemeye yön verir. Tarama bazı sorunları kaçırabilir.')}</p>
      {observations.length>0 && <ul data-take-observations className="text-sm text-ink/75">
        {observations.map((o,i)=><li key={i}>{o.before}–{o.after} · {labels[o.kind]}</li>)}
      </ul>}
      {selected && <>
        <label className="block">{t('Compare frames','Kareleri karşılaştır')}
          <select data-take-cue className="mt-1" value={index} onChange={e=>choose(Number(e.target.value))}>
            {options.map((o,i)=><option key={i} value={i}>{o.before}–{o.after} · {o.label}</option>)}
          </select>
        </label>
        <div data-take-pair className="grid grid-cols-2 gap-3" key={selected.before+'-'+selected.after}>
          <Still url={playback} slot="before" frame={selected.before} fps={fps} label={t('Earlier','Önceki')} onSeek={seek}/>
          <Still url={playback} slot="after" frame={selected.after} fps={fps} label={t('Later','Sonraki')} onSeek={seek}/>
        </div>
      </>}
      {assessment && <div data-take-assessment={assessment.status} className="space-y-2 border-t border-silver/70 pt-3">
        <h3 className="font-medium">{t('Independent review','Bağımsız inceleme')} · {status[assessment.status]}</h3>
        <p>{assessment.feedback}</p>
        <p className="text-ink/70">{assessment.source}</p>
        <p>{assessment.observed}</p>
        <p className="font-medium">{assessment.next}</p>
      </div>}
    </div>}
  </section>
}
