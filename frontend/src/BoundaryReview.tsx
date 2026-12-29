import { useEffect, useRef, useState } from 'react'
import { CaretLeftIcon, CaretRightIcon } from '@phosphor-icons/react'
import type { Clip } from './Library'
import { useLanguage } from './language'
import './boundaryReview.css'

type FrameState = 'loading' | 'ready' | 'unchecked' | 'unavailable'
type Slot = 'before' | 'first' | 'last' | 'after'

function Still({slot, url, fps, frame, label, title, onSeek}: {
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

export function BoundaryReview({clip, url, index, onShot, onSeek}: {
  clip:Clip; url:string; index:number; onShot:(index:number)=>void; onSeek:(n:number)=>void
}) {
  const {t,language} = useLanguage()
  const previous = clip.markers[index-1]
  const current = clip.markers[index]
  const next = clip.markers[index+1]
  const start = current.frame
  const end = (next?.frame ?? clip.frames) - 1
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
    <div className="boundary-grid" key={index}>
      <Still slot="before" url={url} fps={clip.fps} frame={previous ? start-1 : undefined}
        title={previous?.title[language]} label={t('Previous · last','Önceki · son')} onSeek={onSeek}/>
      <Still slot="first" url={url} fps={clip.fps} frame={start}
        title={current.title[language]} label={t('Current · first','Seçili · ilk')} onSeek={onSeek}/>
      <Still slot="last" url={url} fps={clip.fps} frame={end}
        title={current.title[language]} label={t('Current · last','Seçili · son')} onSeek={onSeek}/>
      <Still slot="after" url={url} fps={clip.fps} frame={next?.frame}
        title={next?.title[language]} label={t('Next · first','Sonraki · ilk')} onSeek={onSeek}/>
    </div>
    <p className="text-ink/70">{t(
      'Select a frame to inspect it in the player. The shot stays pinned until you choose another marker or use the arrows.',
      'Kareyi oynatıcıda incelemek için seçin. Başka bir işaret seçene veya okları kullanana kadar plan sabit kalır.')}</p>
  </section>
}
