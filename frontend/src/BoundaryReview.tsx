import { useCallback, useEffect, useRef, useState } from 'react'
import { CaretLeftIcon, CaretRightIcon } from '@phosphor-icons/react'
import type { Clip } from './Library'
import { useLanguage } from './language'
import { Continuity } from './Continuity'
import './boundaryReview.css'

type FrameState = 'loading' | 'ready' | 'unchecked' | 'unavailable'
type Slot = 'before' | 'first' | 'middle' | 'last' | 'after'

export function Still({slot, url, fps, frame, label, title, onSeek, onVerify}: {
  onVerify?:(slot:Slot, n?:number)=>void
  slot:Slot; url:string; fps:number; frame?:number; label:string; title?:string; onSeek:(n:number)=>void
}) {
  const {t} = useLanguage()
  const ref = useRef<HTMLVideoElement>(null)
  const [state, setState] = useState<FrameState>('loading')

  useEffect(() => {
    const video = ref.current
    if (!video || frame === undefined) return
    const target = frame
    let callback: number | undefined
    let settled = false
    let sought = false
    let presented = false
    const timer = window.setTimeout(() => finish('unavailable'), 12000)
    function finish(result: FrameState) {
      if (settled) return
      settled = true
      window.clearTimeout(timer)
      if (callback !== undefined) video?.cancelVideoFrameCallback(callback)
      setState(result)
    }
    const failed = () => finish('unavailable')
    const supported = typeof video.requestVideoFrameCallback === 'function'
    // A fulfilled seek alone does not identify the decoded frame. Check the
    // presented timestamp, including when the first frame arrives before seeked.
    const sample: VideoFrameRequestCallback = (_, info) => {
      if (settled) return
      presented = Math.abs(info.mediaTime * fps - target) < .5
      if (sought) finish(presented ? 'ready' : 'unavailable')
      else callback = video.requestVideoFrameCallback(sample)
    }
    const seeked = () => {
      sought = true
      if (!supported) finish('unchecked')
      else if (presented) finish('ready')
    }
    const seek = () => {
      const time = (target + .1) / fps
      if (!Number.isFinite(video.duration) || time >= video.duration) return failed()
      if (supported) callback = video.requestVideoFrameCallback(sample)
      video.currentTime = time
    }
    video.addEventListener('loadedmetadata', seek, {once:true})
    video.addEventListener('seeked', seeked, {once:true})
    video.addEventListener('error', failed, {once:true})
    video.src = url
    return () => {
      settled = true
      window.clearTimeout(timer)
      if (callback !== undefined) video.cancelVideoFrameCallback(callback)
      video.removeEventListener('loadedmetadata', seek)
      video.removeEventListener('seeked', seeked)
      video.removeEventListener('error', failed)
      video.removeAttribute('src')
      video.load()
    }
  }, [frame, fps, url])

  useEffect(() => {
    if (state !== 'ready' || !onVerify) return
    onVerify(slot,frame)
    return () => onVerify(slot)
  }, [state,slot,frame,onVerify])

  const usable = frame !== undefined && (state === 'ready' || state === 'unchecked')
  return <button type="button" className="boundary-slot" data-boundary-slot={slot} data-frame={frame}
    data-state={frame === undefined ? 'absent' : state} disabled={!usable}
    onClick={() => { if (usable) onSeek(frame) }}>
    <span className="block">{label}</span>
    <span className="boundary-still">
      {frame !== undefined && <video ref={ref} muted playsInline preload="metadata"
        aria-hidden="true" disableRemotePlayback disablePictureInPicture/>}
      {!usable && <span>{frame === undefined ? '—' : state === 'loading' ? t('Seeking…','Aranıyor…')
        : t('Frame unavailable','Kareye erişilemiyor')}</span>}
    </span>
    {frame !== undefined && <>
      <span className="block numbers font-medium">{t('Frame','Kare')} {frame}</span>
      <span className="block text-ink/70">{title}</span>
      {state === 'unchecked' && <span className="block text-accent">{t('Estimated position','Tahmini konum')}</span>}
    </>}
  </button>
}

export function BoundaryReview({clip, url, clipPath, index, onShot, onSeek}: {
  clip:Clip; url:string; clipPath:string; index:number; onShot:(index:number)=>void; onSeek:(n:number)=>void
}) {
  const {t,language} = useLanguage()
  const [selection,choose] = useState<number>()
  const [ready, setReady] = useState<Partial<Record<Slot,number>>>({})
  const verify = useCallback((slot:Slot, frame?:number) => {
    setReady(current=>({...current,[slot]:frame}))
  },[])
  const previous = clip.markers[index-1]
  const current = clip.markers[index]
  const next = clip.markers[index+1]
  const start = current.frame
  const end = (next?.frame ?? clip.frames) - 1
  const cuts = []
  if (previous) cuts.push({frame:start, left:previous.title[language], right:current.title[language]})
  if (next) cuts.push({frame:next.frame, left:current.title[language], right:next.title[language]})
  const cut = cuts.find(c=>c.frame===selection) ?? cuts[0]
  const incoming = cut?.frame === start
  const verified = incoming ? ready.before===start-1 && ready.first===start
    : ready.last===end && ready.after===end+1
  return <section className="boundary-review" data-boundary-review aria-label={t('Shot boundaries','Plan sınırları')}>
    <div className="boundary-nav">
      <button type="button" data-boundary-prev aria-label={t('Previous shot','Önceki plan')}
        disabled={!previous} onClick={()=>onShot(index-1)}><CaretLeftIcon/></button>
      <div aria-live="polite">
        <strong className="font-medium">{current.title[language]}</strong>
        <span className="block numbers text-ink/70">{t('Frames','Kareler')} {start}–{end} · {index+1} / {clip.markers.length}</span>
      </div>
      <button type="button" data-boundary-next aria-label={t('Next shot','Sonraki plan')}
        disabled={!next} onClick={()=>onShot(index+1)}><CaretRightIcon/></button>
    </div>
    <div className="boundary-grid" key={index} data-cut-side={clip.review_key && cut
      ? (incoming ? 'incoming' : 'outgoing') : undefined}>
      <Still slot="before" url={url} fps={clip.fps} frame={previous ? start-1 : undefined}
        title={previous?.title[language]} label={t('Previous · last','Önceki · son')} onSeek={onSeek} onVerify={verify}/>
      <Still slot="first" url={url} fps={clip.fps} frame={start}
        title={current.title[language]} label={t('Current · first','Seçili · ilk')} onSeek={onSeek} onVerify={verify}/>
      <Still slot="last" url={url} fps={clip.fps} frame={end}
        title={current.title[language]} label={t('Current · last','Seçili · son')} onSeek={onSeek} onVerify={verify}/>
      <Still slot="after" url={url} fps={clip.fps} frame={next?.frame}
        title={next?.title[language]} label={t('Next · first','Sonraki · ilk')} onSeek={onSeek} onVerify={verify}/>
    </div>
    <p className="text-ink/70">{t(
      'Select a frame to see it in the player. Use the arrows to change shots.',
      'Kareyi oynatıcıda görmek için seçin. Planı değiştirmek için okları kullanın.')}</p>
    {clip.review_key && cut && <Continuity clip={clip} url={clipPath} reviewKey={clip.review_key}
      cuts={cuts} cutFrame={cut.frame} verified={verified} choose={choose} jump={onShot}/>}
  </section>
}
