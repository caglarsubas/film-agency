import './style.css'
import { createRoot } from 'react-dom/client'
import { useState } from 'react'
import { FilmReelIcon, LockKeyIcon, WifiSlashIcon, CaretDownIcon } from '@phosphor-icons/react'
import { MotionConfig } from 'framer-motion'
import { type Project, type Work, session, useResource } from './api'
import { Loading } from './shared'
import { Workspace } from './Workspace'
import harbour from './art/harbour.svg'
import radio from './art/radio.svg'
import mark from './art/mark.svg'

function Header() {
  return <header className="bg-[#142522] text-white">
    <div className="shell row min-h-16 justify-between px-4 sm:px-7">
      <div className="row gap-3">
        <img src={mark} alt="" className="size-7"/>
        <span className="text-[19px] font-semibold tracking-[-.045em]">Film Agency</span>
        <span className="ml-2 hidden border-l border-white/20 pl-5 text-[13px] text-[#c5d4cf] md:block">Çalışma masası</span>
      </div>
      <div className="row flex-col items-start gap-0.5 text-xs sm:flex-row sm:items-center sm:gap-4 sm:text-[13px]">
        <span className="row text-[#ade4d3]"><WifiSlashIcon size={18}/>Çevrimdışı</span>
        <span className="row border-white/20 text-[#d0dad7] sm:border-l sm:pl-4"><LockKeyIcon size={16}/>Üretim kapalı</span>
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
  const projects = useResource<Project[]>('/api/projects')
  const [selected, setSelected] = useState(sessionStorage.getItem(selectKey))
  if (!projects.data) return <div className="shell p-6"><Loading {...projects}/></div>
  const entries = projects.data.flatMap(project => project.works.map(work => ({project, work})))
  const current = entries.find(({project, work}) => selection(project, work) === selected) ?? entries[0]
  if (!current) return <p className="shell p-6">Çalışma bulunamadı. Yerel örnek verilerin kurulumunu kontrol edin.</p>
  const { project, work } = current
  const value = selection(project, work)
  const choose = (key: string) => {
    sessionStorage.setItem(selectKey, key)
    setSelected(key)
  }

  return <div className="shell grid min-h-[calc(100dvh-4rem)] lg:grid-cols-[262px_1fr] xl:grid-cols-[288px_1fr]">
    <aside aria-label="Yapımlar" className="hidden border-r border-line bg-white px-4 py-8 lg:block">
      <div className="row mb-4 justify-between px-3"><h2 className="eyebrow">Yapımlar</h2><span className="mono text-muted">{projects.data.length}</span></div>
      {projects.data.map(p => <details key={p.project_id} open className="mb-4 border-b border-line pb-4">
        <summary className="row px-3 py-2.5">
          <FilmReelIcon className="text-sea" size={21} weight="duotone"/>
          <span className="text-[15px] font-semibold tracking-tight">{p.name}</span>
          <CaretDownIcon size={15} className="caret ml-auto rotate-[-90deg] text-muted transition-transform"/>
        </summary>
        {p.works.map(w => {
          const key = selection(p, w)
          const active = key === value
          return <button key={w.work_id} data-work-id={w.work_id} aria-pressed={active} onClick={() => choose(key)}
            className={`row mt-1 w-full gap-3 rounded-lg p-2.5 text-left ${active ? 'bg-wash text-sea' : 'hover:bg-paper'}`}>
            <span className="h-[42px] w-[60px] shrink-0 overflow-hidden rounded-md bg-paper [&_img]:size-full [&_img]:object-cover [&_img]:object-[81%]"><Poster work={w}/></span>
            <span><span className="mono block text-[11px] text-muted">{w.episode_id} · {w.scene}</span>
              <span className="block text-[13px] font-medium tracking-[-.01em]">{w.title}</span>
            </span>
          </button>
        })}
      </details>)}
      <p className="note mx-3">Örnek yapımlar bu cihazda tutulur. Canlı panele veri gönderilmez.</p>
    </aside>
    <main className="min-w-0 px-4 py-5 sm:px-7 sm:py-7 xl:px-10 xl:py-8">
      <div className="mb-4 lg:hidden">
        <label htmlFor="work" className="eyebrow mb-1.5">Yapım ve sahne</label>
        <select value={value} id="work" onChange={e => choose(e.target.value)}>
          {entries.map(({work: w, project: p}) => <option key={selection(p,w)} value={selection(p,w)}>{p.name} · {w.episode_id} · {w.scene} · {w.title}</option>)}
        </select>
      </div>
      <div className="cover">
        <Poster work={work}/>
        <p className="row mb-2 text-sm font-medium text-[#e0ebe8]">
          {project.name}<span aria-hidden="true" className="opacity-60">/</span>
          <span className="mono">Bölüm {work.episode_id.replace(/^E/, '')}</span>
          <span aria-hidden="true" className="opacity-60">/</span><span className="mono">{work.scene}</span>
        </p>
        <h1 className="text-[clamp(1.7rem,3vw,2.75rem)] font-semibold leading-[1.1] tracking-[-.045em]">{work.title}</h1>
        <div className="row mt-4 text-xs text-[#d7e3df]"><span className="mono">{work.work_id}</span><span>·</span>Örnek çalışma</div>
      </div>
      <Workspace key={value} project={project} work={work}/>
    </main>
  </div>
}

createRoot(document.getElementById('root')!).render(
  <MotionConfig reducedMotion="user"><Header/><Studio/></MotionConfig>,
)
