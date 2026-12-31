import './style.css'
import { createRoot } from 'react-dom/client'
import { lazy, Suspense, useState, useSyncExternalStore } from 'react'
import { CaretLeftIcon, FilmReelIcon, LockKeyIcon, WifiSlashIcon, CaretDownIcon } from '@phosphor-icons/react'
import { MotionConfig } from 'framer-motion'
import { type Project, type Work, session, useResource } from './api'
import { LanguageProvider, useLanguage } from './language'
import { Loading } from './shared'
import { ThemeSwitch, useTheme } from './theme'
import { Library } from './Library'
import harbour from './art/harbour.svg'
import radio from './art/radio.svg'

const Workspace = lazy(async () => ({default: (await import('./Workspace')).Workspace}))

function Header() {
  const {language, choose, t} = useLanguage()
  const theme = useTheme()
  return <header className="border-b border-silver">
    <div className="shell row min-h-[76px] justify-between px-4 sm:px-7 md:min-h-[88px]">
      <div className="row gap-6">
        {__PICTAL_ASSETS__
          ? <img alt="Pictal" src={theme.dark ? '/brand/pictal-horizontal-paper.svg' : '/brand/pictal-horizontal-ink.svg'} className="my-3 w-[108px] sm:w-[132px]"/>
          : <span className="text-3xl font-medium">Pictal</span>}
        <span className="hidden border-l border-silver pl-6 text-ink/70 md:block">{t('Studio', 'Stüdyo')}</span>
      </div>
      <div className="row gap-2 sm:gap-4">
        <span className="row" title={t('Offline', 'Çevrimdışı')}><WifiSlashIcon size={20} aria-hidden="true"/>
          <span className="max-[429px]:sr-only">{t('Offline', 'Çevrimdışı')}</span>
        </span>
        <span className="row hidden border-l border-silver pl-6 sm:flex">
          <LockKeyIcon size={18}/>{t('Production locked', 'Üretim kapalı')}
        </span>
        <ThemeSwitch {...theme}/>
        <div className="row gap-0 rounded-md border border-silver p-0.5" role="group" aria-label={t('Language', 'Dil')}>
          {(['en','tr'] as const).map(code =>
            <button key={code} lang={code} aria-pressed={language === code}
              title={code === 'en' ? 'English' : 'Türkçe'} onClick={() => choose(code)}
              className="min-h-9 min-w-[38px] rounded font-medium hover:bg-silver/20 aria-pressed:bg-ink aria-pressed:text-paper sm:min-w-11">
              {code.toUpperCase()}
            </button>)}
        </div>
      </div>
    </div>
  </header>
}

function Poster({work}: {work: Work}) {
  const art = work.work_id === 'D02-S04' ? radio : harbour
  return <img alt="" src={art} className={work.scene === 'S06' ? 'night' : ''}/>
}

const selectKey = session + '/selection'
function selection(project: Project, work: Work) {
  return JSON.stringify([project.project_id, work.work_id])
}

function Studio() {
  const {t, example} = useLanguage()
  const projects = useResource<Project[]>('/api/projects')
  const [selected, setSelected] = useState(sessionStorage.getItem(selectKey))
  if (!projects.data) return <div className="shell p-6"><Loading {...projects}/></div>
  const entries = projects.data.flatMap(project => project.works.map(work => ({project, work})))
  const current = entries.find(({project, work}) => selection(project, work) === selected) ?? entries[0]
  if (!current) return <p className="shell p-6">{t('No scenes found. Check the local sample data.', 'Çalışma bulunamadı. Yerel örnek verilerin kurulumunu kontrol edin.')}</p>
  const { project, work } = current
  const value = selection(project, work)
  const choose = (key: string) => {
    sessionStorage.setItem(selectKey, key)
    setSelected(key)
  }
  const name = (p: Project) => example(p.project_id, p.name)
  const title = (p: Project, w: Work) => example(p.project_id, w.title, w.work_id)

  return <div className="shell grid min-h-[calc(100dvh-89px)] lg:grid-cols-[270px_1fr] xl:grid-cols-[300px_1fr]">
    <aside aria-label={t('Productions', 'Yapımlar')} className="hidden border-r border-silver px-4 py-8 lg:block">
      <div className="row mb-4 justify-between px-3">
        <h2>{t('Productions', 'Yapımlar')}</h2><span className="numbers text-ink/65">{projects.data.length}</span>
      </div>
      {projects.data.map(p => <details key={p.project_id} open className="mb-4 border-b border-silver/70 pb-4">
        <summary className="row px-3 py-2.5">
          <FilmReelIcon size={21}/>
          <span className="font-medium tracking-tight">{name(p)}</span>
          <CaretDownIcon size={16} className="caret ml-auto rotate-[-90deg] transition-transform"/>
        </summary>
        {p.works.map(w => {
          const key = selection(p, w)
          const active = key === value
          return <button key={w.work_id} data-work-id={w.work_id} aria-pressed={active} onClick={() => choose(key)}
            className="row mt-1 w-full gap-3 rounded-md p-2.5 text-left hover:bg-silver/20 aria-pressed:bg-silver/35">
            <span className="h-12 w-14 shrink-0 overflow-hidden rounded bg-silver [&_img]:size-full [&_img]:object-cover [&_img]:object-[81%] xl:w-16"><Poster work={w}/></span>
            <span><span className="numbers block text-ink/70">{w.episode_id} · {w.scene}</span>
              <span className="block font-medium tracking-[-.02em]">{title(p, w)}</span>
            </span>
          </button>
        })}
      </details>)}
      <p className="note mx-3">{t('Sample productions stay on this device. Nothing is sent to the live panel.', 'Örnek yapımlar bu cihazda tutulur. Canlı panele veri gönderilmez.')}</p>
    </aside>
    <main className="min-w-0 px-4 py-5 sm:px-7 sm:py-7 xl:px-10 xl:py-8">
      <div className="mb-4 lg:hidden">
        <label htmlFor="work" className="mb-1.5">{t('Production and scene', 'Yapım ve sahne')}</label>
        <select value={value} id="work" onChange={e => choose(e.target.value)}>
          {entries.map(({work: w, project: p}) =>
            <option key={selection(p,w)} value={selection(p,w)}>{name(p)} · {w.episode_id} · {w.scene}</option>)}
        </select>
      </div>
      <div className="cover">
        <div className="flex min-w-0 flex-col justify-between gap-3 px-5 py-4 md:min-h-[214px] md:p-6 xl:min-h-[230px] xl:p-8">
          <p className="row flex-wrap">
            <span className="h-0.5 w-6 bg-brass" aria-hidden="true"/>
            {name(project)} <span aria-hidden="true" className="opacity-60">/</span>
            <span className="numbers">{t('Episode', 'Bölüm')} {work.episode_id.replace(/^E/, '')}</span>
          </p>
          <h1 className="font-display text-[clamp(2.4rem,4.2vw,4.6rem)] leading-[1.03] tracking-[-.02em]">{title(project, work)}</h1>
          <div className="numbers row text-paper/85">{work.work_id}<span>·</span>{t('Sample scene', 'Örnek sahne')}</div>
        </div>
        <div className="relative order-first h-[116px] sm:h-[165px] md:order-last md:h-auto"><Poster work={work}/></div>
      </div>
      <Suspense fallback={<p role="status">{t('Loading workspace…', 'Çalışma alanı açılıyor…')}</p>}>
        <Workspace key={value} project={project} work={work}/>
      </Suspense>
    </main>
  </div>
}

