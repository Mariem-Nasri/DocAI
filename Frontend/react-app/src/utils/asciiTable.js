/**
 * Converts HTML <table> strings found in OCR output into ASCII box-drawing tables.
 * Non-table text segments are preserved as-is.
 */

function htmlTableToAscii(tableHtml) {
  const parser = new DOMParser()
  const doc    = parser.parseFromString(tableHtml, 'text/html')
  const table  = doc.querySelector('table')
  if (!table) return tableHtml

  const rows = []

  // Header
  table.querySelectorAll('thead tr').forEach(tr => {
    rows.push({ cells: [...tr.querySelectorAll('th, td')].map(c => c.textContent.trim()), isHeader: true, colspan: null })
  })

  // Body
  table.querySelectorAll('tbody tr').forEach(tr => {
    const tds     = [...tr.querySelectorAll('td')]
    const colspan = tds.find(td => td.getAttribute('colspan'))
    if (colspan) {
      // Summary / merged row — flatten all text into one cell
      const text = tds.map(td => td.textContent.trim()).filter(Boolean).join('   ')
      rows.push({ cells: [text], isHeader: false, isMerged: true })
    } else {
      rows.push({ cells: tds.map(td => td.textContent.trim()), isHeader: false, isMerged: false })
    }
  })

  if (rows.length === 0) return tableHtml

  // Determine column count from non-merged rows
  const colCount = Math.max(...rows.filter(r => !r.isMerged).map(r => r.cells.length))

  // Pad all rows to colCount
  rows.forEach(r => {
    if (!r.isMerged) {
      while (r.cells.length < colCount) r.cells.push('')
    }
  })

  // Calculate column widths
  const colWidths = Array(colCount).fill(0)
  rows.forEach(r => {
    if (r.isMerged) return
    r.cells.forEach((cell, i) => {
      colWidths[i] = Math.max(colWidths[i], cell.length + 2) // +2 padding
    })
  })

  const totalWidth = colWidths.reduce((a, b) => a + b, 0) + colCount + 1

  // Box chars
  const top    = '┌' + colWidths.map(w => '─'.repeat(w)).join('┬') + '┐'
  const mid    = '├' + colWidths.map(w => '─'.repeat(w)).join('┼') + '┤'
  const bot    = '└' + colWidths.map(w => '─'.repeat(w)).join('┴') + '┘'
  const mergedDiv = '├' + '─'.repeat(totalWidth - 2) + '┤'

  function renderRow(cells) {
    return '│' + cells.map((cell, i) => {
      const pad = colWidths[i] - cell.length - 1
      return ' ' + cell + ' '.repeat(Math.max(pad, 1))
    }).join('│') + '│'
  }

  const lines = [top]
  rows.forEach((row, idx) => {
    if (row.isMerged) {
      lines.push(mergedDiv)
      const text = row.cells[0]
      const inner = totalWidth - 4
      lines.push('│  ' + text.padEnd(inner) + '│')
    } else {
      lines.push(renderRow(row.cells))
      if (row.isHeader) lines.push(mid)
      else if (idx < rows.length - 1 && !rows[idx + 1]?.isMerged) {
        // skip divider between data rows for compact look
      }
    }
  })
  lines.push(bot)

  return lines.join('\n')
}

/**
 * Takes raw OCR text (may contain <table>…</table> HTML) and returns
 * an array of segments: { type: 'text'|'table', content: string }
 */
export function parseOcrSegments(ocrText) {
  if (!ocrText) return []

  const segments = []
  const tableRe  = /<table[\s\S]*?<\/table>/gi
  let lastIndex  = 0
  let match

  while ((match = tableRe.exec(ocrText)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ type: 'text', content: ocrText.slice(lastIndex, match.index) })
    }
    segments.push({ type: 'table', content: htmlTableToAscii(match[0]), raw: match[0] })
    lastIndex = match.index + match[0].length
  }

  if (lastIndex < ocrText.length) {
    segments.push({ type: 'text', content: ocrText.slice(lastIndex) })
  }

  return segments
}
