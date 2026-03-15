import sys
import subprocess

# Ensure python-docx is installed
try:
    import docx
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "python-docx"])
    import docx

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT

def create_doc():
    doc = Document()
    
    # Title
    title = doc.add_heading('NSE Data Pipeline & Dashboard', 0)
    title.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    
    doc.add_paragraph('A comprehensive guide to your automated NSE data pipeline, database structure, and Google Sheets dashboard.', style='Subtitle')
    
    # 1. Daily Capture
    doc.add_heading('1. Automated Daily NSE Data Capture', level=1)
    p = doc.add_paragraph()
    p.add_run('How it works: ').bold = True
    p.add_run('A Python script (')
    p.add_run('nse_fetcher.py').italic = True
    p.add_run(') runs directly on the Hostinger server. It automatically finds the latest trading day, downloads the full NSE Equity Bhavcopy CSV, cleans the data, and securely loads it into your MySQL database.\n')
    
    p = doc.add_paragraph()
    p.add_run('Refresh Time: ').bold = True
    p.add_run('The automated Cron Job triggers every Monday to Friday at ')
    p.add_run('19:00 IST').bold = True
    p.add_run('. This ensures the NSE archive has successfully published the end-of-day file before the system attempts to fetch it.')

    # 2. Master Table
    doc.add_heading('2. Database & Free Float Master', level=1)
    p = doc.add_paragraph()
    p.add_run('The MySQL database contains two main tables:\n')
    
    doc.add_paragraph('nse_bhav_data: Stores the raw historical pricing and volume data downloaded daily.', style='List Bullet')
    
    p = doc.add_paragraph(style='List Bullet')
    p.add_run('stock_master: ').bold = True
    p.add_run('This is where your Free Float and Company details are kept. Unlike the old Excel method where free float lived in a spreadsheet tab, it is now safely centralized in the database. This allows the server API to perform all the heavy calculations (like rotation percentages) automatically before sending data to your dashboard.')
    
    # 3. Refreshing Data
    doc.add_heading('3. Refreshing Data in Google Sheets', level=1)
    p = doc.add_paragraph()
    p.add_run('Your Google Sheet acts as the frontend dashboard. The data is pulled dynamically from the server via the custom "NSE Data" menu.\n')
    
    p = doc.add_paragraph()
    p.add_run('To refresh the dashboard viewing tabs:\n').bold = True
    doc.add_paragraph('Click on the "📊 NSE Data" menu at the top of Google Sheets.', style='List Number')
    doc.add_paragraph('Select "🔄 Refresh All Sheets" to pull the latest data for RESULT, Analysis, and Delivery tabs.', style='List Number')
    
    p = doc.add_paragraph()
    p.add_run('Note:').italic = True
    p.add_run(' If you set up the Daily Auto-Refresh trigger, this process will happen automatically every evening without you needing to click anything.')

    # 4. Tabs & Columns
    doc.add_heading('4. Dashboard Tabs & KPIs', level=1)
    
    # RESULT Tab
    doc.add_heading('RESULT Tab', level=2)
    doc.add_paragraph('Shows the absolute latest day\'s performance for your master watchlist.')
    table = doc.add_table(rows=1, cols=2)
    table.style = 'Light Shading Accent 1'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = 'Metric / KPI'
    hdr_cells[1].text = 'Logic'
    
    row = table.add_row().cells
    row[0].text = 'free_float'
    row[1].text = 'Pulled directly from the stock_master table.'
    
    row = table.add_row().cells
    row[0].text = 'rotation_pct'
    row[1].text = '( Total Traded Quantity ÷ Free Float ) × 100'
    
    row = table.add_row().cells
    row[0].text = 'delivery_rotation_pct'
    row[1].text = '( Delivery Quantity ÷ Free Float ) × 100'
    
    # Analysis Tab
    doc.add_heading('Analysis Tab', level=2)
    doc.add_paragraph('Provides a 5-day rolling perspective of volume and rotation.')
    table2 = doc.add_table(rows=1, cols=2)
    table2.style = 'Light Shading Accent 1'
    hdr_cells = table2.rows[0].cells
    hdr_cells[0].text = 'Metric / KPI'
    hdr_cells[1].text = 'Logic'
    
    row = table2.add_row().cells
    row[0].text = 'total_5d_vol'
    row[1].text = 'Sum of Total Traded Quantity over the last 5 trading days.'
    
    row = table2.add_row().cells
    row[0].text = 'rotation_5d_pct'
    row[1].text = '( total_5d_vol ÷ Free Float ) × 100. Used to gauge high-interest stocks.'
    
    row = table2.add_row().cells
    row[0].text = 'd0_vol to d4_vol'
    row[1].text = 'Daily volume broken down dynamically. d0 is the most recent day, d1 is the day before, etc.'
    
    # Delivery Tab
    doc.add_heading('Delivery Tab', level=2)
    doc.add_paragraph('Ranks stocks based on delivery percentage.')
    doc.add_paragraph('Focuses on deliv_per (Delivery %) and delivery_rotation_pct to highlight strong holding accumulation versus intraday trading noise.', style='List Bullet')
    
    # 5. Syncing Master
    doc.add_heading('5. Updating and Syncing Free Float', level=1)
    p = doc.add_paragraph()
    p.add_run('Keeping your Free Float up-to-date is simple and done entirely within Google Sheets.')
    
    doc.add_paragraph('Click "📊 NSE Data" → "Load / Reload Master". This fetches the current database values into the Master tab.', style='List Number')
    p2 = doc.add_paragraph('Locate the yellow ', style='List Number')
    p2.add_run('free_float').bold = True
    p2.add_run(' column and type in your new values for any stock.')
    doc.add_paragraph('When finished, click "📊 NSE Data" → "💾 Sync Master → Database".', style='List Number')
    
    doc.add_paragraph('A confirmation will appear, and the server API will immediately update the stock_master table in MySQL. The next time you refresh your analysis tabs, the new free float numbers will be applied.')
    
    doc.save('NSE_Data_Pipeline_Documentation.docx')
    print("Document successfully created: NSE_Data_Pipeline_Documentation.docx")

if __name__ == "__main__":
    create_doc()
