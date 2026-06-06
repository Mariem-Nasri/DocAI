import { create } from 'zustand'

const STORAGE_KEY = 'docai-theme'

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme)
}

const saved = localStorage.getItem(STORAGE_KEY) || 'dark'
applyTheme(saved)

const useThemeStore = create((set, get) => ({
  theme: saved,

  toggleTheme: () => {
    const next = get().theme === 'dark' ? 'light' : 'dark'
    localStorage.setItem(STORAGE_KEY, next)
    applyTheme(next)
    set({ theme: next })
  },
}))

export default useThemeStore
