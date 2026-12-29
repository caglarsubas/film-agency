import { useEffect, useState } from 'react'
import { MoonStarsIcon, SunIcon } from '@phosphor-icons/react'
import { useLanguage } from './language'

const key = 'pictal.theme'
type Theme = 'light' | 'dark'

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme
  document.querySelector('meta[name="theme-color"]')?.setAttribute(
    'content', theme === 'light' ? '#FBF8F7' : '#141618',
  )
}

export function useTheme() {
  // The synchronous bootstrap has already applied the saved theme before paint.
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.dataset.theme === 'light' ? 'light' : 'dark')
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key !== key && event.key !== null) return
      const next = event.newValue === 'light' ? 'light' : 'dark'
      apply(next)
      setTheme(next)
    }
    window.addEventListener('storage', sync)
    return () => window.removeEventListener('storage', sync)
  }, [])

  function toggle() {
    const next = theme === 'dark' ? 'light' : 'dark'
    apply(next)
    setTheme(next)
    try {
      localStorage.setItem(key, next)
    } catch {
      // The current document still supports theme changes without persistence.
    }
  }
  return {dark: theme === 'dark', toggle}
}

export function ThemeSwitch({dark, toggle}: ReturnType<typeof useTheme>) {
  const {t} = useLanguage()
  const Icon = dark ? SunIcon : MoonStarsIcon
  return <button type="button" role="switch" aria-checked={dark}
    aria-label={t('Dark mode', 'Koyu tema')}
    title={dark ? t('Switch to light mode', 'Açık temaya geç') : t('Switch to dark mode', 'Koyu temaya geç')}
    className="grid size-11 shrink-0 place-items-center rounded-md border border-silver hover:bg-silver/25"
    onClick={toggle}>
    <Icon size={22} aria-hidden="true"/>
  </button>
}
