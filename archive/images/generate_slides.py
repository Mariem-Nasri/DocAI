"""
Generate 3 presentation slides with a circuit-board background style.
Slide A : OCR Pipeline
Slide B : Multi-Agent Pipeline
Slide C : Full Pipeline Overview
"""

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import random

# ── palette (light bg, dark text, blue accents) ───────────────────────────────
BG        = '#EEF2F7'
CHIP_BG   = '#DDE4EE'
CIRCUIT   = '#A8C4D8'
DARK      = '#1A2D42'
MID       = '#3D5A80'
ACCENT1   = '#0077B6'   # blue
ACCENT2   = '#00B4D8'   # cyan
ACCENT3   = '#FF6B35'   # orange
ACCENT4   = '#06D6A0'   # green
ACCENT5   = '#9B5DE5'   # purple
WHITE     = '#FFFFFF'
SUBTEXT   = '#5A7184'

random.seed(42)
np.random.seed(42)

# ─────────────────────────────────────────────────────────────────────────────
# BACKGROUND HELPER
# ─────────────────────────────────────────────────────────────────────────────

def draw_circuit_bg(ax, xlim, ylim, density=60):
    """Draw a subtle circuit-board background."""
    W, H = xlim, ylim
    ax.set_facecolor(BG)

    # horizontal & vertical trace lines
    for _ in range(density):
        x = random.uniform(0, W)
        y = random.uniform(0, H)
        length = random.uniform(0.5, 3.5)
        if random.random() > 0.5:
            ax.plot([x, x + length], [y, y], color=CIRCUIT,
                    lw=random.uniform(0.4, 1.0), alpha=0.5, solid_capstyle='round')
            # right-angle branch
            if random.random() > 0.5:
                bx = x + length
                ax.plot([bx, bx], [y, y + random.uniform(0.3, 1.2)],
                        color=CIRCUIT, lw=0.5, alpha=0.45)
        else:
            ax.plot([x, x], [y, y + length], color=CIRCUIT,
                    lw=random.uniform(0.4, 1.0), alpha=0.5, solid_capstyle='round')

    # solder dots
    for _ in range(density // 2):
        x = random.uniform(0, W)
        y = random.uniform(0, H)
        circ = plt.Circle((x, y), random.uniform(0.04, 0.12),
                           color=CIRCUIT, alpha=0.55)
        ax.add_patch(circ)


# ─────────────────────────────────────────────────────────────────────────────
# REUSABLE CARD
# ─────────────────────────────────────────────────────────────────────────────

def step_card(ax, x, y, w, h, color, num, title, subtitle,
              inp_label, out_label, radius=0.25):
    """Draw a step card with number badge, title, subtitle, input→output."""

    # card shadow
    shadow = FancyBboxPatch((x + 0.06, y - 0.06), w, h,
                             boxstyle=f"round,pad=0.04,rounding_size={radius}",
                             linewidth=0, facecolor='#00000018')
    ax.add_patch(shadow)

    # card body
    body = FancyBboxPatch((x, y), w, h,
                           boxstyle=f"round,pad=0.04,rounding_size={radius}",
                           linewidth=2.5, edgecolor=color, facecolor=WHITE)
    ax.add_patch(body)

    # top color stripe
    stripe = FancyBboxPatch((x, y + h - h * 0.38), w, h * 0.38,
                              boxstyle=f"round,pad=0.04,rounding_size={radius}",
                              linewidth=0, facecolor=color + 'DD')
    ax.add_patch(stripe)
    # clip overhang of stripe bottom
    rect_clip = FancyBboxPatch((x, y + h - h * 0.38 + 0.05), w, h * 0.38,
                                boxstyle="square,pad=0",
                                linewidth=0, facecolor=color + 'DD')
    ax.add_patch(rect_clip)

    # number bubble
    circ = plt.Circle((x + 0.38, y + h - h * 0.19), 0.22,
                       color=WHITE, zorder=5)
    ax.add_patch(circ)
    ax.text(x + 0.38, y + h - h * 0.19, str(num),
            fontsize=10, fontweight='bold', ha='center', va='center',
            color=color, zorder=6)

    # title
    ax.text(x + w / 2 + 0.1, y + h - h * 0.19, title,
            fontsize=12, fontweight='bold', ha='center', va='center',
            color=WHITE, zorder=5)

    # subtitle / role
    ax.text(x + w / 2, y + h * 0.52, subtitle,
            fontsize=8, ha='center', va='center', color=MID,
            multialignment='center', style='italic')

    # input / output chips
    chip_y = y + 0.13
    chip_h = 0.30
    for lbl, cx, align, col in [
        (f'IN: {inp_label}',  x + 0.15, 'left',  ACCENT1 + '22'),
        (f'OUT: {out_label}', x + w * 0.52, 'left', ACCENT4 + '22'),
    ]:
        chip_w = w * 0.44
        chip = FancyBboxPatch((cx, chip_y), chip_w, chip_h,
                               boxstyle="round,pad=0.03,rounding_size=0.1",
                               linewidth=1, edgecolor='#CBD5E1', facecolor=col)
        ax.add_patch(chip)
        ax.text(cx + chip_w / 2, chip_y + chip_h / 2, lbl,
                fontsize=7.5, ha='center', va='center', color=DARK,
                fontweight='bold')


def connector_arrow(ax, x1, y1, x2, y2, color=MID):
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle='->', color=color,
                                lw=2.0, mutation_scale=18))


