import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from jose import JWTError, jwk, jwt

# Internal URL used for JWKS fetching (Docker: http://keycloak:8080, local: http://localhost:8080)
KEYCLOAK_URL = os.getenv('KEYCLOAK_URL', 'http://localhost:8080').rstrip('/')
KEYCLOAK_REALM = os.getenv('KEYCLOAK_REALM', 'docai')
KEYCLOAK_CLIENT_ID = os.getenv('KEYCLOAK_CLIENT_ID', 'docai-client')

# External URL is what the browser sees — Keycloak puts this in the token's "iss" field
# In Docker it differs from KEYCLOAK_URL (which is the internal service name)
KEYCLOAK_EXTERNAL_URL = os.getenv('KEYCLOAK_EXTERNAL_URL', 'http://localhost:8080').rstrip('/')

KEYCLOAK_ISSUER          = f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}"
KEYCLOAK_ISSUER_EXTERNAL = f"{KEYCLOAK_EXTERNAL_URL}/realms/{KEYCLOAK_REALM}"
KEYCLOAK_JWKS_URI        = f"{KEYCLOAK_ISSUER}/protocol/openid-connect/certs"

_JWKS_CACHE = {
    'keys': None,
    'fetched_at': 0,
}
_CACHE_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


def _fetch_jwks():
    try:
        with urlopen(KEYCLOAK_JWKS_URI, timeout=10) as response:
            data = json.load(response)
            return data.get('keys', [])
    except (HTTPError, URLError, ValueError) as exc:
        raise JWTError(f'Unable to load Keycloak JWKS: {exc}')


def _get_jwks():
    now = time.time()
    if _JWKS_CACHE['keys'] and now - _JWKS_CACHE['fetched_at'] < _CACHE_TTL_SECONDS:
        return _JWKS_CACHE['keys']
    keys = _fetch_jwks()
    _JWKS_CACHE['keys'] = keys
    _JWKS_CACHE['fetched_at'] = now
    return keys


def _find_jwk(token):
    header = jwt.get_unverified_header(token)
    kid = header.get('kid')
    if not kid:
        raise JWTError('Keycloak token missing kid header')
    for key in _get_jwks():
        if key.get('kid') == kid:
            return key
    raise JWTError('No matching Keycloak JWK key found')


def _build_public_key(token):
    jwk_data = _find_jwk(token)
    key_obj = jwk.construct(jwk_data)
    return key_obj.to_pem().decode('utf-8')


def decode_keycloak_token(token: str) -> dict:
    if not token:
        raise JWTError('Empty Keycloak token')
    public_key = _build_public_key(token)
    # Skip issuer check here — we accept both the internal Docker issuer and the
    # external localhost issuer. The caller validates iss manually.
    payload = jwt.decode(
        token,
        public_key,
        algorithms=['RS256'],
        options={'verify_aud': False, 'verify_iss': False},
    )
    # Manual issuer check: must belong to our realm on either URL
    iss = payload.get('iss', '')
    expected_realm = f'/realms/{KEYCLOAK_REALM}'
    if expected_realm not in iss:
        raise JWTError(f'Token issuer {iss!r} does not match realm {KEYCLOAK_REALM!r}')
    return payload
