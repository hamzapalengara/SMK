/**
 * NSE Analysis — Google Apps Script
 * ═══════════════════════════════════════════════════════════════════════════
 *
 * SHEETS MANAGED:
 *   Dashboard     — KPI cards + charts + signal table (signal-active stocks)
 *   Signal Watch  — Full quality-filtered stock ranking, near-miss watchlist, ratio charts
 *   RESULT        — 30-day rolling bhavcopy + free float (signal-active)
 *   Analysis      — 30-day rolling rotation % (signal-active)
 *   Delivery      — 30-day delivery ranking (signal-active)
 *   Signals       — All quality-filtered stocks with del_ratio / vol_ratio (diagnostic)
 *   Master        — Edit free float values, click "Sync to DB" to save
 * ═══════════════════════════════════════════════════════════════════════════
 */

const CONFIG = {
  apiBase:     'https://lightcoral-horse-765668.hostingersite.com/api/nse.php',
  updateUrl:   'https://lightcoral-horse-765668.hostingersite.com/api/update_master.php',
  apiKey:      'smk_update_2026',
  sheets: {
    result:      'RESULT',
    analysis:    'Analysis',
    delivery:    'Delivery',
    master:      'Master',
    signals:     'Signals',
    signalwatch: 'Signal Watch',
  },
  triggerHour: 14,  // 14:00 UTC = 19:30 IST
};

// ══════════════════════════════════════════════════════════════════════════════
// MENU
// ══════════════════════════════════════════════════════════════════════════════

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('📊 NSE Data')
    .addItem('🔄 Refresh All Sheets',         'refreshAll')
    .addSeparator()
    .addItem('Refresh RESULT',                'refreshResult')
    .addItem('Refresh Analysis',              'refreshAnalysis')
    .addItem('Refresh Delivery',              'refreshDelivery')
    .addItem('🔍 Refresh Signals',            'refreshSignals')
    .addSeparator()
    .addItem('🖼 Rebuild Dashboard',          'buildDashboard')
    .addItem('🎯 Rebuild Signal Watch',       'buildSignalWatch')
    .addSeparator()
    .addItem('Load / Reload Master',          'loadMaster')
    .addItem('💾 Sync Master → Database',     'syncMasterToDB')
    .addSeparator()
    .addItem('⏰ Setup Daily Auto-Refresh',   'setupTrigger')
    .addToUi();
}

// ══════════════════════════════════════════════════════════════════════════════
// REFRESH FUNCTIONS
// ══════════════════════════════════════════════════════════════════════════════

function refreshAll() {
  refreshResult();
  refreshAnalysis();
  refreshDelivery();
  refreshSignals();
  buildDashboard();
  buildSignalWatch();
  SpreadsheetApp.getActiveSpreadsheet()
    .toast('All sheets refreshed from database ✅', 'NSE Data', 5);
}

function refreshResult()   { fetchAndPopulate('result',   CONFIG.sheets.result);   }
function refreshAnalysis() { fetchAndPopulate('analysis', CONFIG.sheets.analysis); }
function refreshDelivery() { fetchAndPopulate('delivery', CONFIG.sheets.delivery); }

function refreshSignals() {
  const url = CONFIG.apiBase + '?type=signals';
  let response;
  try {
    response = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
  } catch (e) {
    SpreadsheetApp.getUi().alert('Network error fetching signals:\n' + e.message);
    return;
  }
  if (response.getResponseCode() !== 200) {
    SpreadsheetApp.getUi().alert('API error for signals (HTTP ' + response.getResponseCode() + '):\n' + response.getContentText());
    return;
  }

  const csv   = Utilities.parseCsv(response.getContentText());
  const ss    = SpreadsheetApp.getActiveSpreadsheet();
  let   sheet = ss.getSheetByName(CONFIG.sheets.signals) || ss.insertSheet(CONFIG.sheets.signals);
  sheet.clearContents();
  sheet.getRange(1, 1, csv.length, csv[0].length).setValues(csv);

  // Header styling
  sheet.getRange(1, 1, 1, csv[0].length)
    .setFontWeight('bold').setBackground('#1a1a2e').setFontColor('#ffffff');
  sheet.setFrozenRows(1);
  sheet.autoResizeColumns(1, csv[0].length);

  if (csv.length > 1) {
    const headers = csv[0];
    headers.forEach((header, colIdx) => {
      const h = header.trim().toLowerCase();

      // Highlight signal_active column
      if (h === 'signal_active') {
        for (let row = 2; row <= csv.length; row++) {
          const val = csv[row - 1][colIdx];
          const bg  = val === '1' ? '#c8e6c9' : '#f5f5f5';
          sheet.getRange(row, colIdx + 1).setBackground(bg).setFontWeight(val === '1' ? 'bold' : 'normal');
        }
      }

      // Colour del_ratio and vol_ratio cells by threshold
      if (h === 'del_ratio') {
        for (let row = 2; row <= csv.length; row++) {
          const val = parseFloat(csv[row - 1][colIdx]);
          sheet.getRange(row, colIdx + 1)
            .setBackground(val >= 2.0 ? '#c8e6c9' : val >= 1.0 ? '#fff9c4' : '#ffcdd2');
        }
      }
      if (h === 'vol_ratio') {
        for (let row = 2; row <= csv.length; row++) {
          const val = parseFloat(csv[row - 1][colIdx]);
          sheet.getRange(row, colIdx + 1)
            .setBackground(val >= 1.5 ? '#c8e6c9' : val >= 1.0 ? '#fff9c4' : '#ffcdd2');
        }
      }

      // Colour index_label cells as subtle category chips
      if (h === 'index_label') {
        const INDEX_COLORS = {
          'N50':    ['#1a237e', '#ffffff'],
          'NXT50':  ['#1565c0', '#ffffff'],
          'MIDCAP': ['#00695c', '#ffffff'],
          'SMLCAP': ['#4e342e', '#ffffff'],
          'N500':   ['#546e7a', '#ffffff'],
        };
        for (let row = 2; row <= csv.length; row++) {
          const val = (csv[row - 1][colIdx] || '').trim();
          if (val && INDEX_COLORS[val]) {
            const [bg, fc] = INDEX_COLORS[val];
            sheet.getRange(row, colIdx + 1)
              .setBackground(bg).setFontColor(fc)
              .setFontSize(7.5).setFontWeight('bold')
              .setHorizontalAlignment('center');
          }
        }
      }
    });
  }

  Logger.log('Signals: wrote ' + csv.length + ' rows.');
}

