import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

fig, ax = plt.subplots(figsize=(16, 9))
fig.patch.set_facecolor('#0D1B2A')
ax.set_facecolor('#0D1B2A')
ax.set_xlim(0, 16)
ax.set_ylim(0, 9)
ax.axis('off')

# ── helpers ──────────────────────────────────────────────────────────────────

def box(ax, x, y, w, h, color, label, sublabel=None, icon=None, radius=0.35):
    rect = FancyBboxPatch((x, y), w, h,
                          boxstyle=f"round,pad=0.05,rounding_size={radius}",
                          linewidth=2, edgecolor=color,
                          facecolor=color + '22')
    ax.add_patch(rect)
    cy = y + h / 2
    if icon:
        ax.text(x + 0.45, cy + 0.15, icon, fontsize=20, ha='center', va='center')
        ax.text(x + w / 2 + 0.1, cy + 0.18, label,
                fontsize=13, fontweight='bold', ha='center', va='center',
                color='white')
    else:
        ax.text(x + w / 2, cy + (0.18 if sublabel else 0), label,
                fontsize=13, fontweight='bold', ha='center', va='center',
                color='white')
    if sublabel:
        ax.text(x + w / 2, cy - 0.28, sublabel,
                fontsize=9, ha='center', va='center',
                color=color, style='italic')

def arrow(ax, x1, y1, x2, y2, color='#8892A4'):
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle='->', color=color,
                                lw=2.0, connectionstyle='arc3,rad=0.0'))

def label_arrow(ax, x, y, text, color='#8892A4'):
    ax.text(x, y, text, fontsize=8, ha='center', va='center',
            color=color, style='italic')

# ── title ────────────────────────────────────────────────────────────────────
ax.text(8, 8.6, 'System Architecture Overview', fontsize=18,
        fontweight='bold', ha='center', va='center', color='white')
ax.text(8, 8.22, 'PDF Input  →  OCR  →  Agents  →  JSON  →  UI',
        fontsize=10, ha='center', va='center', color='#8892A4')

# ── column X positions ───────────────────────────────────────────────────────
# 5 main stages laid out horizontally
BW, BH = 2.4, 1.15   # box width / height
GAP    = 0.65          # gap between boxes
X_START = 0.55
xs = [X_START + i * (BW + GAP) for i in range(5)]
Y_MID  = 6.2           # vertical centre for main row

COLORS = ['#4FC3F7', '#81C784', '#FFB74D', '#CE93D8', '#F06292']

stages = [
    (None, 'PDF Input',       'Loan Agreement'),
    (None, 'OCR Engine',      'YOLO · TATR · DocTR'),
    (None, '4-Agent Pipeline','Embeddings + LLMs'),
    (None, 'Validated JSON',  'value · score · reason'),
    (None, 'React Frontend',  'FastAPI Backend'),
]

for i, (icon, label, sub) in enumerate(stages):
    box(ax, xs[i], Y_MID - BH/2, BW, BH,
        COLORS[i], label, sublabel=sub, icon=icon)

# main arrows between stages
for i in range(len(stages) - 1):
    ax.annotate('', xy=(xs[i+1], Y_MID),
                xytext=(xs[i] + BW, Y_MID),
                arrowprops=dict(arrowstyle='->', color='#8892A4',
                                lw=2.2))

# ── sub-boxes below OCR (stage 1) ────────────────────────────────────────────
sub_y    = Y_MID - 2.7
sub_bh   = 0.85
sub_bw   = 0.7
sub_gap  = 0.08
sub_xs   = [xs[1] + j * (sub_bw + sub_gap) for j in range(3)]
sub_labels = [('YOLO\nLayout', '#4FC3F7'),
              ('TATR\nStructure', '#81C784'),
              ('DocTR\nOCR', '#FFB74D')]

for j, (lbl, col) in enumerate(sub_labels):
    rect = FancyBboxPatch((sub_xs[j], sub_y), sub_bw, sub_bh,
                          boxstyle="round,pad=0.05,rounding_size=0.2",
                          linewidth=1.5, edgecolor=col, facecolor=col + '22')
    ax.add_patch(rect)
    ax.text(sub_xs[j] + sub_bw/2, sub_y + sub_bh/2, lbl,
            fontsize=8.5, fontweight='bold', ha='center', va='center',
            color='white', multialignment='center')

