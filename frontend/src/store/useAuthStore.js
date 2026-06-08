/**
 * useAuthStore.js
 * ──────────────────────────────────────────────────────────────────────────────
 * Zustand store for authentication state.
 */

import { create } from 'zustand'

const TOKEN_KEY = 'docai_token'
const USER_KEY  = 'docai_user'

const useAuthStore = create((set) => ({
  // Initial state — load from localStorage on startup
  token: localStorage.getItem(TOKEN_KEY),
  user:  JSON.parse(localStorage.getItem(USER_KEY) || 'null'),

  // Set auth after successful login
  setAuth: (token, user) => {
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(USER_KEY, JSON.stringify(user))
    set({ token, user })
  },

  // Patch user fields (name, notify prefs, etc.) without re-login
  updateUser: (patch) => set(state => {
    const updated = { ...state.user, ...patch }
    localStorage.setItem(USER_KEY, JSON.stringify(updated))
    return { user: updated }
  }),

  // Clear auth on logout
  logout: () => {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
    set({ token: null, user: null })
  },
}))

export default useAuthStore
