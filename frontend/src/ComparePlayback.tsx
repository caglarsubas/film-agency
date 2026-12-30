import { useEffect, useRef, useState, type RefObject } from 'react'
import { PauseIcon, PlayIcon, SkipBackIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { useLanguage } from './language'
import { names, type Provider } from './comparisonLabels'
import './comparison.css'

export function Screen({title, provider, src}: {title: string; provider: Provider; src: string}) {
  const {t} = useLanguage()
  const [error, setError] = useState(false)
  return <div className="cmp-screen">
    <video data-compare-video={provider} src={src} aria-label={names[provider] + ' · ' + title}
      muted controls playsInline preload="metadata" disableRemotePlayback onError={() => setError(true)}/>
    {error && <div className="cmp-empty" role="alert"><WarningCircleIcon size={23}/>
      {t('Local take unavailable.', 'Yerel denemeye erişilemiyor.')}</div>}
  </div>
}

function clock(value: number) {
  const tenths = Math.floor(value * 10)
  return `${Math.floor(tenths / 600)}:${String(Math.floor(tenths / 10) % 60).padStart(2, '0')}.${tenths % 10}`
}

// Native controls remain independent. During linked playback the longest
// stream supplies media time, so buffering never advances a separate clock.
export function Transport({columns}: {columns: RefObject<HTMLDivElement | null>}) {
  const {t} = useLanguage()
  const [position, setPosition] = useState(0)
  const [duration, setDuration] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [failed, setFailed] = useState(false)
  const tracks = useRef<HTMLVideoElement[]>([])
  const frame = useRef(0)
  const generation = useRef(0)
  const linked = useRef(false)

  function stop(except?: HTMLVideoElement) {
    generation.current++
    linked.current = false
    cancelAnimationFrame(frame.current)
    for (const v of tracks.current) if (v !== except) v.pause()
    setPlaying(false)
  }

  useEffect(() => {
    const videos = Array.from(columns.current?.querySelectorAll<HTMLVideoElement>('video[data-compare-video]') ?? [])
    const ready = () => {
      tracks.current = videos.filter(v => !v.error && Number.isFinite(v.duration) && v.duration > 0)
        .sort((a, b) => b.duration - a.duration)
      // A slow local read must not leave an already selected player behind.
      const waiting = videos.some(v => !v.error && !tracks.current.includes(v))
      setDuration(waiting ? 0 : tracks.current[0]?.duration ?? 0)
    }
    const independent = (event: Event) => {
      if (linked.current) stop(event.currentTarget as HTMLVideoElement)
    }
    const unavailable = () => { stop(); ready() }
    ready()
    for (const v of videos) {
      v.addEventListener('durationchange', ready)
      v.addEventListener('loadedmetadata', ready)
      v.addEventListener('error', unavailable)
      v.addEventListener('pointerdown', independent)
      v.addEventListener('keydown', independent)
    }
    return () => {
      generation.current++
      cancelAnimationFrame(frame.current)
      for (const v of videos) {
        v.pause()
        v.removeEventListener('durationchange', ready)
        v.removeEventListener('loadedmetadata', ready)
        v.removeEventListener('error', unavailable)
        v.removeEventListener('pointerdown', independent)
        v.removeEventListener('keydown', independent)
      }
    }
  }, [columns])

  function seek(seconds: number) {
    stop()
    setPosition(seconds)
    for (const v of tracks.current) v.currentTime = Math.min(seconds, v.duration)
  }

  async function toggle() {
    const [lead, ...others] = tracks.current
    if (!lead) return
    if (playing) { seek(lead.currentTime); return }
    const start = position >= lead.duration ? 0 : position
    seek(start)
    const run = generation.current
    linked.current = true
    setPlaying(true)
    setFailed(false)
    try {
      await Promise.all(tracks.current.filter(v => start < v.duration).map(v => v.play()))
    } catch {
      if (run === generation.current) { stop(); setFailed(true) }
      return
    }
    function tick() {
      if (run !== generation.current) return
      if (lead.ended || lead.paused) { seek(lead.ended ? lead.duration : lead.currentTime); return }
      const now = lead.currentTime
      setPosition(now)
      for (const v of others) {
        // Shorter clips hold their last frame. Never roll them back to the start.
        const target = Math.min(now, v.duration)
        if (!v.seeking && Math.abs(v.currentTime - target) > .09) v.currentTime = target
      }
      frame.current = requestAnimationFrame(tick)
    }
    tick()
  }

  return <div className="cmp-player">
    <button type="button" data-compare-reset disabled={!duration} onClick={() => seek(0)}
      aria-label={t('Return to start','Başa dön')}><SkipBackIcon weight="fill" size={17}/></button>
    <button type="button" data-compare-play disabled={!duration} aria-pressed={playing} onClick={() => void toggle()}
      aria-label={playing ? t('Pause all','Tümünü duraklat') : t('Play all','Tümünü oynat')}>
      {playing ? <PauseIcon weight="fill" size={19}/> : <PlayIcon weight="fill" size={19}/>}
      <span>{playing ? t('Pause all','Duraklat') : t('Play all','Birlikte oynat')}</span>
    </button>
    <input type="range" data-compare-seek min={0} max={duration} step="0.01" value={position}
      disabled={!duration} aria-label={t('Shared timeline','Ortak zaman çizgisi')} aria-valuetext={clock(position)}
      onChange={e => seek(e.target.valueAsNumber)}/>
    <span className="numbers">{clock(position)} / {clock(duration)}</span>
    {failed && <p role="alert">{t('Playback stopped. Check the local clips.', 'Oynatma durdu. Yerel klipleri kontrol edin.')}</p>}
  </div>
}