def section_header(ax, x, y, text, color, width=18):
    bar = FancyBboxPatch((x, y - 0.22), width, 0.52,
                          boxstyle="round,pad=0.04,rounding_size=0.15",
                          linewidth=0, facecolor=color + '25')
    ax.add_patch(bar)
    ax.plot([x + 0.12, x + 0.12], [y - 0.20, y + 0.28],
            color=color, lw=4, solid_capstyle='round')
    ax.text(x + 0.42, y + 0.04, text, fontsize=11, fontweight='bold',
            va='center', color=color)


# ═════════════════════════════════════════════════════════════════════════════
# SLIDE A — OCR PIPELINE
# ═════════════════════════════════════════════════════════════════════════════

fig, ax = plt.subplots(figsize=(22, 13))
fig.patch.set_facecolor(BG)
ax.set_xlim(0, 22); ax.set_ylim(0, 13); ax.axis('off')
draw_circuit_bg(ax, 22, 13, density=80)

# title
ax.text(11, 12.4, 'OCR Extraction Pipeline',
        fontsize=26, fontweight='bold', ha='center', va='center', color=DARK)
ax.text(11, 11.9, 'From raw PDF to structured table data using three vision models',
        fontsize=12, ha='center', va='center', color=SUBTEXT)

# 5 cards horizontal
cards = [
    (ACCENT1, 1, 'PDF Input',        'Load document\nand convert pages',       'PDF file',      'Page images'),
    (ACCENT2, 2, 'YOLO Detection',   'Detect table\nbounding boxes',            'Page image',    'Box coords'),
    (ACCENT3, 3, 'Crop + Pad',       'Isolate each table\nwith 25px margin',    'Box + image',   'Table crop'),
    (ACCENT5, 4, 'TATR Structure',   'Find rows & columns\ninside the table',   'Table crop',    'Grid bounds'),
    (ACCENT4, 5, 'DocTR OCR',        'Read every word\nand its position',       'Table crop',    'Words + coords'),
]

CW, CH = 3.5, 4.8
GAP    = 0.5
Y_CARD = 5.8
X0     = 0.8

for i, (color, num, title, sub, inp, out) in enumerate(cards):
    cx = X0 + i * (CW + GAP)
    step_card(ax, cx, Y_CARD, CW, CH, color, num, title, sub, inp, out)
    if i < len(cards) - 1:
        ax.annotate('', xy=(cx + CW + GAP, Y_CARD + CH / 2),
                    xytext=(cx + CW, Y_CARD + CH / 2),
                    arrowprops=dict(arrowstyle='->', color=MID,
                                    lw=2.5, mutation_scale=20))

