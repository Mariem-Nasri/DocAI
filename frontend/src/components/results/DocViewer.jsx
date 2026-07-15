/**
 * DocViewer — renders a document (PDF or image) with an optional highlight overlay.
 *
 * For PDFs: uses PDF.js to render one page at a time on a <canvas>.
 *   - Supports page navigation (prev / next / jump).
 *   - When a highlight is active, searches the text layer for the value and
 *     draws a yellow rectangle over the matching span.
 *   - Falls back to bbox coordinates (0-1 normalised) if no text layer match.
 *   - When highlight.tableBbox is set, also draws a dashed outline framing the
 *     whole table the value came from (in addition to the exact cell highlight).
 *
 * For images: renders a plain <img> with an absolute <canvas> overlay.
 *   - Uses the normalised bbox from the highlight prop directly.
 */

import { useEffect, useRef, useState, useCallback } from 'react'
import * as pdfjsLib from 'pdfjs-dist'

// Point at the bundled worker so Vite can resolve it without a separate copy step.
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).href

// ── Colour constants ──────────────────────────────────────────────────────────
const EXACT_FILL        = 'rgba(255, 200, 0, 0.35)'
const EXACT_STROKE      = 'rgba(240, 140, 0, 0.85)'
const APPROX_FILL       = 'rgba(99, 179, 237, 0.40)'
const APPROX_STROKE     = 'rgba(66, 153, 225, 0.95)'
const TABLE_STROKE      = 'rgba(124, 58, 237, 0.85)'

// ── Helpers ───────────────────────────────────────────────────────────────────

function drawRect(ctx, x, y, w, h, approximate = false) {
  ctx.fillStyle   = approximate ? APPROX_FILL   : EXACT_FILL
  ctx.strokeStyle = approximate ? APPROX_STROKE : EXACT_STROKE
  ctx.lineWidth   = approximate ? 1.5 : 2
  ctx.setLineDash(approximate ? [6, 3] : [])
  ctx.fillRect(x, y, w, h)
  ctx.strokeRect(x, y, w, h)
  ctx.setLineDash([])
}

// Outline-only rectangle (no fill) used to frame the whole table a value came from.
function drawTableOutline(ctx, x, y, w, h) {
  ctx.fillStyle   = 'transparent'
  ctx.strokeStyle = TABLE_STROKE
  ctx.lineWidth   = 1.5
  ctx.setLineDash([8, 4])
  ctx.strokeRect(x, y, w, h)
  ctx.setLineDash([])
}

/**
 * Convert a PDF.js text item to a canvas-pixel bounding rect.
 */
function itemToRect(item, viewport) {
  const tx = pdfjsLib.Util.transform(viewport.transform, item.transform)
  const x = tx[4]
  const y = tx[5]
  // font scale = length of the x-basis vector after viewport transform
  const scaleX = Math.sqrt(tx[0] * tx[0] + tx[1] * tx[1])
  const scaleY = Math.sqrt(tx[2] * tx[2] + tx[3] * tx[3])
  const w = Math.abs(item.width  || 60) * scaleX / Math.abs(item.transform[0] || 1)
  const h = Math.abs(item.height || 14) * scaleY / Math.abs(item.transform[3] || 1)
  // tx[5] is the text baseline in canvas coords (y-axis already flipped by viewport).
  // Text ascends above the baseline, so top = baseline - height.
  return { x: x - 2, y: y - h - 2, w: w + 4, h: h + 4 }
}

/**
 * Merge an array of rects into a single bounding box.
 */
function mergeRects(rects) {
  const x1 = Math.min(...rects.map(r => r.x))
  const y1 = Math.min(...rects.map(r => r.y))
  const x2 = Math.max(...rects.map(r => r.x + r.w))
  const y2 = Math.max(...rects.map(r => r.y + r.h))
  return { x: x1, y: y1, w: x2 - x1, h: y2 - y1 }
}

/**
 * Search `textContent.items` for `needle` and return the bounding rect
 * in viewport-pixel space, or null if not found.
 *
 * Strategy (in order):
 *  1. Look for any item that contains a long prefix of the value.
 *  2. Look for the first significant word (>= 4 chars) of the value.
 *  3. Collect all items that contain ANY word from the value and merge them.
 */
