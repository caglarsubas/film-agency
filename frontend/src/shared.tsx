import { CheckCircleIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { motion, useReducedMotion, useMotionValue, useTransform, useSpring } from 'framer-motion'
import type { ReactNode } from 'react'

export function Result({value}: {value: string}) {
  const yes = value === 'GEÇER'
  const Icon = yes ? CheckCircleIcon : WarningCircleIcon
  return <span className={`row gap-1 rounded-md px-2 py-1 text-[11px] font-semibold tracking-wide ${yes ? 'bg-wash text-sea' : 'bg-amber-50 text-amber-900'}`}>
    <Icon weight="fill" size={15}/>{value}
  </span>
}

export function Loading({error, reload}: {error?: string; reload: () => void}) {
  return error
    ? <div className="surface space-y-4"><Alert message={error}/><button className="secondary" onClick={reload}>Yeniden dene</button></div>
    : <div role="status" aria-label="Yükleniyor" className="space-y-4">
        <div className="bone h-7 w-1/3"/><div className="bone h-14"/><div className="bone h-28"/>
      </div>
}

export function Alert({message}: {message?: string}) {
  return message && <p role="alert" className="row text-[13px] text-red-800">
    <WarningCircleIcon className="shrink-0" size={18}/>{message}
  </p>
}

export function Action({children, disabled}: {children: ReactNode; disabled?: boolean}) {
  const reduced = useReducedMotion()
  const pointer = useMotionValue(0)
  const x = useSpring(useTransform(pointer, [-.5, .5], [-2, 2]), {stiffness: 150, damping: 20})
  return <motion.button className="primary" type="submit" disabled={disabled}
    style={{x}} onPointerLeave={() => pointer.set(0)}
    onPointerMove={e => {
      if (disabled || reduced || e.pointerType !== 'mouse') return
      const rect = e.currentTarget.getBoundingClientRect()
      pointer.set((e.clientX - rect.left) / rect.width - .5)
    }}>{children}</motion.button>
}
