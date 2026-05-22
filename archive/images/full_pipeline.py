import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(20, 26))
fig.patch.set_facecolor('#0D1B2A')
ax.set_facecolor('#0D1B2A')
ax.set_xlim(0, 20)
ax.set_ylim(0, 26)
ax.axis('off')

# ── helpers ───────────────────────────────────────────────────────────────────

def card(ax, x, y, w, h, color, step_num, name, role, inp, out, radius=0.3):
    # outer card bg
    bg = FancyBboxPatch((x, y), w, h,
                        boxstyle=f"round,pad=0.05,rounding_size={radius}",
                        linewidth=2, edgecolor=color, facecolor='#111E2E')
    ax.add_patch(bg)

    # left INPUT panel
    inp_w = 3.8
    inp_box = FancyBboxPatch((x + 0.12, y + 0.12), inp_w, h - 0.24,
                              boxstyle="round,pad=0.04,rounding_size=0.2",
                              linewidth=1, edgecolor='#334155', facecolor='#0D1B2A')
    ax.add_patch(inp_box)
    ax.text(x + 0.12 + inp_w / 2, y + h - 0.32, 'INPUT',
            fontsize=7.5, fontweight='bold', ha='center', va='center',
            color='#8892A4')
    ax.text(x + 0.12 + inp_w / 2, y + h / 2 - 0.1, inp,
            fontsize=8.5, ha='center', va='center', color='#CBD5E1',
            multialignment='center', wrap=True)

    # right OUTPUT panel
    out_x = x + w - inp_w - 0.12
    out_box = FancyBboxPatch((out_x, y + 0.12), inp_w, h - 0.24,
                              boxstyle="round,pad=0.04,rounding_size=0.2",
                              linewidth=1, edgecolor='#334155', facecolor='#0D1B2A')
    ax.add_patch(out_box)
    ax.text(out_x + inp_w / 2, y + h - 0.32, 'OUTPUT',
            fontsize=7.5, fontweight='bold', ha='center', va='center',
            color='#8892A4')
    ax.text(out_x + inp_w / 2, y + h / 2 - 0.1, out,
            fontsize=8.5, ha='center', va='center', color='#CBD5E1',
            multialignment='center', wrap=True)

    # center: colored strip (step name)
    center_x = x + inp_w + 0.24
    center_w = w - 2 * inp_w - 0.48
    strip = FancyBboxPatch((center_x, y + h * 0.48), center_w, h * 0.48,
                            boxstyle="round,pad=0.04,rounding_size=0.2",
                            linewidth=0, edgecolor=color, facecolor=color + '33')
    ax.add_patch(strip)

    # step number bubble
    circ = plt.Circle((center_x + 0.38, y + h * 0.72), 0.28, color=color, zorder=3)
    ax.add_patch(circ)
    ax.text(center_x + 0.38, y + h * 0.72, str(step_num),
            fontsize=9, fontweight='bold', ha='center', va='center',
            color='white', zorder=4)

    ax.text(center_x + center_w / 2 + 0.12, y + h * 0.72, name,
            fontsize=11, fontweight='bold', ha='center', va='center',
            color='white')

    # role description
    ax.text(center_x + center_w / 2, y + h * 0.22, role,
            fontsize=8.5, ha='center', va='center', color='#94A3B8',
            multialignment='center', style='italic')


def phase_label(ax, x, y, text, color):
    ax.text(x, y, text, fontsize=10, fontweight='bold',
            ha='left', va='center', color=color,
            bbox=dict(boxstyle='round,pad=0.3', facecolor=color + '22',
                      edgecolor=color, linewidth=1))


def arrow(ax, cx, y_top, y_bot):
    ax.annotate('', xy=(cx, y_bot), xytext=(cx, y_top),
                arrowprops=dict(arrowstyle='->', color='#475569', lw=1.8))


# ── title ─────────────────────────────────────────────────────────────────────
ax.text(10, 25.5, 'Full Document Processing Pipeline',
        fontsize=22, fontweight='bold', ha='center', va='center', color='white')
ax.text(10, 25.0, 'PDF Input  ·  OCR Extraction  ·  4-Agent Intelligence  ·  JSON Output',
        fontsize=11, ha='center', va='center', color='#64748B')