function findTextRect(textContent, needle, viewport) {
  if (!needle || !textContent?.items?.length) return null
  const lc = needle.toLowerCase().trim()

  console.log(`[DocViewer] searching for: "${lc.slice(0, 50)}" in ${textContent.items.length} text items`)

  // Strategy 1: prefix snippets
  const prefixes = [lc, lc.slice(0, 40), lc.slice(0, 20), lc.slice(0, 10)].filter(s => s.length >= 4)
  for (const snippet of prefixes) {
    for (const item of textContent.items) {
      if (!item.str || !item.transform) continue
      if (item.str.toLowerCase().includes(snippet)) {
        const rect = itemToRect(item, viewport)
        console.log(`[DocViewer] ✓ prefix match "${snippet}" in "${item.str}" → rect`, rect)
        return rect
      }
    }
  }

  // Strategy 2: first significant word
  const words = lc.split(/\s+/).filter(w => w.length >= 4)
  for (const word of words) {
    for (const item of textContent.items) {
      if (!item.str || !item.transform) continue
      if (item.str.toLowerCase().includes(word)) {
        const rect = itemToRect(item, viewport)
        console.log(`[DocViewer] ✓ word match "${word}" in "${item.str}" → rect`, rect)
        return rect
      }
    }
  }

  // Strategy 3: merge all items containing any word (table-style multi-cell values)
  const shortWords = lc.split(/[\s,.$%]+/).filter(w => w.length >= 3)
  const matched = []
  for (const item of textContent.items) {
    if (!item.str || !item.transform) continue
    if (shortWords.some(w => item.str.toLowerCase().includes(w))) {
      matched.push(itemToRect(item, viewport))
    }
  }
  if (matched.length > 0) {
    const rect = mergeRects(matched)
    console.log(`[DocViewer] ✓ merged ${matched.length} items → rect`, rect)
    return rect
  }

  console.log('[DocViewer] ✗ no match — text layer items:', textContent.items.slice(0, 5).map(i => i.str))
  return null
}

// =============================================================================
// DocViewer
// =============================================================================

/**
 * Props:
 *   blobUrl   — object URL of the document (PDF or image)
 *   mimeType  — e.g. 'application/pdf' or 'image/jpeg'
 *   highlight — { page: number, bbox: [x1,y1,x2,y2] (0-1), value: string } | null
 *               page    : 1-based page number to jump to
 *               bbox    : normalised coordinates [0-1] (fallback if text search fails)
 *               value   : text string to search for in the text layer
 *   height    — CSS height string (default '100%')
 */
export default function DocViewer({ blobUrl, mimeType, highlight, height = '100%' }) {
  const isPdf = mimeType && mimeType.includes('pdf')

  return isPdf
    ? <PdfViewer   blobUrl={blobUrl} highlight={highlight} height={height} />
    : <ImageViewer blobUrl={blobUrl} highlight={highlight} height={height} mimeType={mimeType} />
}

// ── PDF Viewer ─────────────────────────────────────────────────────────────────

