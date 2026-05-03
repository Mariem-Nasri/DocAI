/**
 * keycloak.js — Authorization Code Flow with PKCE
 *
 * Flow:
 *  1. redirectToKeycloak()  — generate PKCE pair, redirect to Keycloak
 *  2. KeycloakCallback      — exchange the ?code= for tokens via POST /token
 *  3. Store access_token in auth store, use as Bearer for API calls
 */

const KEYCLOAK_URL       = import.meta.env.VITE_KEYCLOAK_URL       || 'http://localhost:8080'
const KEYCLOAK_REALM     = import.meta.env.VITE_KEYCLOAK_REALM     || 'docai'
const KEYCLOAK_CLIENT_ID = import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'docai-client'
const REDIRECT_URI       = `${window.location.origin}/auth/callback`

const BASE = `${KEYCLOAK_URL}/realms/${KEYCLOAK_REALM}/protocol/openid-connect`

const ALLOWED_ROLES = ['banking', 'insurance', 'compliance', 'admin']

// ── PKCE helpers ──────────────────────────────────────────────────────────────

function randomString(length = 64) {
  const bytes = new Uint8Array(length)
  crypto.getRandomValues(bytes)
  return Array.from(bytes)
    .map(b => b.toString(36).padStart(2, '0'))
    .join('')
    .slice(0, length)
}

async function sha256(plain) {
  const encoder = new TextEncoder()
  const data    = encoder.encode(plain)
  return crypto.subtle.digest('SHA-256', data)
}

function base64urlEncode(buffer) {
  return btoa(String.fromCharCode(...new Uint8Array(buffer)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
}

async function generatePKCE() {
  const verifier  = randomString(64)
  const hash      = await sha256(verifier)
  const challenge = base64urlEncode(hash)
  return { verifier, challenge }
}

// ── Token helpers ─────────────────────────────────────────────────────────────

function decodeJwt(token) {
  if (!token) return null
  try {
    const payload = token.split('.')[1]
    const base64  = payload.replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(
      decodeURIComponent(
        atob(base64)
          .split('')
          .map(c => `%${c.charCodeAt(0).toString(16).padStart(2, '0')}`)
          .join('')
      )
    )
  } catch {
    return null
  }
}

function extractRole(claims) {
  const candidates = [
    ...(claims?.realm_access?.roles || []),
    ...(claims?.roles || []),
    ...Object.values(claims?.resource_access || {}).flatMap(r => r?.roles || []),
  ]
  return candidates.find(r => ALLOWED_ROLES.includes(r)) || candidates[0] || 'banking'
}

function userFromClaims(claims) {
  return {
    email: claims?.email || claims?.preferred_username || claims?.sub,
    name:  claims?.name  || claims?.preferred_username || claims?.email,
    role:  extractRole(claims),
  }
}

// ── Public API ────────────────────────────────────────────────────────────────

/**
 * Log in using Keycloak's Resource Owner Password Credentials grant.
 * Credentials never leave the browser — they go straight to Keycloak's token endpoint.
 * Falls back gracefully: throws so the caller can try the FastAPI backend.
 */
export async function loginWithPassword(email, password) {
  const body = new URLSearchParams({
    grant_type: 'password',
    client_id:  KEYCLOAK_CLIENT_ID,
    username:   email,
    password,
    scope:      'openid profile email',
  })

  const response = await fetch(`${BASE}/token`, {
    method:  'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body:    body.toString(),
  })

  if (!response.ok) {
    const err = await response.json().catch(() => ({}))
    throw new Error(err.error_description || `Keycloak auth failed (${response.status})`)
  }

  const tokens = await response.json()
  const claims = decodeJwt(tokens.id_token || tokens.access_token)
  if (!claims) throw new Error('Unable to parse token claims')

  if (tokens.id_token) {
    localStorage.setItem('docai_kc_id_token', tokens.id_token)
  }

  return {
    access_token: tokens.access_token,
    user: userFromClaims(claims),
  }
}

export async function redirectToKeycloak() {
  const { verifier, challenge } = await generatePKCE()
  const state = randomString(16)

  sessionStorage.setItem('docai_kc_verifier', verifier)
  sessionStorage.setItem('docai_kc_state',    state)

  const params = new URLSearchParams({
    client_id:             KEYCLOAK_CLIENT_ID,
    redirect_uri:          REDIRECT_URI,
    response_type:         'code',
    scope:                 'openid profile email',
    state,
    code_challenge:        challenge,
    code_challenge_method: 'S256',
    prompt:                'login',  // always show login form, never reuse SSO session silently
  })

  window.location.href = `${BASE}/auth?${params.toString()}`
}

export async function exchangeCodeForTokens(code, state) {
  const storedState    = sessionStorage.getItem('docai_kc_state')
  const codeVerifier   = sessionStorage.getItem('docai_kc_verifier')

  sessionStorage.removeItem('docai_kc_state')
  sessionStorage.removeItem('docai_kc_verifier')

  if (!storedState || state !== storedState) {
    throw new Error('State mismatch — possible CSRF attack')
  }
  if (!codeVerifier) {
    throw new Error('Missing PKCE verifier')
  }

  const body = new URLSearchParams({
    grant_type:    'authorization_code',
    client_id:     KEYCLOAK_CLIENT_ID,
    redirect_uri:  REDIRECT_URI,
    code,
    code_verifier: codeVerifier,
  })

  const response = await fetch(`${BASE}/token`, {
    method:  'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body:    body.toString(),
  })

  if (!response.ok) {
    const err = await response.json().catch(() => ({}))
    throw new Error(err.error_description || `Token exchange failed (${response.status})`)
  }

  const tokens = await response.json()
  const claims = decodeJwt(tokens.id_token || tokens.access_token)
  if (!claims) throw new Error('Unable to parse token claims')

  // Store id_token so we can end the Keycloak session on logout
  if (tokens.id_token) {
    localStorage.setItem('docai_kc_id_token', tokens.id_token)
  }

  return {
    accessToken: tokens.access_token,
    idToken:     tokens.id_token,
    user:        userFromClaims(claims),
  }
}

export function logoutKeycloak() {
  const idToken = localStorage.getItem('docai_kc_id_token')
  localStorage.removeItem('docai_kc_id_token')

  const postLogoutUri = `${window.location.origin}/login`
  const params = new URLSearchParams({ post_logout_redirect_uri: postLogoutUri })
  if (idToken) params.set('id_token_hint', idToken)

  window.location.href = `${BASE}/logout?${params.toString()}`
}
