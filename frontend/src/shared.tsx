import { CheckCircleIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { motion, useReducedMotion, useMotionValue, useTransform, useSpring } from 'framer-motion'
import type { ReactNode } from 'react'
import { useLanguage } from './language'

export function Result({value}: {value: string}) {
  const {t} = useLanguage()
  const yes = value === 'GEÇER'
  const Icon = yes ? CheckCircleIcon : WarningCircleIcon
  const label = yes ? 'Pass' : value === 'DÜZELT' ? 'Revise' : 'Unverified'
  return <span className={`row gap-1.5 font-medium ${yes ? 'text-carriage' : 'text-ink'}`}>
    <Icon weight={yes ? 'fill' : 'regular'} size={18}/>{t(label, value)}
  </span>
}

export function Loading({error, reload}: {error?: string; reload: () => void}) {
  const {t} = useLanguage()
  return error
    ? <div className="surface space-y-4"><Alert message={error}/><button className="secondary" onClick={reload}>{t('Try again', 'Yeniden dene')}</button></div>
    : <div role="status" aria-label={t('Loading', 'Yükleniyor')} className="space-y-4">
        <div className="bone h-7 w-1/3"/><div className="bone h-14"/><div className="bone h-28"/>
      </div>
}

export function Alert({message}: {message?: string}) {
  const {errorText} = useLanguage()
  return message && <p role="alert" className="row text-ink">
    <WarningCircleIcon className="shrink-0" size={20}/>{errorText(message)}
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