const PilotSubmission = lazy(() => import('./PilotSubmission'))
const PilotVideos = lazy(() => import('./PilotVideos'))
const ArchivedTakes = lazy(() => import('./ArchivedTakes'))
const DirectorReview = lazy(() => import('./DirectorReview'))
const Repairs = lazy(() => import('./Repairs'))
const Collected = lazy(() => import('./Collected'))
const currentHash = () => window.location.hash
function onHashChange(notify: () => void) {
  window.addEventListener('hashchange', notify)
  return () => window.removeEventListener('hashchange', notify)
}

function Screen() {
  const hash = useSyncExternalStore(onHashChange, currentHash)
  const {t} = useLanguage()
  const rehearsal = hash === '#pilot-rehearsal'
  const videos = rehearsal || hash === '#pilot-videos'
  const archive = hash === '#archived-takes'
  const director = /^#collected\/director(\/[1-9]\d{0,5})?$/.test(hash)
  const collected = director || /^#collected(\/(review|linked|conflicts|shared|alternates|history|rehearsals|archive-records|notes|issues|uncertain|decisions|voice-tests|sources|candidates|project-only|other-project|prompt|unknown|unmatched|jobs|catalog|references))?$/.test(hash)
  const repairs = hash === '#repairs' || hash.startsWith('#repairs/')
  const submission = hash === '#work=demo-D01-S04'
  if (!videos && !archive && !collected && !repairs && !hash.startsWith('#work=')) return <Library><Studio/></Library>
  return <main className={`mx-auto px-4 pb-12 sm:px-7 ${videos || archive || collected || repairs ? 'max-w-[1350px]' : 'max-w-[1100px]'}`}>
    <nav className="row my-4 flex-wrap justify-between gap-x-6 text-sm font-medium text-accent sm:text-base">
      <a href="/" className="row py-1 hover:underline"><CaretLeftIcon/>{t('Back to Studio','Stüdyoya dön')}</a>
      <div className="row flex-wrap gap-x-6">
        {videos && <a href="#work=demo-D01-S04" className="py-1 hover:underline">{t('Pilot submission','Pilot başvurusu')}</a>}
        {!videos && <a href="#pilot-videos" className="py-1 hover:underline">{t('Pilot videos','Pilot videoları')}</a>}
        {!collected && <a href="#collected" className="py-1 hover:underline">{t('Collected videos','Toplanan videolar')}</a>}
        {!archive && <a href="#archived-takes" className="py-1 hover:underline">{t('Archived takes','Arşiv denemeleri')}</a>}
      </div>
    </nav>
    <Suspense fallback={<p role="status">{t('Loading…','Açılıyor…')}</p>}>
      {repairs ? <Repairs route={hash}/> : videos ? <PilotVideos key={hash} rehearsal={rehearsal}/> : archive ? <ArchivedTakes/> : director ? <DirectorReview route={hash}/> : collected ? <Collected route={hash}/> : submission ? <PilotSubmission/> :
        <p role="alert">{t('Unknown local submission.', 'Yerel başvuru bulunamadı.')}</p>}
    </Suspense>
  </main>
}

createRoot(document.getElementById('root')!).render(
  <MotionConfig reducedMotion="user"><LanguageProvider><Header/><Screen/></LanguageProvider></MotionConfig>,
)