function fetchAndPopulate(type, sheetName) {
  const url = CONFIG.apiBase + '?type=' + type + '&series=EQ';
  let response;
  try {
    response = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
  } catch (e) {
    SpreadsheetApp.getUi().alert('Network error fetching ' + type + ':\n' + e.message);
    return;
  }
  if (response.getResponseCode() !== 200) {
    SpreadsheetApp.getUi().alert(
      'API error for ' + type + ' (HTTP ' + response.getResponseCode() + '):\n' +
      response.getContentText()
    );
    return;
  }
  const csv   = Utilities.parseCsv(response.getContentText());
  const ss    = SpreadsheetApp.getActiveSpreadsheet();
  let   sheet = ss.getSheetByName(sheetName) || ss.insertSheet(sheetName);
  sheet.clearContents();
  sheet.getRange(1, 1, csv.length, csv[0].length).setValues(csv);
  sheet.getRange(1, 1, 1, csv[0].length)
    .setFontWeight('bold').setBackground('#1a1a2e').setFontColor('#ffffff');
  sheet.autoResizeColumns(1, csv[0].length);
  sheet.setFrozenRows(1);

  // ── Format percentage columns: headers ending in _pct or named deliv_per ──────
  // Values arrive as actual % numbers (e.g. 1.19 means 1.19%) so we append
  // a literal % sign via 0.00"%%" format WITHOUT the built-in *100 multiplication.
  if (csv.length > 1) {
    const headers = csv[0];
    headers.forEach((header, colIdx) => {
      const h = header.trim().toLowerCase();
      if (h.endsWith('_pct') || h === 'deliv_per') {
        // 0.0000"%%" — shows the number as-is with % appended (no *100)
        sheet.getRange(2, colIdx + 1, csv.length - 1, 1)
          .setNumberFormat('0.0000"%"');
      }
    });
  }

  Logger.log(type + ': wrote ' + csv.length + ' rows to sheet ' + sheetName);
}

// ══════════════════════════════════════════════════════════════════════════════
// MASTER SHEET
// ══════════════════════════════════════════════════════════════════════════════

function loadMaster() {
  const url = CONFIG.apiBase + '?type=master';
  let response;
  try {
    response = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
  } catch (e) {
    SpreadsheetApp.getUi().alert('Network error loading Master:\n' + e.message);
    return;
  }
  if (response.getResponseCode() !== 200) {
    SpreadsheetApp.getUi().alert('Error loading Master data:\n' + response.getContentText());
    return;
  }
  const csv   = Utilities.parseCsv(response.getContentText());
  const ss    = SpreadsheetApp.getActiveSpreadsheet();
  let   sheet = ss.getSheetByName(CONFIG.sheets.master) || ss.insertSheet(CONFIG.sheets.master);
  sheet.clearContents();
  sheet.getRange(1, 1, csv.length, csv[0].length).setValues(csv);
  sheet.getRange(1, 1, 1, csv[0].length)
    .setFontWeight('bold').setBackground('#16213e').setFontColor('#ffffff');
  if (csv.length > 1) {
    sheet.getRange(2, 3, csv.length - 1, 1)
      .setBackground('#fff9c4').setNumberFormat('#,##0.00');
  }
  sheet.autoResizeColumns(1, csv[0].length);
  sheet.setFrozenRows(1);
  SpreadsheetApp.getActiveSpreadsheet().toast(
    (csv.length - 1) + ' stocks loaded. Edit free_float (yellow column), then "Sync Master → Database".',
    'Master Loaded ✅', 7
  );
}

function syncMasterToDB() {
  const ss    = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.sheets.master);
  if (!sheet) {
    SpreadsheetApp.getUi().alert('Master sheet not found. Run "Load / Reload Master" first.');
    return;
  }
  const data    = sheet.getDataRange().getValues();
  const headers = data[0].map(h => String(h).toLowerCase().trim());
  const symIdx  = headers.indexOf('symbol');
  const ffIdx   = headers.indexOf('free_float');
  const coIdx   = headers.indexOf('company_name');
  if (symIdx === -1 || ffIdx === -1) {
    SpreadsheetApp.getUi().alert('Could not find "symbol" or "free_float" columns.');
    return;
  }
  const rows = [];
  for (let i = 1; i < data.length; i++) {
    const symbol    = String(data[i][symIdx]).trim();
    const freeFloat = parseFloat(data[i][ffIdx]);
    const company   = coIdx >= 0 ? String(data[i][coIdx]).trim() : symbol;
    if (!symbol || isNaN(freeFloat) || freeFloat <= 0) continue;
    rows.push({ symbol, company_name: company, free_float: freeFloat });
  }
  if (rows.length === 0) { SpreadsheetApp.getUi().alert('No valid rows found to sync.'); return; }

  const ui = SpreadsheetApp.getUi();
  if (ui.alert('Confirm Sync', 'Push ' + rows.length + ' stock(s) to the database?', ui.ButtonSet.YES_NO) !== ui.Button.YES) return;

  let response;
  try {
    response = UrlFetchApp.fetch(CONFIG.updateUrl, {
      method: 'post', contentType: 'application/json',
      payload: JSON.stringify({ key: CONFIG.apiKey, rows }),
      muteHttpExceptions: true,
    });
  } catch (e) {
    ui.alert('Network error during sync:\n' + e.message); return;
  }
  if (response.getResponseCode() === 200) {
    let updated = '?';
    try { updated = JSON.parse(response.getContentText()).updated; } catch (_) {}
    ss.toast('✅ ' + updated + ' stock(s) synced to database!', 'Sync Complete', 5);
  } else {
    ui.alert('Sync failed (HTTP ' + response.getResponseCode() + '):\n' + response.getContentText());
  }
}

// ══════════════════════════════════════════════════════════════════════════════
// DAILY TRIGGER
// ══════════════════════════════════════════════════════════════════════════════