# bottom result box
res_x, res_y = 5.5, 3.6
res_w, res_h = 11, 1.7
res_box = FancyBboxPatch((res_x, res_y), res_w, res_h,
                          boxstyle="round,pad=0.06,rounding_size=0.3",
                          linewidth=2, edgecolor=ACCENT4, facecolor=ACCENT4 + '18')
ax.add_patch(res_box)
ax.text(res_x + res_w / 2, res_y + res_h / 2 + 0.28,
        'Cell Mapping + Post-processing',
        fontsize=14, fontweight='bold', ha='center', va='center', color=DARK)
ax.text(res_x + res_w / 2, res_y + res_h / 2 - 0.22,
        'Map each word center to (row, col) cell  ·  Merge split rows  ·  Drop footnotes  →  Clean DataFrame',
        fontsize=10, ha='center', va='center', color=SUBTEXT)

# arrow from DocTR card to result box
last_cx = X0 + 4 * (CW + GAP) + CW / 2
ax.annotate('', xy=(res_x + res_w, res_y + res_h / 2),
            xytext=(last_cx, Y_CARD),
            arrowprops=dict(arrowstyle='->', color=ACCENT4, lw=2.2,
                            connectionstyle='arc3,rad=0.25'))

# JSON output chip
json_x, json_y = 7.5, 1.5
json_box = FancyBboxPatch((json_x, json_y), 7, 1.6,
                           boxstyle="round,pad=0.06,rounding_size=0.25",
                           linewidth=2, edgecolor=ACCENT1, facecolor=DARK)
ax.add_patch(json_box)
ax.text(json_x + 3.5, json_y + 1.18,
        '{ "row": 0, "col_0": "Loan Amount", "col_1": "EUR 386,200,000" }',
        fontsize=10, ha='center', va='center', color='#A5D6A7',
        fontfamily='monospace')
ax.text(json_x + 3.5, json_y + 0.52,
        '{ "row": 1, "col_0": "Interest Rate", "col_1": "6M EURIBOR + 1.00%" }',
        fontsize=10, ha='center', va='center', color='#A5D6A7',
        fontfamily='monospace')
ax.annotate('', xy=(json_x + 3.5, json_y + 1.6),
            xytext=(res_x + res_w / 2, res_y),
            arrowprops=dict(arrowstyle='->', color=ACCENT1, lw=2.0))

plt.tight_layout(pad=0.3)
plt.savefig('/home/mariem/deepdoctection_project/images/slideA_ocr.png',
            dpi=160, bbox_inches='tight', facecolor=BG)
plt.close()
print("Slide A saved.")


# ═════════════════════════════════════════════════════════════════════════════
# SLIDE B — MULTI-AGENT PIPELINE
# ═════════════════════════════════════════════════════════════════════════════

fig, ax = plt.subplots(figsize=(22, 13))
fig.patch.set_facecolor(BG)
ax.set_xlim(0, 22); ax.set_ylim(0, 13); ax.axis('off')
draw_circuit_bg(ax, 22, 13, density=80)

ax.text(11, 12.4, 'Multi-Agent Extraction Pipeline',
        fontsize=26, fontweight='bold', ha='center', va='center', color=DARK)
ax.text(11, 11.9, 'Four specialized agents work together to find, extract and validate each key',
        fontsize=12, ha='center', va='center', color=SUBTEXT)

# ── Agent 1 (top-left) ────────────────────────────────────────────────────────
step_card(ax, 0.8, 6.5, 4.8, 4.8, ACCENT1, 1, 'Agent 1 — Router',
          'Semantic search with embeddings\nNo LLM if confidence ≥ 0.82',
          'Key query + index', 'Top-k cells + score')

