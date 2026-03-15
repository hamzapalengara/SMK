import subprocess, sys
try:
    from docx import Document
    from docx.shared import Pt, RGBColor, Inches
    from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "python-docx"])
    from docx import Document
    from docx.shared import Pt, RGBColor, Inches
    from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement


def set_cell_bg(cell, hex_color):
    tc   = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd  = OxmlElement('w:shd')
    shd.set(qn('w:val'),   'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'),  hex_color)
    tcPr.append(shd)

def heading(doc, text, level=1, color='1A1A2E'):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14 if level == 1 else 8)
    p.paragraph_format.space_after  = Pt(4)
    run = p.add_run(text)
    run.bold      = True
    run.font.size = Pt(14 if level == 1 else 11)
    run.font.color.rgb = RGBColor.from_string(color)
    return p

def formula_block(doc, text):
    p = doc.add_paragraph(style='Normal')
    p.paragraph_format.left_indent  = Inches(0.3)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after  = Pt(4)
    run = p.add_run(text)
    run.font.name  = 'Courier New'
    run.font.size  = Pt(9)
    run.font.color.rgb = RGBColor(0x10, 0x50, 0x90)
    p.paragraph_format.keep_together = True
    return p

def insight_box(doc, text):
    p = doc.add_paragraph(style='Normal')
    p.paragraph_format.left_indent  = Inches(0.3)
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after  = Pt(10)
    run = p.add_run(text)
    run.italic     = True
    run.font.size  = Pt(10)
    run.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
    return p


doc = Document()

# ── Page margins ─────────────────────────────────────────────────────────────
section = doc.sections[0]
section.left_margin   = Inches(1)
section.right_margin  = Inches(1)
section.top_margin    = Inches(0.9)
section.bottom_margin = Inches(0.9)

# ── Title ─────────────────────────────────────────────────────────────────────
t = doc.add_paragraph()
t.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
t.paragraph_format.space_before = Pt(0)
t.paragraph_format.space_after  = Pt(6)
r = t.add_run('NSE Trading Dashboard')
r.bold = True
r.font.size = Pt(20)
r.font.color.rgb = RGBColor(0x1A, 0x1A, 0x2E)

sub = doc.add_paragraph()
sub.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
sub.paragraph_format.space_after = Pt(16)
rs = sub.add_run('Formula Reference & Signal Guide')
rs.font.size = Pt(11)
rs.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
rs.italic = True

doc.add_paragraph('─' * 80).paragraph_format.space_after = Pt(8)


# ── SECTION 1 ─────────────────────────────────────────────────────────────────
heading(doc, '🔥  Chart 1 — Top 10 High-Rotation Stocks')

p = doc.add_paragraph()
p.add_run('"Where is the most money flowing?"').italic = True
p.paragraph_format.space_after = Pt(4)

doc.add_paragraph(
    'Ranks the top 10 stocks by how aggressively their tradeable supply (free float) '
    'was turned over in the last 5 trading days. A high rotation % means significant '
    'market participation relative to the actual number of shares available for trading.',
    style='Normal'
).paragraph_format.space_after = Pt(6)

formula_block(doc, '5-Day Rotation % = (Sum of Daily Traded Volume over 5 days  ÷  Free Float)  ×  100')
insight_box(doc, '💡  A rotation of 5%+ in 5 days is exceptional. Normal stocks rotate 1–3% per week. '
                 'High rotation signals attention — combine with Chart 2 to confirm conviction.')


# ── SECTION 2 ─────────────────────────────────────────────────────────────────
heading(doc, '💎  Chart 2 — Top 10 Accumulation Stocks (Delivery)')

p = doc.add_paragraph()
p.add_run('"Where is smart money quietly buying?"').italic = True
p.paragraph_format.space_after = Pt(4)

doc.add_paragraph(
    'Delivery quantity counts only shares that were retained overnight — not squared off '
    'intraday. A stock can have high total rotation driven purely by day-traders, without '
    'any real accumulation. High delivery rotation means investors are actually keeping the '
    'shares, indicating genuine conviction.',
    style='Normal'
).paragraph_format.space_after = Pt(6)

formula_block(doc, '5-Day Delivery Rotation % = (Sum of Daily Delivery Volume over 5 days  ÷  Free Float)  ×  100')
insight_box(doc, '💡  High delivery % = institutional or informed buyers taking positions. '
                 'The higher this is relative to total rotation, the more confident the signal.')


# ── SECTION 3 ─────────────────────────────────────────────────────────────────
heading(doc, '📊  Chart 3 — Volume Momentum %')

p = doc.add_paragraph()
p.add_run('"Is interest accelerating or fading?"').italic = True
p.paragraph_format.space_after = Pt(4)

doc.add_paragraph(
    'Instead of showing raw volume (which makes large-cap stocks always dominate the chart), '
    'this shows the percentage change from yesterday\'s volume to today\'s for the top '
    'rotating stocks. All stocks appear on the same normalised scale regardless of size.',
    style='Normal'
).paragraph_format.space_after = Pt(6)

formula_block(doc, 'Volume Momentum % = ((Today\'s Volume − Yesterday\'s Volume)  ÷  Yesterday\'s Volume)  ×  100')