# dashed connector from OCR box to sub-boxes
cx = xs[1] + BW/2
ax.plot([cx, cx], [Y_MID - BH/2, sub_y + sub_bh + 0.05],
        color='#8892A4', lw=1.4, linestyle='--')

# ── sub-boxes below Agents (stage 2) ─────────────────────────────────────────
ag_bw  = 1.1
ag_bh  = 0.82
ag_gap = 0.05
ag_labels = [
    ('Agent 1\nRouter', '#4FC3F7'),
    ('Agent 2\nTable LLM', '#81C784'),
]
ag_xs = [xs[2] + j * (ag_bw + ag_gap) + 0.05 for j in range(2)]

for j, (lbl, col) in enumerate(ag_labels):
    rect = FancyBboxPatch((ag_xs[j], sub_y), ag_bw, ag_bh,
                          boxstyle="round,pad=0.05,rounding_size=0.2",
                          linewidth=1.5, edgecolor=col, facecolor=col + '22')
    ax.add_patch(rect)
    ax.text(ag_xs[j] + ag_bw/2, sub_y + ag_bh/2, lbl,
            fontsize=8.5, fontweight='bold', ha='center', va='center',
            color='white', multialignment='center')

ag2_labels = [
    ('Agent 3\nValidator', '#FFB74D'),
    ('Agent 4\nDefinition', '#CE93D8'),
]
ag2_xs = [xs[2] + j * (ag_bw + ag_gap) + 0.05 for j in range(2)]
ag2_y  = sub_y - ag_bh - 0.18

for j, (lbl, col) in enumerate(ag2_labels):
    rect = FancyBboxPatch((ag2_xs[j], ag2_y), ag_bw, ag_bh,
                          boxstyle="round,pad=0.05,rounding_size=0.2",
                          linewidth=1.5, edgecolor=col, facecolor=col + '22')
    ax.add_patch(rect)
    ax.text(ag2_xs[j] + ag_bw/2, ag2_y + ag_bh/2, lbl,
            fontsize=8.5, fontweight='bold', ha='center', va='center',
            color='white', multialignment='center')

cx2 = xs[2] + BW/2
ax.plot([cx2, cx2], [Y_MID - BH/2, sub_y + ag_bh + 0.05],
        color='#8892A4', lw=1.4, linestyle='--')

# ── JSON sample snippet (stage 3) ────────────────────────────────────────────
json_x = xs[3] + 0.12
json_y = sub_y - 0.05
json_snippet = (
    '{\n'
    '  "keyName": "Loan Amount",\n'
    '  "value": "EUR 386M",\n'
    '  "score": 0.94,\n'
    '  "page": 4\n'
    '}'
)
ax.text(json_x, json_y + 1.05, json_snippet,
        fontsize=7.5, ha='left', va='top', color='#A5D6A7',
        fontfamily='monospace',
        bbox=dict(boxstyle='round,pad=0.3', facecolor='#1A2A1A',
                  edgecolor='#81C784', linewidth=1))

# ── confidence legend ─────────────────────────────────────────────────────────
legend_y = 0.65
ax.text(8, legend_y + 0.15, 'Confidence Thresholds:', fontsize=9,
        ha='center', va='center', color='#8892A4')
items = [('High ≥ 0.80', '#81C784'), ('Medium 0.60–0.80', '#FFB74D'), ('Low < 0.60', '#F06292')]
for i, (txt, col) in enumerate(items):
    rx = 4.5 + i * 3.2
    circ = plt.Circle((rx, legend_y - 0.3), 0.12, color=col)
    ax.add_patch(circ)
    ax.text(rx + 0.22, legend_y - 0.3, txt, fontsize=8.5,
            va='center', color='white')

plt.tight_layout(pad=0.3)
plt.savefig('/home/mariem/deepdoctection_project/images/slide3_architecture.png',
            dpi=180, bbox_inches='tight', facecolor='#0D1B2A')
plt.close()
print("Saved.")
