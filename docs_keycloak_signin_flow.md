# Keycloak Sign-In Flow — Token Movement

```
 BROWSER (React)                 KEYCLOAK                    BACKEND (FastAPI)         POSTGRES
 ───────────────                 ────────                    ─────────────────         ────────

 1. User clicks "Sign In"
    │
    │  generatePKCE()
    │  → verifier (secret, kept in browser)
    │  → challenge = SHA256(verifier)
    │  store verifier+state in sessionStorage
    │
    ▼
     2. redirect browser to:
GET /realms/docai/protocol/
        openid-connect/auth
        ?client_id=docai-client
        &code_challenge=<challenge>
        &redirect_uri=/auth/callback
   ────────────────────────────────▶
                                3. Keycloak shows ITS OWN
                                   login page.
                                   User types email+password
                                   HERE (never touches your
                                   frontend or backend).
                                      │
                                      │ Keycloak verifies
                                      │ credentials itself
                                      ▼
   ◀────────────────────────────────
 4. Keycloak redirects browser to:
    /auth/callback?code=XYZ&state=...
    (code = short-lived, single-use,
     NOT a usable token yet)
    │
    ▼
 5. KeycloakCallback.jsx reads
    ?code=XYZ from URL
    │
    │  POST /realms/docai/protocol/
    │       openid-connect/token
    │  body: code=XYZ
    │        code_verifier=<verifier>   ← proves it's
    │        client_id=docai-client       the same browser
    ────────────────────────────────▶
                                6. Keycloak checks:
                                   - code valid & unused?
                                   - verifier hashes to the
                                     challenge sent in step 2?
                                   ✓ issues tokens, SIGNED
                                     with Keycloak's PRIVATE key
   ◀────────────────────────────────
 7. Response:
    {
      access_token: <JWT>,   ← contains email, name,
      id_token:     <JWT>,      realm_access.roles, exp, iss
      refresh_token: <JWT>
    }
    │
    │ decode access_token locally
    │ (just to read fields, NOT trust)
    │ store access_token in memory/
    │ auth store; id_token in
    │ localStorage (for logout)
    ▼
 8. navigate('/dashboard')

 ── Every API call after this point ──────────────────────────────────────

 9. fetch('/api/documents', {
      headers: {
        Authorization: `Bearer <access_token>`
      }
    })
   ─────────────────────────────────────────────────────▶
                                              10. get_current_user(token):
                                                  - fetch Keycloak's PUBLIC
                                                    keys (JWKS), cached 7d
                                                  - verify JWT signature
                                                    using kid from header
                                                  - check iss matches
                                                    /realms/docai
                                                  ✓ signature valid →
                                                    trust the payload
                                                       │
                                                       │ extract email,
                                                       │ role from claims
                                                       ▼
                                              11. SELECT * FROM users
                                                  WHERE email = ...
                                              ──────────────────────▶
                                                                  if no row:
                                                                  INSERT new
                                                                  user, status
                                                                  ="approved"
                                              ◀──────────────────────
                                              12. respond with data,
                                                  scoped to user's role
   ◀─────────────────────────────────────────────────────
```

## Key things to notice about the tokens

| Token | Created by | Signed by | Where it lives | Purpose |
|---|---|---|---|---|
| `code` (step 4) | Keycloak | n/a | URL, single-use | Proof "this browser just logged in" — exchanged once, then dead |
| `code_verifier` | Browser (PKCE) | n/a | sessionStorage | Proves the app exchanging the code is the same one that started the flow (blocks code-interception attacks) |
| `access_token` | Keycloak | Keycloak's **private key** | Browser memory/store, sent as `Authorization: Bearer` | What the backend checks on every request |
| `id_token` | Keycloak | Keycloak's private key | localStorage | Used only to tell Keycloak "log this session out" later |
| Keycloak **public key (JWKS)** | Keycloak | — | Fetched by backend, cached 7 days | Used to verify the access_token's signature without ever talking to Keycloak per-request |

The password itself only ever exists between the browser and Keycloak (step 3) — it never reaches your frontend code or your FastAPI backend. From step 7 onward, "being logged in" is entirely represented by possession of a valid signed token.