function setupTrigger() {
  ScriptApp.getProjectTriggers().forEach(t => {
    if (t.getHandlerFunction() === 'refreshAll') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('refreshAll').timeBased().everyDays(1).atHour(CONFIG.triggerHour).create();
  SpreadsheetApp.getUi().alert(
    '✅ Daily trigger set!\n\nSheets will auto-refresh every day at ~19:30 IST.\nYou only need to run this once.'
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// VISUAL DASHBOARD
// ══════════════════════════════════════════════════════════════════════════════

function buildDashboard() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();

  let dbSheet = ss.getSheetByName('Dashboard');
  if (!dbSheet) {
    dbSheet = ss.insertSheet('Dashboard', 0);
  } else {
    dbSheet.getCharts().forEach(c => dbSheet.removeChart(c));
    dbSheet.clear();
  }

  [35, 95, 108, 108, 52, 100, 100, 98, 90, 120].forEach((w, i) => dbSheet.setColumnWidth(i + 1, w));

  // ── Row 1: Title ─────────────────────────────────────────────────────────
  dbSheet.setRowHeight(1, 50);
  dbSheet.getRange(1, 1, 1, 10).merge()
    .setValue('  NSE SMART MONEY TRACKER  ·  Institutional Accumulation Intelligence  ·  NSE Nifty 500')
    .setBackground('#0a1628').setFontColor('#e3f2fd')
    .setFontSize(14).setFontWeight('bold').setFontFamily('Arial')
    .setHorizontalAlignment('center').setVerticalAlignment('middle');

  // ── Row 2: Subtitle / timestamp ──────────────────────────────────────────
  dbSheet.setRowHeight(2, 22);
  dbSheet.getRange(2, 1, 1, 10).merge()
    .setValue('Signal: 5D Avg Delivery ÷ 30D Avg Delivery ≥ 2.0  AND  5D Avg Volume ÷ 30D Avg Volume ≥ 1.5   ·   Last Refreshed: ' + new Date().toLocaleString('en-IN'))
    .setFontStyle('italic').setFontColor('#78909c').setFontSize(8.5).setBackground('#f8fafc')
    .setHorizontalAlignment('center');

  // ── Load Analysis data ────────────────────────────────────────────────────
  const aSheet = ss.getSheetByName(CONFIG.sheets.analysis);
  if (!aSheet) { dbSheet.getRange(4, 1).setValue('⚠ Analysis sheet not found. Run Refresh Analysis first.'); return; }
  const data = aSheet.getDataRange().getValues();
  if (data.length <= 1) { dbSheet.getRange(4, 1).setValue('⚠ No data in Analysis sheet yet.'); return; }

  const h         = data[0];
  const symIdx    = h.indexOf('symbol');
  const rotIdx    = h.indexOf('total_30d_vol');
  const delRotIdx = h.indexOf('total_30d_deliv');
  const daysIdx   = h.indexOf('days_of_data');
  const d0Idx     = h.indexOf('d0_vol');
  const d1Idx     = h.indexOf('d1_vol');
  if (symIdx === -1 || rotIdx === -1 || delRotIdx === -1) {
    dbSheet.getRange(4, 1).setValue('⚠ Analysis columns not found. Check API / re-upload nse.php.');
    return;
  }

  // Helper: format large share counts as "X.XX Cr" or "X.XX L"
  function fmtVol(v) {
    if (!v || isNaN(v)) return '—';
    if (v >= 1e7) return (v / 1e7).toFixed(2) + ' Cr';
    if (v >= 1e5) return (v / 1e5).toFixed(2) + ' L';
    return Math.round(v).toLocaleString();
  }

  let rows = data.slice(1).filter(r => r[symIdx] && !isNaN(parseFloat(r[rotIdx])));

  // ── Rows 3-5: KPI Cards (split value / label across two rows) ────────────
  dbSheet.setRowHeight(3, 44); dbSheet.setRowHeight(4, 20); dbSheet.setRowHeight(5, 5);

  rows.sort((a, b) => parseFloat(b[rotIdx]) - parseFloat(a[rotIdx]));
  const topRotStock = rows[0];
  rows.sort((a, b) => parseFloat(b[delRotIdx]) - parseFloat(a[delRotIdx]));
  const topDelStock = rows[0];
  const rotVal = topRotStock ? fmtVol(parseFloat(topRotStock[rotIdx])) : '—';
  const delVal = topDelStock ? fmtVol(parseFloat(topDelStock[delRotIdx])) : '—';

  const kpis = [
    { c: 1, span: 2,  val: rows.length, label: 'ACTIVE SIGNALS',
      bg: '#1b5e20', accent: '#2e7d32', lt: '#c8e6c9' },
    { c: 3, span: 3,  val: rotVal, label: '🔥 TOP 30D VOLUME  ' + (topRotStock ? topRotStock[symIdx] : '—'),
      bg: '#b71c1c', accent: '#c62828', lt: '#ffcdd2' },
    { c: 6, span: 3,  val: delVal, label: '💎 TOP 30D DELIVERY  ' + (topDelStock ? topDelStock[symIdx] : '—'),
      bg: '#0d47a1', accent: '#1565c0', lt: '#bbdefb' },
    { c: 9, span: 2,  val: (function() { const s = ss.getSheetByName(CONFIG.sheets.signals); return s ? Math.max(s.getLastRow() - 1, 0) : '—'; })(), label: '📡 SIGNAL WATCH  →  ALL STOCKS',
      bg: '#4a148c', accent: '#6a1b9a', lt: '#e1bee7' },
  ];
  kpis.forEach(({ c, span, val, label, bg, accent, lt }) => {
    dbSheet.getRange(3, c, 1, span).merge()
      .setValue(val).setBackground(bg).setFontColor('#ffffff')
      .setFontSize(24).setFontWeight('bold').setFontFamily('Arial')
      .setHorizontalAlignment('center').setVerticalAlignment('bottom');
    dbSheet.getRange(4, c, 1, span).merge()
      .setValue(label).setBackground(accent).setFontColor(lt)
      .setFontSize(7.5).setFontWeight('bold').setFontFamily('Arial')
      .setHorizontalAlignment('center').setVerticalAlignment('top');
    dbSheet.getRange(5, c, 1, span).merge().setBackground(accent);
  });

  // ── Row 6: Section header ─────────────────────────────────────────────────
  dbSheet.setRowHeight(6, 28);
  dbSheet.getRange(6, 1, 1, 10).merge()
    .setValue('   📊  30-DAY ROLLING ANALYSIS — SIGNAL-ACTIVE STOCKS ONLY')
    .setBackground('#1a237e').setFontColor('#e8eaf6')
    .setFontWeight('bold').setFontSize(10).setFontFamily('Arial');

  // ── Hidden chart-data sheet ───────────────────────────────────────────────
  let hs = ss.getSheetByName('ChartData_Hidden');
  if (!hs) { hs = ss.insertSheet('ChartData_Hidden'); hs.hideSheet(); }
  else hs.clear();

  const chartN = Math.min(rows.length, 10);

  // ── Charts 1 & 2 anchored at row 7 (360 px ≈ ends row ~24) ───────────────
  rows.sort((a, b) => parseFloat(b[rotIdx]) - parseFloat(a[rotIdx]));
  hs.getRange(1, 1).setValue('Symbol'); hs.getRange(1, 2).setValue('30-Day Volume (shares)');
  rows.slice(0, chartN).forEach((r, i) => {
    hs.getRange(i + 2, 1).setValue(r[symIdx]);
    hs.getRange(i + 2, 2).setValue(parseFloat(r[rotIdx]));
  });
  dbSheet.insertChart(dbSheet.newChart().asBarChart()
    .addRange(hs.getRange(1, 1, chartN + 1, 2))
    .setPosition(7, 1, 0, 0)
    .setOption('title', 'Highest Volume Stocks — 30-Day Traded Volume')
    .setOption('hAxis.title', 'Total Volume Traded (30 days, shares)')
    .setOption('vAxis.title', '').setOption('legend', {position: 'none'})
    .setOption('colors', ['#e53935']).setOption('backgroundColor', '#fafafa')
    .setOption('chartArea', {width: '64%', height: '80%', left: '28%', top: '10%'})
    .setOption('width', 435).setOption('height', 360).build());

  rows.sort((a, b) => parseFloat(b[delRotIdx]) - parseFloat(a[delRotIdx]));
  hs.getRange(1, 4).setValue('Symbol'); hs.getRange(1, 5).setValue('30-Day Delivery (shares)');
  rows.slice(0, chartN).forEach((r, i) => {
    hs.getRange(i + 2, 4).setValue(r[symIdx]);
    hs.getRange(i + 2, 5).setValue(parseFloat(r[delRotIdx]));
  });
  dbSheet.insertChart(dbSheet.newChart().asBarChart()
    .addRange(hs.getRange(1, 4, chartN + 1, 2))
    .setPosition(7, 6, 0, 0)
    .setOption('title', 'Smart Money Accumulation — 30-Day Delivery Volume')
    .setOption('hAxis.title', 'Total Delivery Volume (30 days, shares)')
    .setOption('vAxis.title', '').setOption('legend', {position: 'none'})
    .setOption('colors', ['#1e88e5']).setOption('backgroundColor', '#fafafa')
    .setOption('chartArea', {width: '64%', height: '80%', left: '28%', top: '10%'})
    .setOption('width', 435).setOption('height', 360).build());

  // ── Buffer rows 25-27 (prevent chart-chrome overlap) ─────────────────────
  [25, 26, 27].forEach(r => dbSheet.setRowHeight(r, 12));

  // ── Row 28: Footnotes ─────────────────────────────────────────────────────
  dbSheet.setRowHeight(28, 32);
  dbSheet.getRange(28, 1, 1, 5).merge()
    .setValue('💡  30-Day Volume = total shares traded across last 30 trading days.  High absolute volume = sustained institutional interest, not a single-day spike.')
    .setFontStyle('italic').setFontColor('#5d4037').setFontSize(8.5)
    .setBackground('#fff8e1').setWrap(true);
  dbSheet.getRange(28, 6, 1, 5).merge()
    .setValue('💡  30-Day Delivery = shares held overnight (not squared off) across last 30 days.  High delivery = smart money absorbing supply, not day-trading.')
    .setFontStyle('italic').setFontColor('#1a237e').setFontSize(8.5)
    .setBackground('#e8eaf6').setWrap(true);

  // ── Row 29: Spacer ────────────────────────────────────────────────────────
  dbSheet.setRowHeight(29, 8);

  // ── Row 30: Momentum section header ──────────────────────────────────────
  dbSheet.setRowHeight(30, 28);
  dbSheet.getRange(30, 1, 1, 10).merge()
    .setValue('   📉  VOLUME MOMENTUM — TODAY vs PRIOR DAY (% CHANGE, SIZE-NORMALISED)')
    .setBackground('#1a237e').setFontColor('#e8eaf6')
    .setFontWeight('bold').setFontSize(10).setFontFamily('Arial');

  // ── Chart 3: Volume Momentum anchored at row 31 (300 px ≈ ends row ~45) ──
  rows.sort((a, b) => parseFloat(b[rotIdx]) - parseFloat(a[rotIdx]));
  hs.getRange(1, 7).setValue('Symbol'); hs.getRange(1, 8).setValue('Vol Change %');
  let momCount = 0;
  rows.slice(0, Math.min(rows.length, 20)).forEach(r => {
    const d1v = parseFloat(r[d1Idx]) || 0;
    const d0v = parseFloat(r[d0Idx]) || 0;
    if (d1v === 0) return;
    hs.getRange(momCount + 2, 7).setValue(r[symIdx]);
    hs.getRange(momCount + 2, 8).setValue(Math.round(((d0v - d1v) / d1v) * 1000) / 10);
    momCount++;
  });
  if (momCount > 0) {
    dbSheet.insertChart(dbSheet.newChart().asBarChart()
      .addRange(hs.getRange(1, 7, momCount + 1, 2))
      .setPosition(31, 1, 0, 0)
      .setOption('title', 'Volume Change % vs Prior Trading Day  |  Positive = Momentum Building')
      .setOption('hAxis.title', '% Change vs Prior Trading Day')
      .setOption('vAxis.title', '').setOption('legend', {position: 'none'})
      .setOption('colors', ['#1565c0']).setOption('backgroundColor', '#fafafa')
      .setOption('chartArea', {width: '76%', height: '78%', left: '16%', top: '10%'})
      .setOption('width', 870).setOption('height', 300).build());
    dbSheet.setRowHeight(47, 32);
    dbSheet.getRange(47, 1, 1, 10).merge()
      .setValue('💡  Size-normalised % scale — independent of stock size.  Positive = volume surging today (momentum building).  Negative = volume fading.  Use alongside Rotation chart to time entries.')
      .setFontStyle('italic').setFontColor('#1a237e').setFontSize(8.5)
      .setBackground('#e8eaf6').setWrap(true);
  } else {
    dbSheet.getRange(31, 1, 1, 10).merge()
      .setValue('Volume Momentum chart will appear once 2+ days of data are loaded.')
      .setFontStyle('italic').setFontColor('#888888');
  }

  // ── Row 48: Spacer  ·  Row 49: Table section header ─────────────────────
  dbSheet.setRowHeight(48, 8);
  dbSheet.setRowHeight(49, 28);
  dbSheet.getRange(49, 1, 1, 10).merge()
    .setValue('   📋  SIGNAL TABLE — ALL ACTIVE STOCKS RANKED BY 30-DAY VOLUME')
    .setBackground('#1a237e').setFontColor('#e8eaf6')
    .setFontWeight('bold').setFontSize(10).setFontFamily('Arial');

  // ── Build symbol → index_label map from Signals sheet ────────────────────
  const symbolToIndex = {};
  const sigSheetForDb = ss.getSheetByName(CONFIG.sheets.signals);
  if (sigSheetForDb && sigSheetForDb.getLastRow() > 1) {
    const sd = sigSheetForDb.getDataRange().getValues();
    const sdh = sd[0];
    const sdSym = sdh.indexOf('symbol');
    const sdIdx = sdh.indexOf('index_label');
    if (sdSym >= 0 && sdIdx >= 0) {
      sd.slice(1).forEach(r => { if (r[sdSym]) symbolToIndex[r[sdSym]] = String(r[sdIdx] || '').trim(); });
    }
  }

  // ── Signal Table (row 50 = header, rows 51+ = data) ──────────────────────
  rows.sort((a, b) => parseFloat(b[rotIdx]) - parseFloat(a[rotIdx]));
  const allRots = rows.map(r => parseFloat(r[rotIdx])).filter(v => !isNaN(v));
  const medRot  = allRots[Math.floor(allRots.length / 2)] || 1;

  const tRow = 50;
  dbSheet.getRange(tRow, 1, 1, 10)
    .setValues([['#', 'Symbol', '30D Volume', '30D Delivery Vol', 'Days',
                 'D0 Vol', 'D1 Vol', 'Vol Trend', 'Del/Vol Ratio', 'Signal']])
    .setBackground('#263238').setFontColor('#eceff1').setFontWeight('bold')
    .setFontSize(9.5).setFontFamily('Arial');

  const sigColors = {
    '🟢 STRONG BUY': ['#e8f5e9', '#2e7d32'],
    '🟢 BUY':        ['#f1f8e9', '#558b2f'],
    '🟡 WATCH':      ['#fffde7', '#f57f17'],
    '🟡 ACTIVE':     ['#fff8e1', '#ff8f00'],
    '🔵 ACCUMULATE': ['#e3f2fd', '#1565c0'],
    '⚪ NEUTRAL':    ['#fafafa', '#757575'],
  };

  rows.slice(0, 25).forEach((r, i) => {
    const rot    = parseFloat(r[rotIdx])    || 0;
    const delRot = parseFloat(r[delRotIdx]) || 0;
    const d0v    = parseFloat(r[d0Idx])     || 0;
    const d1v    = parseFloat(r[d1Idx])     || 0;
    const days   = parseInt(r[daysIdx])     || 1;

    let volTrend = '—';
    if (d1v > 0) {
      const chg = ((d0v - d1v) / d1v) * 100;
      if      (chg > 20)  volTrend = '▲▲ +' + Math.round(chg) + '%';
      else if (chg > 5)   volTrend = '▲ +'  + Math.round(chg) + '%';
      else if (chg < -20) volTrend = '▼▼ '  + Math.round(chg) + '%';
      else if (chg < -5)  volTrend = '▼ '   + Math.round(chg) + '%';
      else                volTrend = '→ '   + Math.round(chg) + '%';
    }

    const delRatioRaw = rot > 0 ? delRot / rot : 0;
    const highDel     = delRatioRaw >= 0.5;
    const highRot     = rot > medRot * 1.5;
    const risingVol   = d1v > 0 && d0v > d1v;

    let signal;
    if      (highRot && highDel && risingVol) signal = '🟢 STRONG BUY';
    else if (highRot && highDel)              signal = '🟢 BUY';
    else if (highRot && risingVol)            signal = '🟡 WATCH';
    else if (highRot)                         signal = '🟡 ACTIVE';
    else if (highDel)                         signal = '🔵 ACCUMULATE';
    else                                      signal = '⚪ NEUTRAL';

    const [rowBg, sigBg] = sigColors[signal];
    const rn = tRow + 1 + i;
    const idxLabel = symbolToIndex[r[symIdx]] || '';
    const symDisplay = idxLabel ? r[symIdx] + '  [' + idxLabel + ']' : r[symIdx];
    dbSheet.setRowHeight(rn, 21);
    dbSheet.getRange(rn, 1, 1, 9).setValues([[
      i + 1, symDisplay,
      fmtVol(rot), fmtVol(delRot), days,
      d0v.toLocaleString(), d1v.toLocaleString(),
      volTrend, Math.round(delRatioRaw * 100) + '%'
    ]]).setBackground(rowBg).setFontColor('#212121').setFontSize(9.5);
    dbSheet.getRange(rn, 2).setFontWeight('bold');
    dbSheet.getRange(rn, 10).setValue(signal)
      .setBackground(sigBg).setFontColor('#ffffff').setFontWeight('bold').setFontSize(9);
  });

  ss.toast('Dashboard rebuilt ✅', 'NSE Dashboard', 4);
}

// ══════════════════════════════════════════════════════════════════════════════
// SIGNAL WATCH TAB — Full quality-filtered stock intelligence view
// ══════════════════════════════════════════════════════════════════════════════

/**
 * Builds the "Signal Watch" tab using the Signals sheet (all quality-filtered stocks).
 *
 * Row layout (overlap-safe):
 *   1        — Title bar
 *   2        — Subtitle
 *   3-5      — KPI cards (value row / label row / accent strip)
 *   6        — Section header: Ratio Charts
 *   7        — Charts A & B anchored here (380 px ≈ ends row ~25)
 *   26-29    — Buffer rows 12 px each (prevent chart-chrome overlap)
 *   30       — Section header: Composite Score
 *   31       — Chart C anchored here (320 px ≈ ends row ~46)
 *   47-48    — Footnote + spacer
 *   49       — Spacer before tables
 *   50+      — Active / Near-Miss / Vol-Strong tables
 */
function buildSignalWatch() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();

  const sigSheet = ss.getSheetByName(CONFIG.sheets.signals);
  if (!sigSheet) {
    SpreadsheetApp.getUi().alert('⚠ Signals sheet not found. Run "Refresh Signals" first.');
    return;
  }
  const sigData = sigSheet.getDataRange().getValues();
  if (sigData.length <= 1) { SpreadsheetApp.getUi().alert('⚠ No data in Signals sheet.'); return; }

  const sh   = sigData[0];
  const iSym = sh.indexOf('symbol');
  const iDel = sh.indexOf('del_ratio');
  const iVol = sh.indexOf('vol_ratio');
  const iAct = sh.indexOf('signal_active');
  const iDay = sh.indexOf('days_available');
  const iIdx = sh.indexOf('index_label');

  const stocks = sigData.slice(1)
    .filter(r => r[iSym] && r[iDel] !== '' && r[iDel] !== null)
    .map(r => {
      const del = parseFloat(r[iDel]) || 0;
      const vol = parseFloat(r[iVol]) || 0;
      return {
        symbol: r[iSym], del, vol,
        active: String(r[iAct]) === '1',
        days:   parseInt(r[iDay]) || 0,
        index:  iIdx >= 0 ? (String(r[iIdx]).trim() || '') : '',
        score:  Math.round(del * vol * 1000) / 1000,
        delGap: Math.round((2.0 - del) * 100) / 100,
        volGap: Math.round((1.5 - vol) * 100) / 100,
      };
    });

  const activeList    = stocks.filter(s => s.active).sort((a, b) => b.score - a.score);
  const nearMissList  = stocks.filter(s => !s.active && s.del >= 1.5 && s.vol >= 1.3)
                              .sort((a, b) => b.score - a.score);
  const volStrongList = stocks.filter(s => !s.active && s.del < 1.5 && s.vol >= 1.5)
                              .sort((a, b) => b.vol - a.vol);
  const aboveBaseline = stocks.filter(s => s.del >= 1.0).length;

  let sw = ss.getSheetByName(CONFIG.sheets.signalwatch);
  if (!sw) { sw = ss.insertSheet(CONFIG.sheets.signalwatch); }
  else { sw.getCharts().forEach(c => sw.removeChart(c)); sw.clear(); }

  [35, 92, 55, 82, 82, 72, 60, 82, 82, 92].forEach((w, i) => sw.setColumnWidth(i + 1, w));

  // ── Row 1: Title ──────────────────────────────────────────────────────────
  sw.setRowHeight(1, 50);
  sw.getRange(1, 1, 1, 10).merge()
    .setValue('  SIGNAL INTELLIGENCE  ·  All ' + (sigData.length - 1) + ' Stocks Ranked by Accumulation Strength  ·  NSE Quality Filter ≥ ₹5 Cr/day')
    .setBackground('#0a1628').setFontColor('#e3f2fd')
    .setFontSize(14).setFontWeight('bold').setFontFamily('Arial')
    .setHorizontalAlignment('center').setVerticalAlignment('middle');

  // ── Row 2: Subtitle ───────────────────────────────────────────────────────
  sw.setRowHeight(2, 22);
  sw.getRange(2, 1, 1, 10).merge()
    .setValue('Signal fires when: 5D Avg Delivery ÷ 30D Avg ≥ 2.0  AND  5D Avg Volume ÷ 30D Avg ≥ 1.5   |   Composite Score = Del Ratio × Vol Ratio   |   Threshold ≥ 3.0')
    .setFontStyle('italic').setFontColor('#78909c').setFontSize(8.5).setBackground('#f8fafc')
    .setHorizontalAlignment('center');

  // ── Rows 3-5: KPI Cards (split value / label, 5 cards × 2 cols) ──────────
  sw.setRowHeight(3, 44); sw.setRowHeight(4, 20); sw.setRowHeight(5, 5);

  const kpiDefs = [
    { c: 1,  val: stocks.length,       label: 'STOCKS TRACKED',       bg: '#37474f', accent: '#546e7a', lt: '#cfd8dc' },
    { c: 3,  val: activeList.length,   label: 'ACTIVE SIGNALS',        bg: activeList.length > 0 ? '#1b5e20' : '#37474f', accent: activeList.length > 0 ? '#2e7d32' : '#546e7a', lt: '#c8e6c9' },
    { c: 5,  val: nearMissList.length, label: 'NEAR THRESHOLD',        bg: '#bf360c', accent: '#d84315', lt: '#ffccbc' },
    { c: 7,  val: volStrongList.length,label: 'VOL STRONG (DEL<1.5)', bg: '#0277bd', accent: '#0288d1', lt: '#b3e5fc' },
    { c: 9,  val: aboveBaseline,       label: 'DEL RATIO > 1.0×',     bg: '#4a148c', accent: '#6a1b9a', lt: '#e1bee7' },
  ];
  kpiDefs.forEach(({ c, val, label, bg, accent, lt }) => {
    sw.getRange(3, c, 1, 2).merge()
      .setValue(val).setBackground(bg).setFontColor('#ffffff')
      .setFontSize(24).setFontWeight('bold').setFontFamily('Arial')
      .setHorizontalAlignment('center').setVerticalAlignment('bottom');
    sw.getRange(4, c, 1, 2).merge()
      .setValue(label).setBackground(accent).setFontColor(lt)
      .setFontSize(7.5).setFontWeight('bold').setFontFamily('Arial')
      .setHorizontalAlignment('center').setVerticalAlignment('top');
    sw.getRange(5, c, 1, 2).merge().setBackground(accent);
  });

  // ── Row 6: Chart section header ───────────────────────────────────────────
  sw.setRowHeight(6, 28);
  sw.getRange(6, 1, 1, 10).merge()
    .setValue('   📊  RATIO CHARTS — TOP 15 BY DELIVERY RATIO (LEFT)  &  VOLUME RATIO (RIGHT)  |  Threshold: Del ≥ 2.0×  /  Vol ≥ 1.5×')
    .setBackground('#1a237e').setFontColor('#e8eaf6')
    .setFontWeight('bold').setFontSize(10).setFontFamily('Arial');

  // ── Hidden data sheet ─────────────────────────────────────────────────────
  let hd = ss.getSheetByName('SignalWatch_Data');
  if (!hd) { hd = ss.insertSheet('SignalWatch_Data'); hd.hideSheet(); }
  else hd.clear();

  const top15Del   = [...stocks].sort((a, b) => b.del - a.del).slice(0, 15);
  const top15Vol   = [...stocks].sort((a, b) => b.vol - a.vol).slice(0, 15);
  const top20Score = [...stocks].sort((a, b) => b.score - a.score).slice(0, 20);

  hd.getRange(1, 1).setValue('Symbol'); hd.getRange(1, 2).setValue('Del Ratio (≥2.0)');
  top15Del.forEach((s, i) => { hd.getRange(i+2,1).setValue(s.symbol); hd.getRange(i+2,2).setValue(s.del); });

  hd.getRange(1, 4).setValue('Symbol'); hd.getRange(1, 5).setValue('Vol Ratio (≥1.5)');
  top15Vol.forEach((s, i) => { hd.getRange(i+2,4).setValue(s.symbol); hd.getRange(i+2,5).setValue(s.vol); });

  hd.getRange(1, 7).setValue('Symbol'); hd.getRange(1, 8).setValue('Signal Score');
  top20Score.forEach((s, i) => { hd.getRange(i+2,7).setValue(s.symbol); hd.getRange(i+2,8).setValue(s.score); });

  // ── Charts A & B anchored at row 7 (380 px ≈ ends row ~25) ───────────────
  sw.insertChart(sw.newChart().asBarChart()
    .addRange(hd.getRange(1, 1, 16, 2))
    .setPosition(7, 1, 0, 0)
    .setOption('title', 'Delivery Ratio: 5D ÷ 30D Average  (≥ 2.0 = Signal Active)')
    .setOption('hAxis.title', 'Del Ratio  |  Threshold = 2.0×')
    .setOption('vAxis.title', '').setOption('legend', {position: 'none'})
    .setOption('colors', ['#c62828']).setOption('backgroundColor', '#fafafa')
    .setOption('chartArea', {width: '60%', height: '82%', left: '30%', top: '10%'})
    .setOption('width', 435).setOption('height', 380).build());

  sw.insertChart(sw.newChart().asBarChart()
    .addRange(hd.getRange(1, 4, 16, 2))
    .setPosition(7, 6, 0, 0)
    .setOption('title', 'Volume Ratio: 5D ÷ 30D Average  (≥ 1.5 = Signal Active)')
    .setOption('hAxis.title', 'Vol Ratio  |  Threshold = 1.5×')
    .setOption('vAxis.title', '').setOption('legend', {position: 'none'})
    .setOption('colors', ['#1565c0']).setOption('backgroundColor', '#fafafa')
    .setOption('chartArea', {width: '60%', height: '82%', left: '30%', top: '10%'})
    .setOption('width', 435).setOption('height', 380).build());

  // ── Buffer rows 26-29 (prevent chart-chrome overlap) ─────────────────────
  [26, 27, 28, 29].forEach(r => sw.setRowHeight(r, 12));

  // ── Row 30: Composite section header ─────────────────────────────────────
  sw.setRowHeight(30, 28);
  sw.getRange(30, 1, 1, 10).merge()
    .setValue('   🏆  COMPOSITE SIGNAL SCORE (Del × Vol Ratio) — TOP 20  |  Score ≥ 3.0 means BOTH thresholds met simultaneously')
    .setBackground('#1a237e').setFontColor('#e8eaf6')
    .setFontWeight('bold').setFontSize(10).setFontFamily('Arial');

  // ── Chart C anchored at row 31 (320 px ≈ ends row ~46) ───────────────────
  sw.insertChart(sw.newChart().asBarChart()
    .addRange(hd.getRange(1, 7, 21, 2))
    .setPosition(31, 1, 0, 0)
    .setOption('title', 'Signal Composite Score  |  Higher = Stronger Institutional Accumulation Pattern')
    .setOption('hAxis.title', 'Score = Del Ratio × Vol Ratio  |  ≥ 3.0 = both thresholds met')
    .setOption('vAxis.title', '').setOption('legend', {position: 'none'})
    .setOption('colors', ['#6a1b9a']).setOption('backgroundColor', '#fafafa')
    .setOption('chartArea', {width: '74%', height: '80%', left: '18%', top: '10%'})
    .setOption('width', 870).setOption('height', 320).build());

  // ── Row 47: Footnote  ·  Row 48: Spacer ──────────────────────────────────
  sw.setRowHeight(47, 32);
  sw.getRange(47, 1, 1, 10).merge()
    .setValue('💡  Score = Del Ratio × Vol Ratio.  Minimum to trigger: 2.0 × 1.5 = 3.0.  Stocks just below 3.0 are most likely to trigger on the next trading day with continued accumulation.')
    .setFontStyle('italic').setFontColor('#4a148c').setFontSize(8.5)
    .setBackground('#f3e5f5').setWrap(true);
  sw.setRowHeight(48, 8);

  // ── Index label colour map ────────────────────────────────────────────────
  const IDX_BG = { N50: '#1a237e', NXT50: '#1565c0', MIDCAP: '#00695c', SMLCAP: '#4e342e', N500: '#546e7a' };

  // Helper: apply index chip styling to col 3 of a given row
  function applyIndexChip(row, indexVal) {
    if (indexVal && IDX_BG[indexVal]) {
      sw.getRange(row, 3)
        .setBackground(IDX_BG[indexVal]).setFontColor('#ffffff')
        .setFontSize(7.5).setFontWeight('bold').setHorizontalAlignment('center');
    } else {
      sw.getRange(row, 3).setBackground('#f5f5f5').setFontColor('#9e9e9e')
        .setFontSize(7.5).setHorizontalAlignment('center');
    }
  }

  // ── Helpers ───────────────────────────────────────────────────────────────
  function sectionHeader(row, text, bg) {
    sw.setRowHeight(row, 28);
    sw.getRange(row, 1, 1, 10).merge()
      .setValue('   ' + text)
      .setBackground(bg).setFontColor('#ffffff')
      .setFontWeight('bold').setFontSize(10).setFontFamily('Arial');
  }
  function tableHeader(row, headers, bg) {
    sw.getRange(row, 1, 1, headers.length)
      .setValues([headers])
      .setBackground(bg).setFontColor('#ffffff').setFontWeight('bold')
      .setFontSize(9.5).setFontFamily('Arial');
  }

  // ── Active Signals Table (cursor starts at 50) ────────────────────────────
  let cursor = 50;
  sw.setRowHeight(49, 8);  // spacer above first table
  sectionHeader(cursor++, '🟢  ACTIVE SIGNALS — Currently Firing (' + activeList.length + ' stocks)', '#1b5e20');
  if (activeList.length > 0) {
    tableHeader(cursor++, ['#', 'Symbol', 'Index', 'Del Ratio', 'Vol Ratio', 'Score', 'Days', 'Del Gap', 'Vol Gap'], '#2e7d32');
    activeList.forEach((s, i) => {
      sw.setRowHeight(cursor, 21);
      sw.getRange(cursor, 1, 1, 9).setValues([[
        i + 1, s.symbol, s.index || '',
        s.del.toFixed(4), s.vol.toFixed(4), s.score.toFixed(3), s.days,
        '✔ Active', '✔ Active'
      ]]).setBackground(i % 2 === 0 ? '#c8e6c9' : '#dcedc8').setFontColor('#1b5e20').setFontWeight('bold');
      sw.getRange(cursor, 2).setFontSize(10);
      applyIndexChip(cursor, s.index);
      cursor++;
    });
  } else {
    sw.getRange(cursor++, 1, 1, 10).merge()
      .setValue('No stocks currently meet both signal thresholds. See Near-Miss table below for stocks approaching the trigger.')
      .setFontStyle('italic').setFontColor('#666666').setBackground('#f9fbe7');
  }

  // ── Near-Miss Watchlist ───────────────────────────────────────────────────
  cursor++;
  sectionHeader(cursor++,
    '🟡  NEAR-MISS WATCHLIST — Del ≥ 1.5 AND Vol ≥ 1.3 (' + nearMissList.length + ' stocks — closest to triggering)',
    '#e65100');
  if (nearMissList.length > 0) {
    tableHeader(cursor++, ['#', 'Symbol', 'Index', 'Del Ratio', 'Vol Ratio', 'Score', 'Days', '← Del Gap to 2.0', '← Vol Gap to 1.5'], '#bf360c');
    nearMissList.slice(0, 25).forEach((s, i) => {
      const delGapStr = s.delGap > 0 ? '−' + s.delGap.toFixed(2) : '✔';
      const volGapStr = s.volGap > 0 ? '−' + s.volGap.toFixed(2) : '✔';
      sw.setRowHeight(cursor, 21);
      sw.getRange(cursor, 1, 1, 9).setValues([[
        i + 1, s.symbol, s.index || '',
        s.del.toFixed(4), s.vol.toFixed(4), s.score.toFixed(3), s.days,
        delGapStr, volGapStr
      ]]).setBackground(i % 2 === 0 ? '#fff3e0' : '#fbe9e7').setFontColor('#212121');
      sw.getRange(cursor, 2).setFontWeight('bold').setFontSize(10);
      applyIndexChip(cursor, s.index);
      cursor++;
    });
  } else {
    sw.getRange(cursor++, 1, 1, 10).merge()
      .setValue('No stocks currently approaching both thresholds.')
      .setFontStyle('italic').setFontColor('#666666').setBackground('#fff8f0');
  }

  // ── Vol Strong section ────────────────────────────────────────────────────
  cursor++;
  sectionHeader(cursor++,
    '🔵  VOLUME STRONG — Vol Ratio ≥ 1.5 but Del Ratio < 1.5 (' + volStrongList.length + ' stocks — volume without delivery confirmation)',
    '#0277bd');
  if (volStrongList.length > 0) {
    tableHeader(cursor++, ['#', 'Symbol', 'Index', 'Del Ratio', 'Vol Ratio', 'Score', 'Days', '← Del Gap to 2.0', '← Vol Gap to 1.5'], '#01579b');
    volStrongList.slice(0, 15).forEach((s, i) => {
      sw.setRowHeight(cursor, 21);
      sw.getRange(cursor, 1, 1, 9).setValues([[
        i + 1, s.symbol, s.index || '',
        s.del.toFixed(4), s.vol.toFixed(4), s.score.toFixed(3), s.days,
        '−' + s.delGap.toFixed(2), s.volGap <= 0 ? '✔' : '−' + s.volGap.toFixed(2)
      ]]).setBackground(i % 2 === 0 ? '#e3f2fd' : '#e1f0fb').setFontColor('#212121');
      sw.getRange(cursor, 2).setFontWeight('bold').setFontSize(10);
      applyIndexChip(cursor, s.index);
      cursor++;
    });
  } else {
    sw.getRange(cursor++, 1, 1, 10).merge()
      .setValue('No stocks currently in this category.')
      .setFontStyle('italic').setFontColor('#666666').setBackground('#f0f7ff');
  }

  ss.toast('Signal Watch rebuilt ✅', 'NSE Signal Watch', 4);
}