# ── Agent 4 (top-right, parallel) ────────────────────────────────────────────
step_card(ax, 8.2, 6.5, 4.8, 4.8, ACCENT5, 4, 'Agent 4 — Definition',
          'Extract key definition and\nexpected value format — always runs',
          'Key name + docs', 'Definition + format')

# ── confidence decision diamond (center) ──────────────────────────────────────
dx, dy = 6.3, 5.5
diamond = plt.Polygon([(dx, dy + 0.7), (dx + 1.4, dy),
                        (dx, dy - 0.7), (dx - 1.4, dy)],
                      closed=True, facecolor=ACCENT3 + '22',
                      edgecolor=ACCENT3, linewidth=2)
ax.add_patch(diamond)
ax.text(dx, dy + 0.1, 'conf', fontsize=8.5, ha='center', va='center',
        color=ACCENT3, fontweight='bold')
ax.text(dx, dy - 0.3, '≥ 0.82?', fontsize=8.5, ha='center', va='center',
        color=ACCENT3, fontweight='bold')
ax.text(dx - 2.1, dy, 'YES\nskip', fontsize=8, ha='center', color=ACCENT4,
        fontweight='bold')
ax.text(dx + 2.0, dy, 'NO\nuse LLM', fontsize=8, ha='center', color=ACCENT3,
        fontweight='bold')

# arrows from Agent 1 to diamond
ax.annotate('', xy=(dx - 1.4, dy), xytext=(0.8 + 4.8, 6.5 + 2.4),
            arrowprops=dict(arrowstyle='->', color=ACCENT1, lw=2.0))

# ── Agent 2 (conditional, center-right) ───────────────────────────────────────
step_card(ax, 9.6, 3.0, 4.8, 4.0, ACCENT3, 2, 'Agent 2 — Table LLM',
          'LLM reads table context\nOnly when confidence is low',
          'Top-k cells + key desc', 'Extracted value')

ax.annotate('', xy=(9.6, 3.0 + 2.0), xytext=(dx + 1.4, dy),
            arrowprops=dict(arrowstyle='->', color=ACCENT3, lw=2.0))

# ── Agent 3 (bottom-center) ───────────────────────────────────────────────────
step_card(ax, 4.5, 1.0, 5.5, 3.8, ACCENT4, 3, 'Agent 3 — Validator',
          'Score, format-check and confirm\nevery extracted value',
          'Value + format + context', 'score · reason · format_valid')

# arrows into Agent 3
ax.annotate('', xy=(4.5 + 5.5 / 2, 1.0 + 3.8),
            xytext=(9.6 + 4.8 / 2, 3.0),
            arrowprops=dict(arrowstyle='->', color=ACCENT3, lw=2.0))
ax.annotate('', xy=(4.5 + 1.5, 1.0 + 3.8),
            xytext=(8.2 + 4.8 / 2, 6.5),
            arrowprops=dict(arrowstyle='->', color=ACCENT5, lw=2.0,
                            connectionstyle='arc3,rad=0.2'))
# high-confidence direct path
ax.annotate('', xy=(4.5 + 0.8, 1.0 + 3.8),
            xytext=(dx - 1.4, dy),
            arrowprops=dict(arrowstyle='->', color=ACCENT4, lw=2.0,
                            connectionstyle='arc3,rad=-0.3'))

# ── JSON output (right) ───────────────────────────────────────────────────────
out_x, out_y = 15.5, 2.5
out_box = FancyBboxPatch((out_x, out_y), 6.0, 6.5,
                          boxstyle="round,pad=0.06,rounding_size=0.3",
                          linewidth=2.5, edgecolor=ACCENT1, facecolor=DARK)
ax.add_patch(out_box)

# header
hdr = FancyBboxPatch((out_x, out_y + 5.9), 6.0, 0.6,
                      boxstyle="round,pad=0.04,rounding_size=0.2",
                      linewidth=0, facecolor='#1A3A5C')