function PdfViewer({ blobUrl, highlight, height }) {
  const containerRef    = useRef(null)
  const canvasRef       = useRef(null)
  const overlayRef      = useRef(null)
  const renderTaskRef   = useRef(null)
  const containerWidthRef = useRef(0)
  const renderGenRef    = useRef(0)  // monotonic token — guards against overlapping renderPage calls

  const [pdfDoc,       setPdfDoc]       = useState(null)
  const [currentPage,  setCurrentPage]  = useState(1)
  const [totalPages,   setTotalPages]   = useState(1)
  const [pageInput,    setPageInput]    = useState('1')
  const [rendering,    setRendering]    = useState(false)
  const [loadError,    setLoadError]    = useState(null)

  // ── Load PDF ────────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!blobUrl) return
    let cancelled = false
    setLoadError(null)

    // Build the PDF.js load config.
    // When blobUrl is a direct API URL (starts with http), we pass the JWT
    // as an Authorization header so PDF.js can make authenticated byte-range
    // requests — enabling large PDFs to load page-by-page rather than waiting
    // for the full file to be downloaded first.
    const isDirectUrl = blobUrl.startsWith('http')
    const token = isDirectUrl ? localStorage.getItem('docai_token') : null
    const loadConfig = isDirectUrl
      ? {
          url: blobUrl,
          httpHeaders: token ? { Authorization: `Bearer ${token}` } : {},
          withCredentials: false,
          disableRange:    false,   // explicitly enable range requests
          rangeChunkSize:  65536,   // 64 KB chunks per range request
        }
      : { url: blobUrl }

    pdfjsLib.getDocument(loadConfig).promise.then(pdf => {
      if (cancelled) return
      setPdfDoc(pdf)
      setTotalPages(pdf.numPages)
      setCurrentPage(1)
      setPageInput('1')
    }).catch(err => {
      if (!cancelled) {
        console.error('[DocViewer] PDF load error:', err)
        setLoadError(err?.message || 'Failed to load PDF')
      }
    })
    return () => { cancelled = true }
  }, [blobUrl])

  // ── Track container width via ResizeObserver ─────────────────────────────────
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const observer = new ResizeObserver(entries => {
      const w = entries[0]?.contentRect?.width
      if (w && w > 0 && Math.abs(w - containerWidthRef.current) > 2) {
        containerWidthRef.current = w
        // Re-render when the container is first measured or resizes significantly
        if (pdfDoc) renderPage(pdfDoc, currentPage, highlight)
      }
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [pdfDoc, currentPage, highlight]) // eslint-disable-line react-hooks/exhaustive-deps

  // ── Jump to highlighted page ─────────────────────────────────────────────────
  useEffect(() => {
    if (highlight?.page && totalPages > 1) {
      const p = Math.max(1, Math.min(highlight.page, totalPages))
      if (p !== currentPage) {
        setCurrentPage(p)
        setPageInput(String(p))
      }
    }
  }, [highlight?.page, totalPages])  // eslint-disable-line react-hooks/exhaustive-deps

  // ── Render page + draw highlight ─────────────────────────────────────────────
  const renderPage = useCallback(async (pdf, pageNum, hl) => {
    if (!pdf || !canvasRef.current) return

    // Claim this render as the latest — any earlier in-flight call will see
    // its token go stale and bail out instead of racing on the shared canvas.
    const myGen = ++renderGenRef.current
    setRendering(true)

    // Cancel any in-flight render task
    if (renderTaskRef.current) {
      try { renderTaskRef.current.cancel() } catch (_) {}
      renderTaskRef.current = null
    }

    try {
      const page = await pdf.getPage(pageNum)
      if (myGen !== renderGenRef.current) return  // superseded while awaiting

      // Use tracked width (set by ResizeObserver) falling back to live clientWidth,
      // with a minimum of 300 so scale never becomes 0.
      const cw  = Math.max(containerWidthRef.current || containerRef.current?.clientWidth || 0, 300)
      const dpr = window.devicePixelRatio || 1
      const baseViewport = page.getViewport({ scale: 1 })
      const cssScale  = cw / baseViewport.width
      // Render at physical pixels so the image is sharp on high-DPI screens
      const viewport  = page.getViewport({ scale: cssScale * dpr })

      const canvas = canvasRef.current
      canvas.width  = viewport.width
      canvas.height = viewport.height
      // Keep the CSS display size at logical pixels so layout is unaffected
      canvas.style.width  = `${viewport.width  / dpr}px`
      canvas.style.height = `${viewport.height / dpr}px`
      const ctx = canvas.getContext('2d')
      ctx.clearRect(0, 0, canvas.width, canvas.height)

      const overlay = overlayRef.current
      if (overlay) {
        overlay.width  = viewport.width
        overlay.height = viewport.height
        overlay.style.width  = `${viewport.width  / dpr}px`
        overlay.style.height = `${viewport.height / dpr}px`
        overlay.getContext('2d').clearRect(0, 0, overlay.width, overlay.height)
      }

      const task = page.render({ canvasContext: ctx, viewport })
      renderTaskRef.current = task
      await task.promise
      if (myGen !== renderGenRef.current) return  // superseded while rendering
      renderTaskRef.current = null

      // Draw highlight
      if (hl && overlay) {
        const octx = overlay.getContext('2d')
        let drawn  = false
        let highlightY = null  // track y position for scroll-to

        // 0) Table outline — drawn underneath, frames the table the value came from
        if (hl.tableBbox?.length === 4) {
          const [tx1, ty1, tx2, ty2] = hl.tableBbox
          drawTableOutline(octx,
            tx1 * viewport.width, ty1 * viewport.height,
            (tx2 - tx1) * viewport.width, (ty2 - ty1) * viewport.height)
        }

        // 1) Per-word bboxes from backend (most accurate — prefer over text search)
        if (!drawn && hl.bboxes?.length) {
          hl.bboxes.forEach(([x1, y1, x2, y2]) => {
            drawRect(octx,
              x1 * viewport.width, y1 * viewport.height,
              (x2 - x1) * viewport.width, (y2 - y1) * viewport.height,
              false)
          })
          highlightY = hl.bboxes[0][1] * viewport.height / dpr
          drawn = true
        }

        // 2) Single bbox from backend (exact or approximate)
        if (!drawn && hl.bbox?.length === 4) {
          const [x1, y1, x2, y2] = hl.bbox
          drawRect(octx,
            x1 * viewport.width, y1 * viewport.height,
            (x2 - x1) * viewport.width, (y2 - y1) * viewport.height,
            !!hl.approximate)
          highlightY = y1 * viewport.height / dpr
          drawn = true
        }

        // 3) Text layer search — fallback when backend provided no bbox at all
        if (!drawn && hl.value) {
          try {
            const textContent = await page.getTextContent()
            const rect = findTextRect(textContent, String(hl.value), viewport)
            if (rect) {
              drawRect(octx, rect.x, rect.y, rect.w, rect.h, false)
              highlightY = rect.y / dpr
              drawn = true
            }
          } catch (e) {
            console.warn('[DocViewer] text layer error:', e)
          }
        }

        if (!drawn) {
          console.warn('[DocViewer] no bbox and no text layer match — nothing to draw')
        }

        // Scroll the container so the highlighted area is visible
        if (highlightY != null && containerRef.current) {
          const container = containerRef.current
          const margin = 60
          const targetScroll = Math.max(0, highlightY - margin)
          container.scrollTo({ top: targetScroll, behavior: 'smooth' })
        }
      }
    } catch (err) {
      if (err?.name !== 'RenderingCancelledException') {
        console.warn('[DocViewer] render error', err)
      }
    } finally {
      setRendering(false)
    }
  }, [])

  useEffect(() => {
    if (pdfDoc) renderPage(pdfDoc, currentPage, highlight)
  }, [pdfDoc, currentPage, highlight, renderPage])

  // ── Navigation helpers ───────────────────────────────────────────────────────
  function goTo(p) {
    const clamped = Math.max(1, Math.min(p, totalPages))
    setCurrentPage(clamped)
    setPageInput(String(clamped))
  }

  function handlePageInput(e) {
    setPageInput(e.target.value)
  }

  function commitPageInput() {
    const n = parseInt(pageInput, 10)
    if (!isNaN(n)) goTo(n)
    else setPageInput(String(currentPage))
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height }}>
      {/* Page navigation bar */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '4px 10px', borderBottom: '1px solid var(--border-color)',
        fontSize: 12, background: 'var(--card-bg)',
      }}>
        <button
          className="btn btn-sm btn-outline-secondary"
          style={{ padding: '1px 6px', fontSize: 11 }}
          onClick={() => goTo(currentPage - 1)}
          disabled={currentPage <= 1 || rendering}
        >
          <i className="ti ti-chevron-left" />
        </button>
        <input
          type="text"
          value={pageInput}
          onChange={handlePageInput}
          onBlur={commitPageInput}
          onKeyDown={e => e.key === 'Enter' && commitPageInput()}
          style={{ width: 36, textAlign: 'center', fontSize: 12, padding: '1px 4px',
                   border: '1px solid var(--border-color)', borderRadius: 4,
                   background: 'var(--input-bg)', color: 'var(--text-primary)' }}
        />
        <span style={{ color: 'var(--text-secondary)' }}>/ {totalPages}</span>
        <button
          className="btn btn-sm btn-outline-secondary"
          style={{ padding: '1px 6px', fontSize: 11 }}
          onClick={() => goTo(currentPage + 1)}
          disabled={currentPage >= totalPages || rendering}
        >
          <i className="ti ti-chevron-right" />
        </button>
        {rendering && <span className="spinner-border spinner-border-sm ms-2" style={{ width: 12, height: 12 }} />}
        {highlight?.page && (
          <span style={{
            marginLeft: 'auto', fontSize: 11, fontWeight: 600,
            color: highlight.approximate ? '#63b3ed' : 'var(--primary)',
          }}>
            <i className={`ti ${highlight.approximate ? 'ti-location-question' : 'ti-map-pin'} me-1`} />
            Page {highlight.page}
            {highlight.approximate && (
              <span style={{ fontWeight: 400, opacity: 0.8, marginLeft: 4 }}>
                (approx. location)
              </span>
            )}
          </span>
        )}
      </div>

      {/* Canvas area */}
      <div ref={containerRef} style={{ flex: 1, overflow: 'auto', position: 'relative', background: '#111' }}>
        {loadError ? (
          <div style={{ padding: 20, color: '#f87171', fontSize: 13 }}>
            <i className="ti ti-alert-triangle me-2" />
            {loadError}
          </div>
        ) : (
          <div style={{ position: 'relative', display: 'inline-block', minWidth: '100%' }}>
            <canvas ref={canvasRef} style={{ display: 'block' }} />
            <canvas
              ref={overlayRef}
              style={{
                position: 'absolute', top: 0, left: 0,
                pointerEvents: 'none',
                display: 'block',
                zIndex: 2,
              }}
            />
          </div>
        )}
      </div>
    </div>
  )
}