# divider
ax.plot([0.5, 19.5], [24.7, 24.7], color='#1E3A5F', lw=1.2)

# ── card definitions ──────────────────────────────────────────────────────────
# (step_num, name, role, input, output, color)
STEPS = [
    (1,  'PDF Input',
     'Entry point — convert PDF pages to images for vision models',
     'PDF file\n(loan agreement)',
     'PNG images\nper page',
     '#4FC3F7'),

    (2,  'YOLO Detection',
     'Layout model detects all table regions via bounding boxes',
     'Full page\nimage (PNG)',
     'Table bounding\nboxes [x1,y1,x2,y2]',
     '#81C784'),

    (3,  'Crop + Pad',
     'Isolate each table with 25px padding for context',
     'Page image +\nbounding boxes',
     'Cropped table\nimages',
     '#FFB74D'),

    (4,  'TATR Structure',
     'Table Transformer detects rows & columns inside each crop',
     'Cropped\ntable image',
     'Row & column\nboundary lists',
     '#CE93D8'),

    (5,  'DocTR OCR',
     'Optical character recognition — extract words with pixel coords',
     'Cropped\ntable image',
     'Words + (x,y)\ncoordinates',
     '#F06292'),

    (6,  'Cell Mapping',
     'Map each word center to the correct (row, col) grid cell',
     'Words + row/col\nboundaries',
     'Structured\nDataFrame',
     '#4FC3F7'),

    (7,  'Post-processing',
     'Merge split rows, drop footnotes, collapse empty columns',
     'Raw\nDataFrame',
     'Clean table\nas JSON records',
     '#81C784'),

    (8,  'Embedding Index',
     'Encode all table cells + definitions into semantic vectors',
     'Full OCR text\n+ table JSON',
     'Vector index\n(all-MiniLM-L6-v2)',
     '#FFB74D'),

    (9,  'Agent 1 — Router',
     'Cosine similarity search — no LLM if confidence ≥ 0.82',
     'Key query +\nvector index',
     'Top-k cells +\nconfidence score',
     '#CE93D8'),

    (10, 'Agent 4 — Definition',
     'Extract key definition & expected value format (always runs)',
     'Key name +\ntop definitions',
     'Definition text\n+ expected format',
     '#F06292'),

    (11, 'Agent 2 — Table LLM',
     'LLM reads table context when confidence < 0.82 (conditional)',
     'Top-k cells +\nkey description',
     'Extracted\nvalue',
     '#4FC3F7'),

    (12, 'Agent 3 — Validator',
     'Score, format-check and confirm the extracted value',
     'Value + format\n+ page context',
     'score · reason\nformat_valid',
     '#81C784'),

    (13, 'JSON Output',
     'Final structured result saved to results_latest.json',
     'All agent\nresults',
     '{ keyName, value,\nscore, page, reason }',
     '#FFB74D'),
]

CW   = 19.0   # card width
CH   = 1.55   # card height
GAP  = 0.32   # gap between cards
X0   = 0.5
Y0   = 23.9   # start just below title divider

# phase separators: after step 7 (OCR → Agent), after step 8 (Index → Agents)
PHASE_LABELS = {
    0:  ('OCR PHASE — Vision Models',       '#4FC3F7'),
    7:  ('INDEX PHASE — Embedding Build',   '#FFB74D'),
    8:  ('AGENT PHASE — LLM Extraction',    '#CE93D8'),
    12: ('OUTPUT',                          '#81C784'),
}

for i, (num, name, role, inp, out, color) in enumerate(STEPS):
    if i in PHASE_LABELS:
        lbl_y = Y0 - i * (CH + GAP) + 0.08
        phase_label(ax, X0, lbl_y, PHASE_LABELS[i][0], PHASE_LABELS[i][1])
        Y0 -= 0.52   # extra space for label

    y = Y0 - i * (CH + GAP)
    card(ax, X0, y - CH, CW, CH, color, num, name, role, inp, out)

    if i < len(STEPS) - 1:
        arrow(ax, X0 + CW / 2, y - CH, y - CH - GAP)

plt.tight_layout(pad=0.2)
plt.savefig('/home/mariem/deepdoctection_project/images/full_pipeline.png',
            dpi=160, bbox_inches='tight', facecolor='#0D1B2A')
plt.close()
print("Saved.")