ax.add_patch(hdr)
for di, dcol in enumerate(['#F06292', '#FFB74D', '#81C784']):
    circ = plt.Circle((out_x + 0.3 + di * 0.35, out_y + 6.2), 0.1, color=dcol)
    ax.add_patch(circ)
ax.text(out_x + 3.0, out_y + 6.2, 'results_latest.json',
        fontsize=10, fontweight='bold', ha='center', va='center',
        color='#81C784', fontfamily='monospace')

lines = [
    ('{', '#CBD5E1'),
    ('  "keyName": "Loan Amount",', '#9ECFFF'),
    ('  "value": "EUR 386,200,000",', '#A5D6A7'),
    ('  "score": 0.94,', '#FFD580'),
    ('  "page": 4,', '#FFD580'),
    ('  "reason": "Found in Schedule 1",', '#F0A0A0'),
    ('  "expected_format": "currency",', '#C9A0F0'),
    ('  "format_valid": true', '#A5D6A7'),
    ('}', '#CBD5E1'),
]
for li, (txt, col) in enumerate(lines):
    ax.text(out_x + 0.3, out_y + 5.5 - li * 0.56, txt,
            fontsize=9, ha='left', va='center', color=col,
            fontfamily='monospace')

ax.annotate('', xy=(out_x, out_y + 3.5),
            xytext=(4.5 + 5.5, 1.0 + 1.9),
            arrowprops=dict(arrowstyle='->', color=ACCENT4, lw=2.2,
                            connectionstyle='arc3,rad=-0.2'))

plt.tight_layout(pad=0.3)
plt.savefig('/home/mariem/deepdoctection_project/images/slideB_agents.png',
            dpi=160, bbox_inches='tight', facecolor=BG)
plt.close()
print("Slide B saved.")


# ═════════════════════════════════════════════════════════════════════════════
# SLIDE C — FULL PIPELINE OVERVIEW
# ═════════════════════════════════════════════════════════════════════════════

fig, ax = plt.subplots(figsize=(24, 12))
fig.patch.set_facecolor(BG)
ax.set_xlim(0, 24); ax.set_ylim(0, 12); ax.axis('off')
draw_circuit_bg(ax, 24, 12, density=90)

ax.text(12, 11.4, 'Full Document Processing Pipeline',
        fontsize=26, fontweight='bold', ha='center', va='center', color=DARK)
ax.text(12, 10.9, 'PDF input to validated JSON output — end to end',
        fontsize=12, ha='center', va='center', color=SUBTEXT)

# 6 main pillars
pillars = [
    (ACCENT1, 'PDF\nInput',         'Loan agreement\nPDF file'),
    (ACCENT2, 'OCR\nEngine',        'YOLO · TATR\nDocTR'),
    (ACCENT3, 'Table\nJSON',        'Structured rows\nper page'),
    (ACCENT5, 'Embedding\nIndex',   'Semantic vectors\nall-MiniLM-L6'),
    (ACCENT4, '4-Agent\nPipeline',  'Router · LLM\nValidator · Def'),
    ('#E63946','JSON\nOutput',      'keyName · value\nscore · reason'),
]

PW, PH = 3.1, 5.5
PY     = 3.8
PX0    = 0.7
PGAP   = 0.5