# small table for reading the bars
tbl = doc.add_table(rows=6, cols=2)
tbl.style = 'Light Shading'
tbl.rows[0].cells[0].text = 'Bar Reading'
tbl.rows[0].cells[1].text = 'Meaning'
bar_data = [
    ('⬆⬆  > +20%',  'Volume surging — strong momentum building'),
    ('⬆    +5% to +20%', 'Volume rising — interest increasing'),
    ('➡   ±5%',     'Volume stable — no acceleration'),
    ('⬇   −5% to −20%', 'Volume falling — interest fading'),
    ('⬇⬇  < −20%',  'Volume collapsing — move likely over'),
]
for i, (bar, meaning) in enumerate(bar_data):
    tbl.rows[i+1].cells[0].text = bar
    tbl.rows[i+1].cells[1].text = meaning
    for cell in tbl.rows[i+1].cells:
        for run in cell.paragraphs[0].runs:
            run.font.size = Pt(9)

for cell in tbl.rows[0].cells:
    cell.paragraphs[0].runs[0].bold = True
    set_cell_bg(cell, '1A1A2E')
    cell.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

doc.add_paragraph().paragraph_format.space_after = Pt(4)
insight_box(doc, '💡  A stock with high rotation (Chart 1) AND a strongly positive bar here indicates '
                 'volume is accelerating into an already active name — a potential breakout setup.')


# ── SECTION 4 ─────────────────────────────────────────────────────────────────
heading(doc, '📋  Signal Table — Formulas & Decision Logic')

heading(doc, 'Del/Rot Ratio', level=2)
formula_block(doc, 'Del/Rot Ratio = (Delivery Rotation %  ÷  Rotation %)  ×  100')
doc.add_paragraph(
    'Answers: "Of all the money moving in this stock, what fraction is real buying (held overnight) '
    'vs intraday speculation?" A ratio above 50% means the majority of activity is delivery — '
    'a strong smart-money signal.',
    style='Normal'
).paragraph_format.space_after = Pt(8)

heading(doc, 'Median Rotation Benchmark', level=2)
formula_block(doc, 'High Rotation = stock\'s Rotation %  >  (Median of all watchlist stocks  ×  1.5)')
doc.add_paragraph(
    'The threshold is dynamic — calculated from the actual median of your 193 master stocks. '
    'This makes signals relative to your watchlist, not an arbitrary fixed number.',
    style='Normal'
).paragraph_format.space_after = Pt(8)

heading(doc, 'Signal Decision Rules (applied in order)', level=2)

rules_tbl = doc.add_table(rows=7, cols=3)
rules_tbl.style = 'Light Shading'
hdrs = ['Signal', 'Conditions', 'Interpretation']
for i, h in enumerate(hdrs):
    rules_tbl.rows[0].cells[i].text = h
    rules_tbl.rows[0].cells[i].paragraphs[0].runs[0].bold = True
    set_cell_bg(rules_tbl.rows[0].cells[i], '16213E')
    rules_tbl.rows[0].cells[i].paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF,0xFF,0xFF)

signals = [
    ('🟢 STRONG BUY', 'High Rotation  AND  Del/Rot ≥ 50%  AND  Volume Rising',
     'All signals aligned. Highest conviction setup.'),
    ('🟢 BUY',        'High Rotation  AND  Del/Rot ≥ 50%',
     'Strong accumulation. Volume not yet accelerating.'),
    ('🟡 WATCH',      'High Rotation  AND  Volume Rising  (Del/Rot < 50%)',
     'Active, but mostly speculative. Monitor closely.'),
    ('🟡 ACTIVE',     'High Rotation only',
     'Attention flag. Needs delivery confirmation.'),
    ('🔵 ACCUMULATE', 'Del/Rot ≥ 50%  but Rotation not yet high',
     'Quiet early-stage buying. Rotation may follow.'),
    ('⚪ NEUTRAL',    'None of the above conditions met',
     'No strong signal in either direction.'),
]
bg_colors = ['C8E6C9','DCEDC8','FFF9C4','FFF3CD','E3F2FD','F5F5F5']
for i, (sig, cond, interp) in enumerate(signals):
    row = rules_tbl.rows[i+1]
    row.cells[0].text = sig
    row.cells[1].text = cond
    row.cells[2].text = interp
    set_cell_bg(row.cells[0], bg_colors[i])
    for cell in row.cells:
        for run in cell.paragraphs[0].runs:
            run.font.size = Pt(9)

doc.add_paragraph().paragraph_format.space_after = Pt(6)


# ── SECTION 5 ─────────────────────────────────────────────────────────────────
heading(doc, '✅  Highest Confidence Trading Setup')

doc.add_paragraph(
    'A stock scoring 🟢 STRONG BUY satisfies all three conditions simultaneously. '
    'This is rare — and that rarity is what makes it valuable.',
    style='Normal'
)

checklist = [
    'Appears in Chart 1  →  Agressive money flow (high 5-day rotation %)',
    'Appears in Chart 2  →  Real buying, not speculation (high delivery rotation %)',
    'Positive bar in Chart 3  →  Volume accelerating into today vs yesterday',
    'Del/Rot Ratio ≥ 50%  →  Majority of activity is smart money',
]
for item in checklist:
    p = doc.add_paragraph(style='List Bullet')
    p.add_run(item).font.size = Pt(10)

doc.add_paragraph()
final = doc.add_paragraph()
final.paragraph_format.space_before = Pt(6)
r = final.add_run(
    'When all four criteria align, the market is telling you that informed, committed '
    'capital is moving into this stock with increasing urgency. That combination — '
    'rare to find across an entire watchlist — historically precedes the most '
    'significant price moves.'
)
r.italic    = True
r.font.size = Pt(10)
r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

doc.save('NSE_Dashboard_Signal_Guide.docx')
print("✅  Document saved: NSE_Dashboard_Signal_Guide.docx")
