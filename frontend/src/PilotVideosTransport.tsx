import { useEffect, useRef, useState, type RefObject } from 'react'
import { CaretLineLeftIcon, CaretLineRightIcon, PauseIcon, PlayIcon, SkipBackIcon } from '@phosphor-icons/react'
import { useLanguage } from './language'
import { names, type Provider } from './comparisonLabels'
import './PilotVideos.css'

type Props = {columns:RefObject<HTMLDivElement|null>; fps:number; refresh:()=>void}
type Problem = {kind:'load'|'play'|'wait'; provider?:Provider}

function clock(seconds:number) {
  const ms = Math.round(seconds*1000)
  return `${Math.floor(ms/60000)}:${String(Math.floor(ms/1000)%60).padStart(2,'0')}.${String(ms%1000).padStart(3,'0')}`
}

// The pilot has a common five-second target. Limit comparison to the actual
// shared interval. Native controls are available separately and never drive it.
export function PilotVideosTransport({columns, fps, refresh}:Props) {
  const {t} = useLanguage()
  const [individual, setIndividual] = useState(false)
  const [duration, setDuration] = useState(0)
  const [position, setPosition] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [problem, setProblem] = useState<Problem>()
  const tracks = useRef<HTMLVideoElement[]>([])
  const run = useRef(0)
  const animation = useRef(0)
  const timer = useRef(0)

  function stop() {
    run.current++
    cancelAnimationFrame(animation.current)
    clearTimeout(timer.current)
    for (const v of tracks.current) v.pause()
    setPlaying(false)
  }

  function seek(seconds:number) {
    stop()
    const time = Math.max(0, Math.min(duration, seconds))
    setPosition(time)
    for (const v of tracks.current) {
      if (!v.error && v.readyState && Math.abs(v.currentTime-time) > .0001) v.currentTime = time
    }
  }

  useEffect(() => {
    const videos = Array.from(columns.current?.querySelectorAll<HTMLVideoElement>('video[data-compare-video]') ?? [])
    tracks.current = videos
    const timeout = window.setTimeout(() => {
      const missing = videos.find(v => !Number.isFinite(v.duration) || v.duration <= 0)
      if (!individual && missing) setProblem({kind:'load', provider:missing.dataset.compareVideo as Provider})
    }, 8000)
    const ready = () => {
      const failed = videos.find(v => v.error)
      if (failed) {
        clearTimeout(timeout)
        stop()
        setDuration(0)
        setProblem({kind:'load', provider:failed.dataset.compareVideo as Provider})
      } else if (videos.length >= 2 && videos.every(v => Number.isFinite(v.duration) && v.duration > 0)) {
        clearTimeout(timeout)
        setProblem(current => current?.kind === 'load' ? undefined : current)
        setDuration(Math.min(...videos.map(v=>v.duration)))
      }
    }
    const hide = () => { if (document.hidden) stop() }
    for (const v of videos) {
      v.pause()
      v.controls = individual
      if (!individual) {
        v.muted = true
        v.playbackRate = 1
        v.preload = 'auto'
        if (v.readyState && !v.error) v.currentTime = 0
        for (const event of ['durationchange','loadedmetadata','error']) v.addEventListener(event, ready)
      }
    }
    setPosition(0)
    setDuration(0)
    setProblem(undefined)
    setPlaying(false)
    if (!individual) ready()
    document.addEventListener('visibilitychange', hide)
    return () => {
      document.removeEventListener('visibilitychange', hide)
      clearTimeout(timeout)
      run.current++
      cancelAnimationFrame(animation.current)
      clearTimeout(timer.current)
      for (const v of videos) {
        v.pause()
        for (const event of ['durationchange','loadedmetadata','error']) v.removeEventListener(event, ready)
      }
    }
  }, [columns, individual])

  async function toggle() {
    const videos = tracks.current
    const [lead] = videos
    if (!lead || !duration) return
    if (playing) { seek(lead.currentTime); return }
    const start = position >= duration ? 0 : position
    seek(start)
    const token = run.current
    setProblem(undefined)
    setPlaying(true)
    function interrupt(kind:'wait'|'play') {
      if (token !== run.current) return
      // Return every decoder to the last point all of them reached.
      seek(Math.min(...videos.map(v => v.currentTime)))
      setProblem({kind})
    }
    timer.current = window.setTimeout(()=>interrupt('wait'), 8000)
    try {
      await Promise.all(videos.map(v=>v.play()))
    } catch {
      interrupt('play')
      return
    }
    if (token !== run.current) return
    clearTimeout(timer.current)

    let checkpoint = performance.now()
    let previous = videos.map(v => v.currentTime)
    let seeking = videos.map(v => v.seeking)
    function tick() {
      if (token !== run.current) return
      const time = lead.currentTime
      if (time >= duration || videos.some(v => v.ended)) { seek(duration); return }
      if (videos.some(v => v.paused || (!v.seeking && v.readyState < 2))) {
        interrupt('wait')
        return
      }
      const now = performance.now()
      if (now - checkpoint >= 350) {
        if (videos.some((v,i) => v.currentTime === previous[i] || (seeking[i] && v.seeking))) {
          interrupt('wait')
          return
        }
        checkpoint = now
        previous = videos.map(v => v.currentTime)
        seeking = videos.map(v => v.seeking)
      }
      setPosition(time)
      for (const v of videos.slice(1)) {
        if (!v.seeking && Math.abs(v.currentTime-time) > .045) v.currentTime = time
      }
      animation.current = requestAnimationFrame(tick)
    }
    tick()
  }

  function step(direction:number) {
    const time = playing ? tracks.current[0].currentTime : position
    const frame = direction > 0 ? Math.floor(time*fps + .0001)+1 : Math.ceil(time*fps - .0001)-1
    seek(frame/fps)
  }

  const label = playing ? t('Pause all','Tümünü duraklat') : t('Play all','Tümünü oynat')
  return <section className="pilot-playback" data-linked={!individual} aria-label={t('Playback','Oynatma')}>
    <div className="pilot-modes" role="group" aria-label={t('Playback mode','Oynatma modu')}>
      <button type="button" data-compare-mode="linked" aria-pressed={!individual} onClick={()=>setIndividual(false)}>
        {t('Together','Birlikte')}
      </button>
      <button type="button" data-compare-mode="individual" aria-pressed={individual} onClick={()=>setIndividual(true)}>
        {t('Individual','Ayrı ayrı')}
      </button>
    </div>
    {individual ? <p className="note text-sm">{t('Use the controls on each video.', 'Her videonun kendi denetimlerini kullanın.')}</p> : <>
      <div className="pilot-actions">
        <button type="button" data-compare-reset disabled={!duration} onClick={()=>seek(0)}
          aria-label={t('Return to start','Başa dön')}><SkipBackIcon weight="fill"/></button>
        <button type="button" data-compare-prev disabled={!duration || position<=0} onClick={()=>step(-1)}
          aria-label={t('Previous frame','Önceki kare')}><CaretLineLeftIcon weight="bold"/></button>
        <button type="button" data-compare-play disabled={!duration} aria-pressed={playing}
          onClick={()=>void toggle()} aria-label={label}>
          {playing ? <PauseIcon weight="fill"/> : <PlayIcon weight="fill"/>}
          <span>{label}</span>
        </button>
        <button type="button" data-compare-next disabled={!duration || position>=duration} onClick={()=>step(1)}
          aria-label={t('Next frame','Sonraki kare')}><CaretLineRightIcon weight="bold"/></button>
      </div>
      <div className="pilot-time numbers">
        <input type="range" data-compare-seek min={0} max={duration} step="any" value={position} disabled={!duration}
          aria-label={t('Shared timeline','Ortak zaman çizgisi')} aria-valuetext={clock(position)}
          onKeyDown={e=>{
            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
              e.preventDefault()
              step(e.key === 'ArrowRight' ? 1 : -1)
            }
          }} onChange={e=>seek(e.target.valueAsNumber)}/>
        <span>{clock(position)} / {clock(duration)}</span>
      </div>
      {problem ? <p className="pilot-warning" role="alert">
        {problem.kind === 'load' && problem.provider ? names[problem.provider] + ' · ' + t(
          'Cannot load this video. Try individual playback or recheck the files.',
          'Video açılamadı. Ayrı ayrı oynatın veya dosyaları yeniden kontrol edin.') :
          problem.kind === 'play' ? t('Playback failed. All videos paused.', 'Oynatma başarısız. Tüm videolar duraklatıldı.') :
            t('Playback interrupted. Press play to resume together.', 'Oynatma kesildi. Birlikte sürdürmek için oynatın.')}
        <button type="button" onClick={refresh}>{t('Retry','Yeniden dene')}</button>
      </p> : !duration && <p className="note text-sm" role="status">{t('Loading local videos…','Yerel videolar yükleniyor…')}</p>}
    </>}
  </section>
}