for i, (color, title, sub) in enumerate(pillars):
    px = PX0 + i * (PW + PGAP)

    # shadow
    shadow = FancyBboxPatch((px + 0.07, PY - 0.07), PW, PH,
                             boxstyle="round,pad=0.05,rounding_size=0.3",
                             linewidth=0, facecolor='#00000015')
    ax.add_patch(shadow)

    # body
    body = FancyBboxPatch((px, PY), PW, PH,
                           boxstyle="round,pad=0.05,rounding_size=0.3",
                           linewidth=3, edgecolor=color, facecolor=WHITE)
    ax.add_patch(body)

    # top band
    band = FancyBboxPatch((px, PY + PH * 0.55), PW, PH * 0.45,
                           boxstyle="round,pad=0.04,rounding_size=0.3",
                           linewidth=0, facecolor=color)
    ax.add_patch(band)
    fix  = FancyBboxPatch((px, PY + PH * 0.55), PW, PH * 0.2,
                           boxstyle="square,pad=0", linewidth=0, facecolor=color)
    ax.add_patch(fix)

    # step number
    circ = plt.Circle((px + PW / 2, PY + PH * 0.77), 0.32, color=WHITE, zorder=5)
    ax.add_patch(circ)
    ax.text(px + PW / 2, PY + PH * 0.77, str(i + 1),
            fontsize=13, fontweight='bold', ha='center', va='center',
            color=color, zorder=6)

    # title
    ax.text(px + PW / 2, PY + PH * 0.58, title,
            fontsize=13, fontweight='bold', ha='center', va='center',
            color=WHITE, multialignment='center')

    # subtitle
    ax.text(px + PW / 2, PY + PH * 0.28, sub,
            fontsize=10, ha='center', va='center', color=MID,
            multialignment='center', style='italic')

    # arrow to next
    if i < len(pillars) - 1:
        nx = px + PW + PGAP
        ax.annotate('', xy=(nx, PY + PH / 2),
                    xytext=(px + PW, PY + PH / 2),
                    arrowprops=dict(arrowstyle='->', color=color,
                                    lw=2.5, mutation_scale=22))

# bottom flow labels
flow_items = [
    (PX0 + PW / 2,           'pdf2image\n(poppler)'),
    (PX0 + 1*(PW+PGAP)+PW/2, 'YOLO → TATR\n→ DocTR'),
    (PX0 + 2*(PW+PGAP)+PW/2, 'DataFrame\n→ JSON records'),
    (PX0 + 3*(PW+PGAP)+PW/2, 'all-MiniLM-L6-v2\ncosine search'),
    (PX0 + 4*(PW+PGAP)+PW/2, 'Groq / Ollama\nLLM backend'),
    (PX0 + 5*(PW+PGAP)+PW/2, 'results_latest\n.json'),
]
for fx, ftxt in flow_items:
    chip = FancyBboxPatch((fx - 1.35, PY - 1.38), 2.7, 1.1,
                           boxstyle="round,pad=0.05,rounding_size=0.18",
                           linewidth=1.2, edgecolor='#CBD5E1', facecolor='#F8FAFC')
    ax.add_patch(chip)
    ax.text(fx, PY - 0.85, ftxt, fontsize=8.5, ha='center', va='center',
            color=SUBTEXT, multialignment='center')
    ax.plot([fx, fx], [PY, PY - 0.28], color='#CBD5E1', lw=1.2, ls='--')

# bottom bar
bar = FancyBboxPatch((0.4, 0.3), 23.2, 1.55,
                      boxstyle="round,pad=0.06,rounding_size=0.3",
                      linewidth=2, edgecolor=ACCENT1 + '88', facecolor=DARK)
ax.add_patch(bar)
stats = [
    ('3', 'Vision Models'),
    ('4', 'AI Agents'),
    ('0.82', 'Confidence Threshold'),
    ('~2ms', 'Embedding Search'),
    ('JSON', 'Output Format'),
]
for si, (val, lbl) in enumerate(stats):
    sx = 2.0 + si * 4.6
    ax.text(sx, 1.35, val, fontsize=18, fontweight='bold',
            ha='center', va='center', color=WHITE)
    ax.text(sx, 0.72, lbl, fontsize=9, ha='center', va='center',
            color='#94A3B8')
    if si < len(stats) - 1:
        ax.plot([sx + 2.1, sx + 2.1], [0.45, 1.65],
                color='#334155', lw=1, ls='--')

plt.tight_layout(pad=0.3)
plt.savefig('/home/mariem/deepdoctection_project/images/slideC_full.png',
            dpi=160, bbox_inches='tight', facecolor=BG)
plt.close()
print("Slide C saved.")
