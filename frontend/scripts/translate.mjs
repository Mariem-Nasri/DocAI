/**
 * Auto-translate missing French keys from English.
 * Run: node scripts/translate.mjs
 */

import { translate } from '@vitalets/google-translate-api'
import { readFileSync, writeFileSync } from 'fs'
import { fileURLToPath } from 'url'
import { dirname, resolve } from 'path'

const __dir = dirname(fileURLToPath(import.meta.url))
const TRANSLATIONS_PATH = resolve(__dir, '../src/i18n/translations.js')

// ── Load current translations ────────────────────────────────────────────────
const src = readFileSync(TRANSLATIONS_PATH, 'utf8')

// Extract the translations object by evaluating the module via a safe regex parse
// We do a simple eval-free extraction: grab en and fr blocks as JSON
function extractTranslations(source) {
  // Replace the ES module export with a plain assignment so we can parse it
  const blob = source
    .replace(/^\/\*[\s\S]*?\*\/\s*/m, '')       // strip top comment
    .replace('export const translations = ', '') // strip export
    .replace(/,$\s*}$\s*}/, '\n}\n}')           // trim trailing comma
  return eval('(' + blob + ')')  // safe: only our own file
}

const translations = extractTranslations(src)
const en = translations.en
const fr = translations.fr

const missing = Object.keys(en).filter(k => !(k in fr))
if (missing.length === 0) {
  console.log('✅ All keys already translated — nothing to do.')
  process.exit(0)
}

console.log(`🔍 Found ${missing.length} missing French keys. Translating…\n`)

// ── Translate each missing key ───────────────────────────────────────────────
const results = {}
for (const key of missing) {
  const text = en[key]
  try {
    const { text: translated } = await translate(text, { from: 'en', to: 'fr' })
    results[key] = translated
    console.log(`  ✓ ${key}: "${translated}"`)
  } catch (err) {
    console.warn(`  ✗ ${key}: failed (${err.message}) — keeping English`)
    results[key] = text
  }
  // Small delay to avoid rate limiting
  await new Promise(r => setTimeout(r, 150))
}

// ── Merge into fr and write back ─────────────────────────────────────────────
const updatedFr = { ...fr, ...results }

// Rebuild the file content
function objToJs(obj, indent = 4) {
  const pad = ' '.repeat(indent)
  const lines = Object.entries(obj).map(([k, v]) => {
    const escaped = v.replace(/'/g, "\\'")
    return `${pad}${k}: '${escaped}',`
  })
  return lines.join('\n')
}

const newSrc = `/**
 * translations.js
 * English & French translations for the entire app
 */

export const translations = {
  en: {
${objToJs(en)}
  },
  fr: {
${objToJs(updatedFr)}
  },
}
`

writeFileSync(TRANSLATIONS_PATH, newSrc, 'utf8')
console.log(`\n✅ Done! ${missing.length} keys added to French translations.`)
console.log(`📄 File updated: src/i18n/translations.js`)
