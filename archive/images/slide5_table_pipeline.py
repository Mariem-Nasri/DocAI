import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(16, 9))
fig.patch.set_facecolor('#0D1B2A')
ax.set_facecolor('#0D1B2A')
ax.set_xlim(0, 16)
ax.set_ylim(0, 9)
ax.axis('off')

# ── helpers ───────────────────────────────────────────────────────────────────

def rounded_box(ax, x, y, w, h, edge_color, label, sublabel=None, radius=0.3):
    rect = FancyBboxPatch((x, y), w, h,
                          boxstyle=f"round,pad=0.05,rounding_size={radius}",
                          linewidth=2, edgecolor=edge_color,
                          facecolor=edge_color + '22')
    ax.add_patch(rect)
    cy = y + h / 2
    offset = 0.18 if sublabel else 0
    ax.text(x + w / 2, cy + offset, label,
            fontsize=14, fontweight='bold', ha='center', va='center', color='white')
    if sublabel:
        ax.text(x + w / 2, cy - 0.25, sublabel,
                fontsize=10, ha='center', va='center',
                color=edge_color, style='italic')

def arrow_down(ax, x, y_top, y_bot, label='', color='#8892A4'):
    ax.annotate('', xy=(x, y_bot), xytext=(x, y_top),
                arrowprops=dict(arrowstyle='->', color=color, lw=2.0))
    if label:
        ax.text(x + 0.22, (y_top + y_bot) / 2, label,
                fontsize=8, color=color, va='center', style='italic')

def arrow_right(ax, x_left, x_right, y, color='#8892A4'):
    ax.annotate('', xy=(x_right, y), xytext=(x_left, y),
                arrowprops=dict(arrowstyle='->', color=color, lw=2.0))

# ── title ─────────────────────────────────────────────────────────────────────
ax.text(8, 8.6, 'Table Extraction Pipeline', fontsize=18,
        fontweight='bold', ha='center', va='center', color='white')
ax.text(8, 8.22, 'Image Input  →  Detect  →  Structure  →  OCR  →  JSON Output',
        fontsize=10, ha='center', va='center', color='#8892A4')

# ── pipeline steps (left column, vertical flow) ───────────────────────────────
STEPS = [
    ('Document Image',     'PNG / JPG page',            '#4FC3F7'),
    ('YOLO Detection',     'Bounding boxes per table',  '#81C784'),
    ('Crop + Pad 25px',    'Isolate each table region', '#FFB74D'),
    ('TATR Structure',     'Row & column boundaries',   '#CE93D8'),
    ('DocTR OCR',          'Word text + pixel coords',  '#F06292'),
    ('Cell Mapping',       'word center → (row, col)',  '#4FC3F7'),
    ('Post-processing',    'Merge rows · drop footnotes','#81C784'),
]

BW, BH = 4.6, 0.85
X_LEFT = 0.4
Y_TOP  = 7.7
GAP    = 0.22

for i, (label, sub, color) in enumerate(STEPS):
    y = Y_TOP - i * (BH + GAP)
    rounded_box(ax, X_LEFT, y, BW, BH, color, label, sublabel=sub)
    if i < len(STEPS) - 1:
        arrow_down(ax, X_LEFT + BW / 2, y, y - GAP, color='#8892A4')

# ── JSON output box (right side) ──────────────────────────────────────────────
json_text = (
    '[\n'
    '  {\n'
    '    "row": 0,\n'
    '    "col_0": "Loan Number",\n'
    '    "col_1": "8520-CM",\n'
    '    "col_2": ""\n'
    '  },\n'
    '  {\n'
    '    "row": 1,\n'
    '    "col_0": "Borrower",\n'
    '    "col_1": "Republic of",\n'
    '    "col_2": "Cameroon"\n'
    '  },\n'
    '  {\n'
    '    "row": 2,\n'
    '    "col_0": "Loan Amount",\n'
    '    "col_1": "EUR 386,200,000",\n'
    '    "col_2": ""\n'
    '  },\n'
    '  {\n'
    '    "row": 3,\n'
    '    "col_0": "Interest Rate",\n'
    '    "col_1": "6M EURIBOR",\n'
    '    "col_2": "+ 1.00%"\n'
    '  }\n'
    ']'
)

json_x = 6.2
json_y = 2.1

# dark code bg
code_box = FancyBboxPatch((json_x, json_y), 5.0, 5.2,
                           boxstyle="round,pad=0.1,rounding_size=0.3",
                           linewidth=2, edgecolor='#81C784',
                           facecolor='#0A1F0A')
ax.add_patch(code_box)

# header bar
header = FancyBboxPatch((json_x, json_y + 4.65), 5.0, 0.55,
                         boxstyle="round,pad=0.05,rounding_size=0.3",
                         linewidth=0, edgecolor='#81C784',
                         facecolor='#1A3A1A')
ax.add_patch(header)
ax.text(json_x + 2.5, json_y + 4.93, 'output.json',
        fontsize=10, fontweight='bold', ha='center', va='center',
        color='#81C784', fontfamily='monospace')

# traffic-light dots
for di, dcol in enumerate(['#F06292', '#FFB74D', '#81C784']):
    circ = plt.Circle((json_x + 0.25 + di * 0.28, json_y + 4.93), 0.09, color=dcol)
    ax.add_patch(circ)

ax.text(json_x + 0.22, json_y + 4.45, json_text,
        fontsize=8.5, ha='left', va='top', color='#A5D6A7',
        fontfamily='monospace',
        linespacing=1.5)

# ── arrow from pipeline to JSON ───────────────────────────────────────────────
last_y_center = Y_TOP - (len(STEPS) - 1) * (BH + GAP) + BH / 2
mid_x = X_LEFT + BW

ax.annotate('', xy=(json_x, json_y + 2.6),
            xytext=(mid_x + 0.1, last_y_center),
            arrowprops=dict(arrowstyle='->', color='#FFB74D',
                            lw=2.2,
                            connectionstyle='arc3,rad=-0.25'))
ax.text(mid_x + 0.6, last_y_center + 0.75, 'JSON\nOutput',
        fontsize=9, fontweight='bold', ha='center', va='center',
        color='#FFB74D')

# ── bottom confidence strip ───────────────────────────────────────────────────
ax.text(8, 0.55, 'Output format:  JSON  ·  one record per table row  ·  columns auto-detected',
        fontsize=9, ha='center', va='center', color='#8892A4', style='italic')

plt.tight_layout(pad=0.3)
plt.savefig('/home/mariem/deepdoctection_project/images/slide5_table_pipeline.png',
            dpi=180, bbox_inches='tight', facecolor='#0D1B2A')
plt.close()
print("Saved.")