// ── Image Viewer ──────────────────────────────────────────────────────────────

function ImageViewer({ blobUrl, highlight, height, mimeType }) {
  const imgRef     = useRef(null)
  const overlayRef = useRef(null)
  const [imgLoaded, setImgLoaded] = useState(false)

  const drawOverlay = useCallback(() => {
    const img     = imgRef.current
    const overlay = overlayRef.current

    if (!img || !overlay) return
    const hasBboxes = highlight?.bboxes?.length
    const hasBbox   = highlight?.bbox?.length === 4

    if (!hasBboxes && !hasBbox) return

    overlay.width  = img.naturalWidth
    overlay.height = img.naturalHeight

    const ctx = overlay.getContext('2d')
    ctx.clearRect(0, 0, overlay.width, overlay.height)

    if (highlight?.tableBbox?.length === 4) {
      const [tx1, ty1, tx2, ty2] = highlight.tableBbox
      drawTableOutline(ctx,
        tx1 * overlay.width, ty1 * overlay.height,
        (tx2 - tx1) * overlay.width, (ty2 - ty1) * overlay.height)
    }

    if (hasBboxes) {
      highlight.bboxes.forEach(([x1, y1, x2, y2]) => {
        drawRect(ctx,
          x1 * overlay.width, y1 * overlay.height,
          (x2 - x1) * overlay.width, (y2 - y1) * overlay.height,
          false)
      })
    } else {
      const [x1, y1, x2, y2] = highlight.bbox
      drawRect(ctx,
        x1 * overlay.width, y1 * overlay.height,
        (x2 - x1) * overlay.width, (y2 - y1) * overlay.height,
        !!highlight.approximate)
    }
  }, [highlight])

  useEffect(() => {
    if (imgLoaded) drawOverlay()
  }, [imgLoaded, drawOverlay])

  useEffect(() => {
    setImgLoaded(false)
  }, [blobUrl])

  const showHighlight = highlight?.bboxes?.length || (highlight?.bbox?.length === 4)

  return (
    <div style={{ height, overflow: 'auto', background: '#111', display: 'flex', alignItems: 'flex-start', justifyContent: 'center' }}>
      <div style={{ position: 'relative', display: 'inline-block' }}>
        <img
          ref={imgRef}
          src={blobUrl}
          alt="document"
          style={{ display: 'block', maxWidth: '100%' }}
          onLoad={() => setImgLoaded(true)}
        />
        {showHighlight && (
          <canvas
            ref={overlayRef}
            style={{
              position: 'absolute', top: 0, left: 0,
              width: '100%', height: '100%',
              pointerEvents: 'none',
            }}
          />
        )}
      </div>
    </div>
  )
}
