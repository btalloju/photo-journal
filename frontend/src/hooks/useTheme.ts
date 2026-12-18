import { useCallback, useEffect, useState } from 'react'

type ThemePreference = 'light' | 'dark' | 'system'

const STORAGE_KEY = 'theme'

function resolveIsDark(preference: ThemePreference): boolean {
  if (preference === 'system') {
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  }
  return preference === 'dark'
}

function applyTheme(preference: ThemePreference): void {
  document.documentElement.classList.toggle('dark', resolveIsDark(preference))
}

/**
 * Only reads/writes the same localStorage key the inline no-flash script (in
 * index.html) already resolved before first paint — this hook never owns the
 * initial decision, just keeps the class in sync after the user changes it.
 */
export function useTheme(): {
  preference: ThemePreference
  setPreference: (preference: ThemePreference) => void
} {
  const [preference, setPreferenceState] = useState<ThemePreference>(() => {
    const stored = localStorage.getItem(STORAGE_KEY)
    return stored === 'light' || stored === 'dark' ? stored : 'system'
  })

  useEffect(() => {
    applyTheme(preference)
    if (preference !== 'system') return

    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => applyTheme('system')
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [preference])

  const setPreference = useCallback((next: ThemePreference) => {
    if (next === 'system') {
      localStorage.removeItem(STORAGE_KEY)
    } else {
      localStorage.setItem(STORAGE_KEY, next)
    }
    setPreferenceState(next)
  }, [])

  return { preference, setPreference }
}
