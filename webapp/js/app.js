// ── SMK Screener — App Logic ──────────────────────────────────────────────
'use strict';

const API_BASE          = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php';
const API_SIGNALS       = API_BASE + '?type=signals&format=json';
const API_ANALYSIS      = API_BASE + '?type=analysis&format=json';
const API_INTRADAY      = API_BASE + '?type=intraday&format=json';
const API_VALSWING      = API_BASE + '?type=validateswing&format=json';
const API_VALINTRA      = API_BASE + '?type=validateintraday&format=json';
const API_NEWS          = API_BASE + '?type=news&format=json';
const API_SCAN_INTRADAY    = API_BASE + '?type=scanner_intraday&format=json';
const API_SCAN_SWING       = API_BASE + '?type=scanner_swing&format=json';
const API_SWING_INTRADAY   = API_BASE + '?type=swing_intraday&format=json';

let globalData    = [];
let intradayData       = [];
let swingIntradayData  = null;   // null = not yet fetched
let intradaySubView    = 'orb';  // 'orb' | 'si'
let newsData           = null;            // null = not yet fetched
let newsFilter    = 'all';           // 'all' | 'positive' | 'negative' | 'stocks'
let currentView   = 'intraday';      // 'signals' | 'intraday' | 'watchlist' | 'validate' | 'news'
let validateSubView = 'swing';       // 'swing' | 'intraday'
let validateSwingData    = null;
let validateIntradayData = null;
let scannerSubView       = 'intraday'; // 'intraday' | 'swing'
let scannerIntradayData  = null;
let scannerSwingData     = null;
let scannerIndexFilter   = 'N500';
let scannerSectorFilter  = 'all';
let scannerSortCol       = null;
let scannerSortAsc       = false;

// Column definitions — key matches scanner-col-{key} CSS class on <th> and <td>
const SCANNER_INTRA_COLS = [
    { key: 'sector',        label: 'Sector',     on: true,  type: 'data-sel' },
    { key: 'gap_pct',       label: 'Gap%',        on: true,  type: 'num' },
    { key: 'prev_close',    label: 'Prev Close',  on: false, type: 'num' },
    { key: 'open_price',    label: 'Open',        on: true,  type: 'num' },
    { key: 'orl',           label: 'ORL',         on: true,  type: 'num' },
    { key: 'orh',           label: 'ORH',         on: true,  type: 'num' },
    { key: 'close_price',   label: 'Close',       on: true,  type: 'num' },
    { key: 'vwap',          label: 'VWAP',        on: true,  type: 'num' },
    { key: 'pct_from_open', label: '%Open',       on: true,  type: 'num' },
    { key: 'volume',        label: 'Volume',      on: true,  type: 'num' },
    { key: 'avg_volume',    label: 'Avg Vol',     on: false, type: 'num' },
    { key: 'volume_ratio',  label: 'Vol Ratio',   on: true,  type: 'num' },
    { key: 'c1',            label: 'C1',          on: true,  type: 'sel',
      options: [{v:'',l:'All'},{v:'breakout',l:'↑Breakout'},{v:'breakdown',l:'↓Breakdown'},{v:'none',l:'None'}] },
    { key: 'signal_fired',  label: 'Signal',      on: true,  type: 'sel',
      options: [{v:'',l:'All'},{v:'breakdown',l:'Breakdown'},{v:'breakout',l:'Breakout'}] },
];
const SCANNER_SWING_COLS = [
    { key: 'sector',        label: 'Sector',      on: true,  type: 'data-sel' },
    { key: 'avg_del_5',     label: 'Avg Del 5',   on: true,  type: 'num' },
    { key: 'avg_del_30',    label: 'Avg Del 30',  on: true,  type: 'num' },
    { key: 'avg_vol_5',     label: 'Avg Vol 5',   on: true,  type: 'num' },
    { key: 'avg_vol_30',    label: 'Avg Vol 30',  on: true,  type: 'num' },
    { key: 'del_ratio',     label: 'Del Ratio',   on: true,  type: 'num' },
    { key: 'vol_ratio',     label: 'Vol Ratio',   on: true,  type: 'num' },
    { key: 'del_days',      label: 'Del Days',    on: true,  type: 'num' },
    { key: 'vol_days',      label: 'Vol Days',    on: true,  type: 'num' },
    { key: 'del_pct_ratio', label: 'Del% Ratio',  on: false, type: 'num' },
    { key: 'pct_change_5d', label: '5D Chg%',     on: false, type: 'num' },
    { key: 'atr_ratio',     label: 'ATR Ratio',   on: false, type: 'num' },
    { key: 'sma_slope',     label: 'SMA Slope',   on: false, type: 'num' },
    { key: 'float_del_pct', label: 'Float Del%',  on: false, type: 'num' },
    { key: 'free_float',    label: 'Free Float',  on: false, type: 'num' },
    { key: 'close_pos',     label: 'Close Pos',   on: true,  type: 'num' },
    { key: 'ltp',           label: 'LTP',         on: true,  type: 'num' },
    { key: 'signal',        label: 'Signal',      on: true,  type: 'sel',
      options: [{v:'',l:'All'},{v:'FRESH_BUY',l:'Fresh Buy'},{v:'ACTIVE_BUY',l:'Active Buy'},{v:'WATCH',l:'Watch'},{v:'FRESH_DISTRIBUTE',l:'Fresh Dist'},{v:'ACTIVE_DISTRIBUTE',l:'Active Dist'},{v:'NONE',l:'None'}] },
];

// Load column visibility from localStorage (falls back to defaults above)
function _loadColVis(cols, lsKey) {
    try {
        const saved = JSON.parse(localStorage.getItem(lsKey) || '{}');
        const vis = {};
        cols.forEach(c => { vis[c.key] = c.key in saved ? saved[c.key] : c.on; });
        return vis;
    } catch { return Object.fromEntries(cols.map(c => [c.key, c.on])); }
}
let scannerIntraColVis = _loadColVis(SCANNER_INTRA_COLS, 'smk_intra_cols');
let scannerSwingColVis = _loadColVis(SCANNER_SWING_COLS, 'smk_swing_cols');
let scannerIntraFilters = {};
let scannerSwingFilters = {};
let scannerActivePreset  = 'all';   // active preset chip key
let intradayIndexFilter  = 'N500';   // 'all' | 'N50' | 'NXT50' | 'MIDCAP' | 'SMLCAP' | 'N500' | 'OTHER'
let intradaySectorFilter = 'all';    // 'all' | any sector string
let activeFilter = 'all';       // 'all' | 'active' | 'distribute' | 'near' | 'vol'
let indexFilter  = 'N500';      // 'all' | 'N50' | 'NXT50' | 'MIDCAP' | 'SMLCAP' | 'N500' | 'OTHER'
let sectorFilter = 'all';       // 'all' | any sector string
let sortCol = 'total_30d_vol';
let sortAsc = false;
let swingLoaded = false;
let watchlist = JSON.parse(localStorage.getItem('smk_watchlist') || '[]');

let ui = {};
let lastSwingDate = '';

// ── Watchlist toggle (called from inline HTML) ────────────────────────────
window.toggleWatchlist = function (symbol) {
    watchlist = watchlist.includes(symbol)
        ? watchlist.filter(s => s !== symbol)
        : [...watchlist, symbol];
    localStorage.setItem('smk_watchlist', JSON.stringify(watchlist));
    renderCurrentView();
};

// ── Boot ──────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
    // 1. Load partials — table.html no longer needed
    await loadComponent('layout-sidebar', 'partials/sidebar.html?v=5.3');
    await loadComponent('layout-header', 'partials/header.html?v=5.1');
    await loadComponent('layout-view-dashboard', 'partials/dashboard.html?v=8.0');
    // layout-view-generic is now unused (both views live in dashboard.html)

    // 2. Bind UI refs
    bindUI();

    // 3. Wire everything
    initNavigation();
    initFilterChips();
    initSorting();
    initValidateSubToggle();
    initIntradaySubToggle();
    initScannerSubToggle();
    initScannerSorting();
    initDragScroll();

    // 5. Refresh button
    ui.btnRefresh?.addEventListener('click', () => {
        const icon = ui.btnRefresh.querySelector('i');
        icon.className = 'ri-loader-4-line ri-spin';
        fetchData().finally(() => { icon.className = 'ri-refresh-line'; });
    });

    // 6. Search inputs
    document.getElementById('table-search')?.addEventListener('input', renderCurrentView);
    document.getElementById('intraday-search')?.addEventListener('input', renderCurrentView);
    document.getElementById('si-search')?.addEventListener('input', renderSwingIntraday);
    document.getElementById('watchlist-search')?.addEventListener('input', renderCurrentView);
    document.getElementById('news-search')?.addEventListener('input', renderNews);
    document.getElementById('scanner-search')?.addEventListener('input', renderScanner);
    document.getElementById('scanner-index-filter')?.addEventListener('change', e => {
        scannerIndexFilter = e.target.value; renderScanner();
    });
    document.getElementById('scanner-sector-filter')?.addEventListener('change', e => {
        scannerSectorFilter = e.target.value; renderScanner();
    });

    // 6c. News filter chips
    document.addEventListener('click', e => {
        const btn = e.target.closest('[data-news-filter]');
        if (!btn) return;
        document.querySelectorAll('[data-news-filter]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        newsFilter = btn.getAttribute('data-news-filter');
        renderNews();
    });

    // 6a. Expand search only when the text input is focused (not selects)
    document.querySelectorAll('.smk-search input').forEach(input => {
        input.addEventListener('focus', () => input.closest('.smk-search').classList.add('search-active'));
        input.addEventListener('blur',  () => input.closest('.smk-search').classList.remove('search-active'));
    });

    // 6b. Intraday filters
    document.getElementById('intraday-index-filter')?.addEventListener('change', e => {
        intradayIndexFilter = e.target.value;
        renderIntraday();
    });
    document.getElementById('intraday-sector-filter')?.addEventListener('change', e => {
        intradaySectorFilter = e.target.value;
        renderIntraday();
    });

    // 7. NSE index filter dropdown
    document.getElementById('index-filter')?.addEventListener('change', e => {
        indexFilter = e.target.value;
        renderCurrentView();
    });

    // 7b. Sector filter dropdown
    document.getElementById('sector-filter')?.addEventListener('change', e => {
        sectorFilter = e.target.value;
        renderCurrentView();
    });

    // 8. Boot into intraday view — sets title, nav active state, and fetches data
    switchView('intraday');
});

// ── Partial loader ────────────────────────────────────────────────────────
async function loadComponent(id, path) {
    try {
        const res = await fetch(path);
        const html = await res.text();
        const el = document.getElementById(id);
        if (el) el.innerHTML = html;
    } catch (e) { console.error('Failed to load', path, e); }
}

function bindUI() {
    ui = {
        apiStatus: document.getElementById('api-status'),
        apiStatusMobile: document.getElementById('api-status-mobile'),
        statusDotD: document.getElementById('status-dot-desktop'),
        statusDotM: document.getElementById('status-dot-mobile'),
        lastUpdated: document.getElementById('last-updated'),
        btnRefresh: document.getElementById('refresh-btn'),
        kpiTotal: document.getElementById('kpi-total'),
        kpiActive: document.getElementById('kpi-active'),
        kpiNear: document.getElementById('kpi-near'),
        kpiVol: document.getElementById('kpi-vol'),
        pageTitle: document.getElementById('page-title'),
    };
}

// ── Navigation ────────────────────────────────────────────────────────────
function initNavigation() {
    document.querySelectorAll('[data-view]').forEach(el => {
        el.addEventListener('click', e => {
            e.preventDefault();
            switchView(el.getAttribute('data-view'));
        });
    });
}

function switchView(view) {
    currentView = view;

    // Sync all nav elements
    document.querySelectorAll('[data-view]').forEach(el =>
        el.classList.toggle('active', el.getAttribute('data-view') === view)
    );

    const views = { signals: 'view-signals', intraday: 'view-intraday', watchlist: 'view-watchlist', validate: 'view-validate', news: 'view-news', scanner: 'view-scanner' };
    Object.entries(views).forEach(([v, id]) => {
        const el = document.getElementById(id);
        if (!el) return;
        if (v === view) { el.classList.remove('hidden'); el.classList.add('active'); }
        else            { el.classList.remove('active'); el.classList.add('hidden'); }
    });

    const titles = {
        intraday:  '<i class="ri-flashlight-line"  style="margin-right:8px;color:var(--smk-accent)"></i>Intraday Signals',
        signals:   '<i class="ri-radar-line"        style="margin-right:8px;color:var(--smk-accent)"></i>Swing Signals',
        watchlist: '<i class="ri-star-line"         style="margin-right:8px;color:var(--smk-accent)"></i>My Watchlist',
        news:      '<i class="ri-broadcast-line"    style="margin-right:8px;color:var(--smk-accent)"></i>Market News',
        validate:  '<i class="ri-shield-check-line" style="margin-right:8px;color:var(--smk-accent)"></i>Validate',
        scanner:   '<i class="ri-equalizer-2-line"  style="margin-right:8px;color:var(--smk-accent)"></i>Scanner',
    };
    if (ui.pageTitle) ui.pageTitle.innerHTML = titles[view] || view;

    if (view === 'scanner') {
        updateScannerCsvLink();
        if (scannerSubView === 'intraday') {
            if (scannerIntradayData === null) fetchScannerIntraday();
            else renderScannerIntraday();
        } else {
            if (scannerSwingData === null) fetchScannerSwing();
            else renderScannerSwing();
        }
        return;
    } else if (view === 'validate') {
        fetchValidateData();
        return;
    } else if (view === 'news') {
        if (ui.lastUpdated) ui.lastUpdated.textContent = 'Last 24 hours';
        if (newsData === null) fetchNewsData();
        else renderNews();
        return;
    } else if (view === 'intraday') {
        fetchIntradayData();
    } else if (view === 'signals') {
        if (ui.lastUpdated && lastSwingDate) ui.lastUpdated.textContent = `As of ${lastSwingDate}`;
        if (!swingLoaded) {
            fetchData().then(() => { swingLoaded = true; });
        } else {
            renderCurrentView();
        }
    } else {
        if (ui.lastUpdated && lastSwingDate) ui.lastUpdated.textContent = `As of ${lastSwingDate}`;
        renderCurrentView();
    }
}

// ── KPI Ribbon Filters ──────────────────────────────────────────────────────
function initFilterChips() {
    // Highlight the default active chip on load
    document.querySelectorAll('.kpi-ribbon-item').forEach(btn => {
        if (btn.getAttribute('data-filter') === activeFilter)
            btn.classList.add('active');

        btn.addEventListener('click', () => {
            const isActive = btn.classList.contains('active');
            document.querySelectorAll('.kpi-ribbon-item').forEach(c => c.classList.remove('active'));
            if (isActive) {
                activeFilter = 'all'; // Toggle off → show all
            } else {
                btn.classList.add('active');
                activeFilter = btn.getAttribute('data-filter');
            }
            renderCurrentView();
        });
    });
}

// ── Sorting ───────────────────────────────────────────────────────────────
function initSorting() {
    document.querySelectorAll('th.sortable').forEach(th => {
        th.addEventListener('click', () => {
            const col = th.getAttribute('data-sort');
            sortAsc = sortCol === col ? !sortAsc : false;
            sortCol = col;
            document.querySelectorAll('th.sortable i').forEach(i => {
                i.className = 'ri-arrow-up-down-line'; i.style.opacity = '0.4';
            });
            const icon = th.querySelector('i');
            if (icon) { icon.className = sortAsc ? 'ri-arrow-up-line' : 'ri-arrow-down-line'; icon.style.opacity = '1'; }
            renderCurrentView();
        });
    });
}

// ── Data Fetch ────────────────────────────────────────────────────────────
async function fetchData() {
    setStatus('loading');
    try {
        const [sigRes, anaRes] = await Promise.all([fetch(API_SIGNALS), fetch(API_ANALYSIS)]);
        if (!sigRes.ok || !anaRes.ok) throw new Error('API error');
        const sigJson = await sigRes.json();
        const anaJson = await anaRes.json();
        if (sigJson?.data && anaJson?.data) {
            processData(sigJson.data, anaJson.data, sigJson.meta);
            setStatus('online');
        }
    } catch (err) {
        console.error(err);
        setStatus('offline');
    }
}

function setStatus(state) {
    [ui.statusDotD, ui.statusDotM].forEach(d => {
        if (!d) return;
        d.className = 'status-dot' + (state === 'online' ? ' online' : state === 'offline' ? ' offline' : '');
    });
    [ui.apiStatus, ui.apiStatusMobile].forEach(t => {
        if (!t) return;
        t.textContent = state === 'online' ? 'Live' : state === 'offline' ? 'Offline' : 'Loading…';
    });
}

// ── Process ───────────────────────────────────────────────────────────────
function processData(sigData, anaData, meta) {
    const anaMap = {};
    anaData.forEach(r => { anaMap[r.symbol] = r; });

    globalData = sigData.map(row => {
        const del    = parseFloat(row.del_ratio) || 0;
        const vol    = parseFloat(row.vol_ratio) || 0;
        const active = parseInt(row.signal_active) === 1;
        const sc     = row.signal_class || 'NONE';

        // Primary category — drives ribbon filter and row border colour
        let category = 'neutral';
        if (active)                         category = 'active';
        else if (del >= 1.5 && vol >= 1.3)  category = 'near';
        else if (vol >= 1.5)                category = 'vol';

        const ana = anaMap[row.symbol] || {};
        const d0vol  = parseFloat(ana.d0_vol) || 0;
        const d1vol  = parseFloat(ana.d1_vol) || 0;
        const v30    = parseFloat(ana.total_30d_vol) || 0;
        const d30    = parseFloat(ana.total_30d_deliv) || 0;
        const momPct = d1vol > 0 ? ((d0vol - d1vol) / d1vol) * 100 : 0;

        return { symbol: row.symbol || 'UNKNOWN', del, vol, score: del * vol, active,
                 signal_class: sc, signal_age: parseInt(row.signal_age) || 0,
                 category,
                 entry_price:  parseFloat(row.entry_price)  || null,
                 stop_loss:    parseFloat(row.stop_loss)    || null,
                 target_price: parseFloat(row.target_price) || null,
                 index: (row.index_label || '').trim(),
                 sector: (row.sector || '').trim(),
                 close_price: parseFloat(row.close_price) || 0,
                 ltp: parseFloat(row.ltp) || parseFloat(row.close_price) || 0,
                 d0_vol: d0vol, d1_vol: d1vol, total_30d_vol: v30, total_30d_deliv: d30, momentum_pct: momPct };
    });

    if (meta?.trade_date && ui.lastUpdated) {
        lastSwingDate = meta.trade_date;
        ui.lastUpdated.textContent = `As of ${meta.trade_date}`;
    }

    updateKPIs();
    populateSectorDropdown();
    renderCurrentView();
}

// ── KPIs ──────────────────────────────────────────────────────────────────
function updateKPIs() {
    const isBuy  = d => d.category === 'active' && !d.signal_class?.includes('DISTRIBUTE');
    const isSell = d => d.category === 'active' &&  d.signal_class?.includes('DISTRIBUTE');
    const nBuy   = topNPerIndex(globalData.filter(isBuy)).length;
    const nSell  = topNPerIndex(globalData.filter(isSell)).length;
    const nNear  = topNPerIndex(globalData.filter(d => d.category === 'near')).length;
    const nVol   = topNPerIndex(globalData.filter(d => d.category === 'vol')).length;
    animateCount(document.getElementById('kpi-active'),     0, nBuy,  800);
    animateCount(document.getElementById('kpi-distribute'), 0, nSell, 800);
    animateCount(document.getElementById('kpi-near'),       0, nNear, 800);
    animateCount(document.getElementById('kpi-vol'),        0, nVol,  800);
}

// ── Sector Dropdown ───────────────────────────────────────────────────────
function populateSectorDropdown() {
    const el = document.getElementById('sector-filter');
    if (!el) return;
    const sectors = [...new Set(globalData.map(d => d.sector).filter(Boolean))].sort();
    const current = sectorFilter;
    el.innerHTML = '<option value="all">All Sectors</option>' +
        sectors.map(s => `<option value="${s}"${s === current ? ' selected' : ''}>${s}</option>`).join('');
}

// ── Render dispatcher ─────────────────────────────────────────────────────
function renderCurrentView() {
    if (currentView === 'signals')        renderSignals();
    else if (currentView === 'intraday')  renderIntraday();
    else if (currentView === 'validate')  fetchValidateData();
    else renderWatchlist();
}

// ── Intraday fetch ────────────────────────────────────────────────────────
async function fetchIntradayData() {
    try {
        const res  = await fetch(API_INTRADAY);
        const json = await res.json();
        intradayData = json?.data || [];
        // Show today's date for intraday view, not the swing bhavcopy date
        if (ui.lastUpdated) {
            const today = new Date().toISOString().slice(0, 10);
            ui.lastUpdated.textContent = `As of ${today}`;
        }
        populateIntradaySectorDropdown();
        renderIntraday();
    } catch (err) {
        console.error('Intraday fetch failed', err);
        intradayData = [];
        renderIntraday();
    }
}

function populateIntradaySectorDropdown() {
    const el = document.getElementById('intraday-sector-filter');
    if (!el) return;
    const sectors = [...new Set(intradayData.map(d => d.sector).filter(Boolean))].sort();
    const current = intradaySectorFilter;
    el.innerHTML = '<option value="all">All Sectors</option>' +
        sectors.map(s => `<option value="${s}"${s === current ? ' selected' : ''}>${s}</option>`).join('');
}

// ── First-candle filter helper ────────────────────────────────────────────
// Returns only rows with the opening-range breakout time (09:30 = first signal bar after 10-min OR)
function firstCandleFilter(rows) {
    return rows.filter(r => r.signal_dt && r.signal_dt.slice(11, 16) === '09:30');
}

// ── Intraday render ───────────────────────────────────────────────────────
function renderIntraday() {
    let data = [...intradayData];

    // Index filter
    if (intradayIndexFilter === 'N500')       data = data.filter(d => d.index_label !== '');
    else if (intradayIndexFilter === 'OTHER') data = data.filter(d => d.index_label === '');
    else if (intradayIndexFilter !== 'all')   data = data.filter(d => d.index_label === intradayIndexFilter);

    // Sector filter
    if (intradaySectorFilter !== 'all') data = data.filter(d => d.sector === intradaySectorFilter);

    // Search
    const term = (document.getElementById('intraday-search')?.value || '').toUpperCase().trim();
    if (term) data = data.filter(d => d.symbol.toUpperCase().includes(term));

    // First-candle filter: only show signals from the earliest firing time of the day
    data = firstCandleFilter(data);

    // KPIs — reflect first-candle filtered data
    const kpiCount   = document.getElementById('kpi-intraday-count');
    const kpiSectors = document.getElementById('kpi-intraday-sectors');
    const kpiTime    = document.getElementById('kpi-intraday-time');
    if (kpiCount)   kpiCount.textContent   = data.length;
    if (kpiSectors) kpiSectors.textContent = new Set(data.map(d => d.sector).filter(Boolean)).size;
    if (kpiTime && data.length) {
        kpiTime.textContent = data[0].signal_dt ? data[0].signal_dt.slice(11, 16) : '—';
    }

    const rowsEl  = document.getElementById('intraday-rows');
    const tableEl = document.getElementById('intraday-table-body');
    const empty   = `<div class="empty-state"><i class="ri-flashlight-line"></i>No intraday signals today.</div>`;

    if (!data.length) {
        if (rowsEl)  rowsEl.innerHTML  = empty;
        if (tableEl) tableEl.innerHTML = `<tr><td colspan="9">${empty}</td></tr>`;
        return;
    }
    if (rowsEl)  rowsEl.innerHTML  = data.map(r => intradayRowHTML(r)).join('');
    if (tableEl) tableEl.innerHTML = data.map(r => intradayTableRowHTML(r)).join('');
}

// ── Intraday Sub-Toggle (ORB | SI) ────────────────────────────────────────
function initIntradaySubToggle() {
    document.addEventListener('click', e => {
        const btn = e.target.closest('[data-intraday-panel]');
        if (!btn) return;
        const panelId = btn.getAttribute('data-intraday-panel');
        intradaySubView = panelId === 'intraday-si-panel' ? 'si' : 'orb';

        document.querySelectorAll('[data-intraday-panel]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');

        document.getElementById('intraday-orb-panel').style.display = intradaySubView === 'orb' ? '' : 'none';
        document.getElementById('intraday-si-panel').style.display  = intradaySubView === 'si'  ? '' : 'none';
        document.getElementById('kpi-orb-ribbon').style.display     = intradaySubView === 'orb' ? '' : 'none';
        document.getElementById('kpi-si-ribbon').style.display      = intradaySubView === 'si'  ? '' : 'none';

        if (intradaySubView === 'si') {
            if (swingIntradayData === null) fetchSwingIntraday();
            else renderSwingIntraday();
        }
    });
}

// ── Swing-Intraday fetch ──────────────────────────────────────────────────
async function fetchSwingIntraday() {
    const rowsEl  = document.getElementById('si-rows');
    const tableEl = document.getElementById('si-table-body');
    const loading = `<div class="empty-state"><i class="ri-loader-4-line ri-spin"></i><div>Loading…</div></div>`;
    if (rowsEl)  rowsEl.innerHTML  = loading;
    if (tableEl) tableEl.innerHTML = `<tr><td colspan="11">${loading}</td></tr>`;
    try {
        const res  = await fetch(API_SWING_INTRADAY);
        const json = await res.json();
        swingIntradayData = json?.data || [];
        renderSwingIntraday();
    } catch (err) {
        console.error('SI fetch failed', err);
        swingIntradayData = [];
        renderSwingIntraday();
    }
}

// ── Swing-Intraday render ─────────────────────────────────────────────────
function renderSwingIntraday() {
    let data = swingIntradayData ? [...swingIntradayData] : [];

    // Populate SI KPIs from unfiltered data
    const kpiCount   = document.getElementById('kpi-si-count');
    const kpiSectors = document.getElementById('kpi-si-sectors');
    const kpiBestRR  = document.getElementById('kpi-si-best-rr');
    const boCount = data.filter(d => d.signal_type !== 'breakdown').length;
    const bdCount = data.filter(d => d.signal_type === 'breakdown').length;
    if (kpiCount)   kpiCount.textContent   = `${boCount}↑ ${bdCount}↓`;
    if (kpiSectors) kpiSectors.textContent = new Set(data.map(d => d.sector).filter(Boolean)).size;
    if (kpiBestRR) {
        const best = data.reduce((m, d) => Math.max(m, parseFloat(d.risk_reward) || 0), 0);
        kpiBestRR.textContent = best > 0 ? best.toFixed(2) : '—';
    }

    const term = (document.getElementById('si-search')?.value || '').toUpperCase().trim();
    if (term) data = data.filter(d => d.symbol.toUpperCase().includes(term));

    const rowsEl  = document.getElementById('si-rows');
    const tableEl = document.getElementById('si-table-body');
    const empty   = `<div class="empty-state"><i class="ri-building-line"></i>No SI breakouts today.</div>`;

    if (!data.length) {
        if (rowsEl)  rowsEl.innerHTML  = empty;
        if (tableEl) tableEl.innerHTML = `<tr><td colspan="12">${empty}</td></tr>`;
        return;
    }
    if (rowsEl)  rowsEl.innerHTML  = data.map(r => siRowHTML(r)).join('');
    if (tableEl) tableEl.innerHTML = data.map(r => siTableRowHTML(r)).join('');
}

function siRowHTML(r) {
    const isBo     = r.signal_type !== 'breakdown';
    const typeBadge = isBo
        ? `<span class="badge-breakout badge-icon"><i class="ri-arrow-up-circle-fill"></i>Breakout</span>`
        : `<span class="badge-breakdown badge-icon"><i class="ri-arrow-down-circle-fill"></i>Breakdown</span>`;
    const pctLabel = isBo ? '%Above High' : '%Below Low';
    const pctColor = isBo ? 'var(--smk-green)' : 'var(--smk-red)';
    const keyLevel = isBo ? fmtPrice(r.prev_high) : fmtPrice(r.prev_low);
    const keyLabel = isBo ? 'Prev High' : 'Prev Low';
    return `<div class="stock-row ${isBo ? 'cat-intraday-breakout' : 'cat-intraday-breakdown'}">
        <div class="stock-row-header">
            <div class="stock-row-left">
                <div class="stock-row-symbol">${r.symbol}</div>
                <div class="stock-row-sub" style="color:var(--smk-text-2);font-size:11px">${r.sector || r.index_label || '—'}</div>
            </div>
            <div class="stock-row-right d-flex align-items-center">
                ${typeBadge}
            </div>
        </div>
        <div class="trade-plan-grid">
            <div class="trade-metric">
                <span class="lbl">${keyLabel}</span>
                <span class="val">${keyLevel}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Entry</span>
                <span class="val">${fmtPrice(r.entry_price)}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Stop</span>
                <span class="val val-sl">${fmtPrice(r.stop_loss)}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Target</span>
                <span class="val val-tgt">${fmtPrice(r.target_price)}</span>
            </div>
        </div>
        <div class="trade-plan-grid" style="margin-top:4px">
            <div class="trade-metric">
                <span class="lbl">${pctLabel}</span>
                <span class="val" style="color:${pctColor}">${fmtPct(r.pct_from_key_level)}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Del Ratio</span>
                <span class="val">${parseFloat(r.del_ratio).toFixed(2)}x</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Vol EOD</span>
                <span class="val">${parseFloat(r.vol_ratio_eod).toFixed(2)}x</span>
            </div>
        </div>
    </div>`;
}

function siTableRowHTML(r) {
    const isBo    = r.signal_type !== 'breakdown';
    const rr      = parseFloat(r.risk_reward) || 0;
    const rrCls   = rr >= 1.5 ? 'kpi-green' : '';
    const pct     = parseFloat(r.pct_from_key_level) || 0;
    const pctCls  = isBo ? 'kpi-green' : 'kpi-red';
    const keyLvl  = isBo ? fmtPrice(r.prev_high) : fmtPrice(r.prev_low);
    const typeBadge = isBo
        ? `<span class="badge-breakout badge-icon" style="font-size:10px"><i class="ri-arrow-up-circle-fill"></i>BO</span>`
        : `<span class="badge-breakdown badge-icon" style="font-size:10px"><i class="ri-arrow-down-circle-fill"></i>BD</span>`;
    return `<tr>
        <td><strong>${r.symbol}</strong></td>
        <td style="color:var(--smk-text-2)">${r.sector || '—'}</td>
        <td>${keyLvl}</td>
        <td>${fmtPrice(r.close_price)}</td>
        <td class="${pctCls}">${fmtPct(pct)}</td>
        <td>${parseFloat(r.del_ratio).toFixed(2)}</td>
        <td>${parseFloat(r.vol_ratio_eod).toFixed(2)}x</td>
        <td>${fmtPrice(r.entry_price)}</td>
        <td class="kpi-red">${fmtPrice(r.stop_loss)}</td>
        <td class="kpi-green">${fmtPrice(r.target_price)}</td>
        <td class="${rrCls}">${rr.toFixed(2)}</td>
        <td class="pe-col">${typeBadge}</td>
    </tr>`;
}

// ── Signals view ──────────────────────────────────────────────────────────
const TOP_N_PER_INDEX = 5;
const INDEX_BUCKETS   = ['N50', 'NXT50', 'MIDCAP', 'SMLCAP'];

function sigPriority(d) {
    // Sort order: Active Buy → Active Sell → Watch/Near → Vol
    if (d.category === 'active' && !d.signal_class?.includes('DISTRIBUTE')) return 0;
    if (d.category === 'active' &&  d.signal_class?.includes('DISTRIBUTE')) return 1;
    if (d.category === 'near')  return 2;
    if (d.category === 'vol')   return 3;
    return 4;
}

function topNPerIndex(pool) {
    // Top-N per index bucket, sorted by signal priority then score desc.
    // Active Buy > Active Sell > Watch > Vol within each bucket.
    const result = [];
    for (const bucket of INDEX_BUCKETS) {
        pool.filter(d => d.index === bucket)
            .sort((a, b) => (sigPriority(a) - sigPriority(b)) || (b.score - a.score))
            .slice(0, TOP_N_PER_INDEX)
            .forEach(d => result.push(d));
    }
    return result;
}

function renderSignals() {
    // Start with all signal-category stocks
    let pool = globalData.filter(d => ['active', 'near', 'vol'].includes(d.category));

    // Hard category filter — clicking a KPI tab narrows the pool
    if      (activeFilter === 'active')     pool = pool.filter(d => d.category === 'active' && !d.signal_class?.includes('DISTRIBUTE'));
    else if (activeFilter === 'distribute') pool = pool.filter(d => d.category === 'active' &&  d.signal_class?.includes('DISTRIBUTE'));
    else if (activeFilter === 'near')       pool = pool.filter(d => d.category === 'near');
    else if (activeFilter === 'vol')        pool = pool.filter(d => d.category === 'vol');

    // Sector filter
    if (sectorFilter !== 'all') pool = pool.filter(d => d.sector === sectorFilter);

    // Search — bypass top-N, show all matches sorted by score
    const term = (document.getElementById('table-search')?.value || '').toUpperCase().trim();
    if (term) {
        const matches = pool.filter(d => d.symbol.includes(term))
                            .sort((a, b) => b.score - a.score);
        renderToTargets(matches, 'signals-rows', 'signals-table-body',
            currentView === 'signals' && !matches.length ? 'No signals match your filter.' : null);
        return;
    }

    // Index filter
    let data;
    if (indexFilter === 'N500' || indexFilter === 'all') {
        if (activeFilter === 'all') {
            // Run topNPerIndex independently per category so vol stocks can't be
            // displaced when buy/near stocks fill all 5 slots in a bucket.
            const isBuy  = d => d.category === 'active' && !d.signal_class?.includes('DISTRIBUTE');
            const isSell = d => d.category === 'active' &&  d.signal_class?.includes('DISTRIBUTE');
            const seen   = new Set();
            const dedup  = arr => arr.filter(d => !seen.has(d.symbol) && seen.add(d.symbol));
            data = [
                ...dedup(topNPerIndex(pool.filter(isBuy))),
                ...dedup(topNPerIndex(pool.filter(isSell))),
                ...dedup(topNPerIndex(pool.filter(d => d.category === 'near'))),
                ...dedup(topNPerIndex(pool.filter(d => d.category === 'vol'))),
            ];
        } else {
            // Single category selected — one topNPerIndex pass is correct
            data = topNPerIndex(pool)
                .sort((a, b) => (sigPriority(a) - sigPriority(b)) || (b.score - a.score));
        }
    } else if (indexFilter === 'OTHER') {
        data = pool.filter(d => d.index === '')
            .sort((a, b) => (sigPriority(a) - sigPriority(b)) || (b.score - a.score));
    } else {
        // Specific index: all stocks in that index, priority then score
        data = pool.filter(d => d.index === indexFilter)
            .sort((a, b) => (sigPriority(a) - sigPriority(b)) || (b.score - a.score));
    }

    renderToTargets(data, 'signals-rows', 'signals-table-body',
        currentView === 'signals' && !data.length ? 'No signals match your filter.' : null);
}

// ── Watchlist view ────────────────────────────────────────────────────────
function renderWatchlist() {
    let data = globalData.filter(d => watchlist.includes(d.symbol));
    const term = (document.getElementById('watchlist-search')?.value || '').toUpperCase().trim();
    if (term) data = data.filter(d => d.symbol.includes(term));
    data.sort((a, b) => sortAsc ? (a[sortCol] > b[sortCol] ? 1 : -1) : (b[sortCol] > a[sortCol] ? 1 : -1));

    renderToTargets(data, 'watchlist-rows', 'watchlist-table-body',
        !data.length ? 'Tap ☆ on any signal to save it here.' : null);
}

// ── Shared renderer ───────────────────────────────────────────────────────
function renderToTargets(data, rowsId, tableId, emptyMsg) {
    const rowsEl = document.getElementById(rowsId);
    const tableEl = document.getElementById(tableId);
    const empty = `<div class="empty-state"><i class="ri-inbox-line"></i>${emptyMsg || 'No results.'}</div>`;

    if (!data.length) {
        if (rowsEl) rowsEl.innerHTML = empty;
        if (tableEl) tableEl.innerHTML = `<tr><td colspan="8">${empty}</td></tr>`;
        return;
    }
    if (rowsEl) rowsEl.innerHTML = data.map(r => stockRowHTML(r)).join('');
    if (tableEl) tableEl.innerHTML = data.map(r => tableRowHTML(r)).join('');
}

// ── Compact Row (Mobile) ──────────────────────────────────────────────────
function stockRowHTML(row) {
    const isFav = watchlist.includes(row.symbol);
    const fmt   = v => v > 0 ? `₹${v.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : '—';
    const ltp   = row.ltp > 0 ? fmt(row.ltp) : (row.close_price > 0 ? fmt(row.close_price) : '—');
    const hasTrade = row.entry_price && row.stop_loss && row.target_price;
    return `<div class="stock-row cat-${row.category}">
        <div class="stock-row-header">
            <div class="stock-row-left">
                <div class="stock-row-symbol">${row.symbol}</div>
                <div class="stock-row-sub">
                    ${convictionHTML(row.score)}
                    ${indexChipSubtleHTML(row.index)}
                </div>
            </div>
            <div class="stock-row-right d-flex align-items-center gap-2">
                ${actionBadge(row.signal_class, row.category)}
                <i class="${isFav ? 'ri-star-fill active' : 'ri-star-line'} star-btn" onclick="toggleWatchlist('${row.symbol}')"></i>
            </div>
        </div>
        <div class="trade-plan-grid">
            <div class="trade-metric">
                <span class="lbl">LTP</span>
                <span class="val">${ltp}</span>
            </div>
            ${hasTrade ? `
            <div class="trade-metric">
                <span class="lbl">Entry</span>
                <span class="val">${fmt(row.entry_price)}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">SL</span>
                <span class="val val-sl">${fmt(row.stop_loss)}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Target</span>
                <span class="val val-tgt">${fmt(row.target_price)}</span>
            </div>` : `
            <div class="trade-metric" style="grid-column: span 3">
                <span class="lbl">30D Vol</span>
                <span class="val align-self-start">${fmtVol(row.total_30d_vol)}</span>
            </div>`}
        </div>
    </div>`;
}

// ── Desktop Table Row ─────────────────────────────────────────────────────
function tableRowHTML(row) {
    const isFav = watchlist.includes(row.symbol);
    const trend = formatTrend(row.momentum_pct);
    const fmt   = v => v > 0 ? `₹${v.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : '—';
    return `<tr>
        <td class="ps-col"><i class="${isFav ? 'ri-star-fill active' : 'ri-star-line'} star-btn" onclick="toggleWatchlist('${row.symbol}')"></i></td>
        <td><span class="symbol-bold">${row.symbol}</span> ${indexChipHTML(row.index)}</td>
        <td>${convictionHTML(row.score)}</td>
        <td style="font-weight:600">${fmtVol(row.total_30d_vol)}</td>
        <td class="${row.del >= 2 ? 'trend-up' : ''}">${row.del.toFixed(2)}x</td>
        <td class="${trend.cls}">${trend.text}</td>
        <td>${row.ltp > 0 ? fmt(row.ltp) : fmt(row.close_price)}</td>
        <td>${fmt(row.entry_price)}</td>
        <td>${fmt(row.stop_loss)}</td>
        <td>${fmt(row.target_price)}</td>
        <td class="pe-col">${actionBadge(row.signal_class, row.category)}</td>
    </tr>`;
}

// ── Single action badge — beginner-friendly, one label only ──────────────
function actionBadge(sc, category) {
    // Signal-class driven labels (authoritative when available)
    const scMap = {
        'FRESH_BUY':         ['badge-fresh-buy',   'ri-flashlight-fill',        'Buy'],
        'ACTIVE_BUY':        ['badge-fresh-buy',   'ri-flashlight-fill',        'Buy'],
        'STALE_BUY':         ['badge-stale-buy',   'ri-time-line',              'Late Entry'],
        'FRESH_DISTRIBUTE':  ['badge-fresh-dist',  'ri-alert-fill',             'Sell'],
        'ACTIVE_DISTRIBUTE': ['badge-fresh-dist',  'ri-alert-fill',             'Sell'],
        'STALE_DISTRIBUTE':  ['badge-stale-dist',  'ri-time-line',              'Old Sell'],
        'WATCH':             ['badge-watch',        'ri-eye-line',               'Watch'],
        'FADING':            ['badge-fading',       'ri-subtract-line',          'Exiting'],
    };
    if (scMap[sc]) {
        const [cls, icon, label] = scMap[sc];
        return `<span class="${cls} badge-icon"><i class="${icon}"></i>${label}</span>`;
    }
    // Fallback for near/vol stocks not yet at signal threshold
    if (category === 'near') return `<span class="badge-near badge-icon"><i class="ri-arrow-up-circle-fill"></i>Accumulating</span>`;
    if (category === 'vol')  return `<span class="badge-vol  badge-icon"><i class="ri-bar-chart-fill"></i>Vol Alert</span>`;
    return '';
}

// ── Intraday signal badge helper ──────────────────────────────────────────
function intradayBadgeHTML(signalType) {
    if (signalType === 'breakout')
        return `<span class="badge-breakout badge-icon"><i class="ri-arrow-up-circle-fill"></i>Breakout</span>`;
    return `<span class="badge-breakdown badge-icon"><i class="ri-arrow-down-circle-fill"></i>Breakdown</span>`;
}

// ── Intraday Row (Mobile) ─────────────────────────────────────────────────
function intradayRowHTML(r) {
    const isBreakout = r.signal_type === 'breakout';
    const fmt        = v => parseFloat(v) > 0
        ? `₹${parseFloat(v).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}`
        : '—';
    const ltp    = fmt(r.ltp || r.close_price);
    const entry  = fmt(r.entry_price);
    const stop   = fmt(r.stop_loss);
    const target = fmt(r.target_price);
    return `<div class="stock-row ${isBreakout ? 'cat-intraday-breakout' : 'cat-intraday-breakdown'}">
        <div class="stock-row-header">
            <div class="stock-row-left">
                <div class="stock-row-symbol">${r.symbol}</div>
                <div class="stock-row-sub">
                    ${indexChipSubtleHTML(r.index_label)}
                </div>
            </div>
            <div class="stock-row-right d-flex align-items-center">
                ${intradayBadgeHTML(r.signal_type)}
            </div>
        </div>
        <div class="trade-plan-grid">
            <div class="trade-metric">
                <span class="lbl">LTP</span>
                <span class="val">${ltp}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Entry</span>
                <span class="val">${entry}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">SL</span>
                <span class="val val-sl">${stop}</span>
            </div>
            <div class="trade-metric">
                <span class="lbl">Target</span>
                <span class="val val-tgt">${target}</span>
            </div>
        </div>
    </div>`;
}

// ── Intraday Table Row (Desktop) ──────────────────────────────────────────
function intradayTableRowHTML(r) {
    const time   = r.signal_dt ? r.signal_dt.slice(11, 16) : '';
    const fmt    = v => parseFloat(v) > 0
        ? `₹${parseFloat(v).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}`
        : '—';
    return `<tr>
        <td><span class="symbol-bold">${r.symbol}</span> ${indexChipHTML(r.index_label)}</td>
        <td style="font-size:12px;color:var(--smk-text-2)">${r.sector || '—'}</td>
        <td style="font-size:12px">${time}</td>
        <td>${fmt(r.ltp || r.close_price)}</td>
        <td>${parseFloat(r.volume_ratio).toFixed(2)}x</td>
        <td>${fmt(r.entry_price)}</td>
        <td>${fmt(r.stop_loss)}</td>
        <td>${fmt(r.target_price)}</td>
        <td class="pe-col">${intradayBadgeHTML(r.signal_type)}</td>
    </tr>`;
}

// ── Index chip ────────────────────────────────────────────────────────────
const IDX_COLORS  = { N50: '#1a237e', NXT50: '#1565c0', MIDCAP: '#00695c', SMLCAP: '#4e342e', N500: '#546e7a' };
const IDX_SUBTLE  = { N50: '#e8eaf6', NXT50: '#e3f2fd', MIDCAP: '#e0f2f1', SMLCAP: '#efebe9', N500: '#eceff1' };

function indexChipHTML(index) {
    const bg = IDX_COLORS[index];
    if (!bg) return `<span class="idx-chip" style="background:#78909c">OTHER</span>`;
    return `<span class="idx-chip" style="background:${bg}">${index}</span>`;
}

function indexChipSubtleHTML(index) {
    const bg = IDX_SUBTLE[index];
    const color = IDX_COLORS[index];
    if (!bg) return `<span class="idx-chip-subtle" style="background:#f1f5f9;color:#94a3b8">OTHER</span>`;
    return `<span class="idx-chip-subtle" style="background:${bg};color:${color}">${index}</span>`;
}

// ── Helpers ───────────────────────────────────────────────────────────────
function convictionHTML(score) {
    const count = score >= 5 ? 3 : score >= 2 ? 2 : 1;
    const cls = score >= 5 ? 'on-red' : score >= 2 ? 'on-orange' : 'on-green';
    const pips = [1, 2, 3].map(i => `<span class="pip ${i <= count ? cls : ''}"></span>`).join('');
    return `<span class="conviction-pip">${pips}</span>`;
}

function badgeHTML(category) {
    const map = {
        active:  ['badge-active',  'ri-checkbox-circle-fill', 'Buy Signal'],
        near:    ['badge-near',    'ri-arrow-up-circle-fill', 'Accumulating'],
        vol:     ['badge-vol',     'ri-bar-chart-fill',       'Vol Alert'],
        neutral: ['badge-neutral', 'ri-eye-line',             'Watch'],
    };
    const [cls, icon, label] = map[category] || map.neutral;
    return `<span class="${cls} badge-icon"><i class="${icon}"></i>${label}</span>`;
}

function formatTrend(pct) {
    if (!pct) return { text: '—', cls: 'trend-flat' };
    if (pct > 20) return { text: `▲ +${Math.round(pct)}%`, cls: 'trend-up' };
    if (pct > 5) return { text: `↑ +${Math.round(pct)}%`, cls: 'trend-up' };
    if (pct < -20) return { text: `▼ ${Math.round(pct)}%`, cls: 'trend-down' };
    if (pct < -5) return { text: `↓ ${Math.round(pct)}%`, cls: 'trend-down' };
    return { text: `→ ${Math.round(pct)}%`, cls: 'trend-flat' };
}

function fmtVol(v) {
    if (!v || isNaN(v)) return '—';
    if (v >= 1e7) return (v / 1e7).toFixed(2) + ' Cr';
    if (v >= 1e5) return (v / 1e5).toFixed(2) + ' L';
    return Math.round(v).toLocaleString();
}

function fmtPrice(v) {
    const n = parseFloat(v);
    if (!n || isNaN(n)) return '—';
    return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtPct(v) {
    const n = parseFloat(v);
    if (isNaN(n)) return '—';
    return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
}

// ── Drag-to-scroll for wide tables ────────────────────────────────────────
function initDragScroll() {
    // Use event delegation on document so it works for dynamically-loaded partials
    let dragging = false, dragEl = null, startX = 0, scrollStart = 0;

    document.addEventListener('mousedown', e => {
        const el = e.target.closest('.drag-scroll');
        if (!el) return;
        dragging  = true;
        dragEl    = el;
        startX    = e.pageX;
        scrollStart = el.scrollLeft;
        el.classList.add('is-dragging');
    });

    document.addEventListener('mousemove', e => {
        if (!dragging || !dragEl) return;
        const dx = e.pageX - startX;
        dragEl.scrollLeft = scrollStart - dx;
    });

    document.addEventListener('mouseup', () => {
        if (dragEl) dragEl.classList.remove('is-dragging');
        dragging = false;
        dragEl   = null;
    });
}

// ── Validate Sub-Toggle ────────────────────────────────────────────────────
function initValidateSubToggle() {
    document.addEventListener('click', e => {
        const btn = e.target.closest('[data-validate-panel]');
        if (!btn) return;
        const panelId = btn.getAttribute('data-validate-panel');
        validateSubView = panelId === 'validate-intraday' ? 'intraday' : 'swing';

        document.querySelectorAll('[data-validate-panel]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');

        document.querySelectorAll('.validate-panel').forEach(p => p.style.display = 'none');
        document.getElementById(panelId)?.style.removeProperty('display');

        updateValidateCsvLink();
        fetchValidateData();
    });
}

function updateValidateCsvLink() {
    const link = document.getElementById('validate-csv-link');
    if (!link) return;
    const type = validateSubView === 'intraday' ? 'validateintraday' : 'validateswing';
    link.href = `${API_BASE}?type=${type}&format=csv`;
    link.setAttribute('download', `smk_${type}.csv`);
}

// ── Validate Data Fetch ────────────────────────────────────────────────────
async function fetchValidateData() {
    updateValidateCsvLink();

    if (validateSubView === 'swing') {
        if (validateSwingData === null) await fetchValidateSwing();
        else renderValidateSwing();
    } else {
        if (validateIntradayData === null) await fetchValidateIntraday();
        else renderValidateIntraday();
    }
}

async function fetchValidateSwing() {
    setValidateLoading('swing');
    try {
        const res  = await fetch(API_VALSWING);
        const json = await res.json();
        validateSwingData = json?.data || [];
        renderValidateSwing();
        
        // Fetch diagnostics
        document.getElementById('swing-diagnostics-content').style.display = 'none';
        document.getElementById('swing-diagnostics-loading').style.display = 'block';
        document.getElementById('swing-diagnostics-loading').innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Fetching diagnostics...';
        try {
            const diagRes = await fetch('api/nse.php?type=swing_diagnostics');
            const diagJson = await diagRes.json();
            if (diagJson && diagJson.total > 0) {
                renderSwingDiagnostics(diagJson);
            } else {
                document.getElementById('swing-diagnostics-loading').innerHTML = 'Diagnostics not available yet.';
            }
        } catch (e) {
            document.getElementById('swing-diagnostics-loading').innerHTML = 'Failed to load diagnostics.';
        }
    } catch (err) {
        console.error('Validate swing fetch failed', err);
        validateSwingData = [];
        renderValidateSwing();
    }
}

async function fetchValidateIntraday() {
    setValidateLoading('intraday');
    try {
        const res  = await fetch(API_VALINTRA);
        const json = await res.json();
        validateIntradayData = json?.data || [];
        renderValidateIntraday();
        
        // Fetch diagnostics
        document.getElementById('diagnostics-content').style.display = 'none';
        document.getElementById('diagnostics-loading').style.display = 'block';
        document.getElementById('diagnostics-loading').innerHTML = '<i class="ri-loader-4-line ri-spin"></i> Fetching diagnostics...';
        try {
            const diagRes = await fetch('api/nse.php?type=diagnostics');
            const diagJson = await diagRes.json();
            if (diagJson && diagJson.total > 0) {
                renderDiagnostics(diagJson);
            } else {
                document.getElementById('diagnostics-loading').innerHTML = 'Diagnostics not available yet.';
            }
        } catch (e) {
            document.getElementById('diagnostics-loading').innerHTML = 'Failed to load diagnostics.';
        }
    } catch (err) {
        console.error('Validate intraday fetch failed', err);
        validateIntradayData = [];
        renderValidateIntraday();
    }
}

// ── News fetch & render ────────────────────────────────────────────────────
async function fetchNewsData() {
    const feed = document.getElementById('news-feed');
    if (feed) feed.innerHTML = '<div class="empty-state"><i class="ri-loader-4-line ri-spin"></i><div>Loading news…</div></div>';
    try {
        const res  = await fetch(API_NEWS);
        const json = await res.json();
        newsData = json?.data || [];
        if (ui.lastUpdated) ui.lastUpdated.textContent = 'Last 24 hours';
        renderNews();
    } catch (err) {
        console.error('News fetch failed', err);
        newsData = [];
        renderNews();
    }
}

function renderNews() {
    const feed = document.getElementById('news-feed');
    if (!feed) return;

    let data = newsData || [];

    // Sentiment / stock filter
    if (newsFilter === 'positive')  data = data.filter(n => n.sentiment === 'positive');
    else if (newsFilter === 'negative') data = data.filter(n => n.sentiment === 'negative');
    else if (newsFilter === 'stocks')   data = data.filter(n => n.symbol);

    // Search
    const term = (document.getElementById('news-search')?.value || '').toLowerCase().trim();
    if (term) data = data.filter(n =>
        (n.headline || '').toLowerCase().includes(term) ||
        (n.summary  || '').toLowerCase().includes(term) ||
        (n.symbol   || '').toLowerCase().includes(term)
    );

    // Update KPIs
    const all = newsData || [];
    const elTotal    = document.getElementById('kpi-news-total');
    const elPositive = document.getElementById('kpi-news-positive');
    const elNegative = document.getElementById('kpi-news-negative');
    const elStocks   = document.getElementById('kpi-news-stocks');
    if (elTotal)    elTotal.textContent    = all.length;
    if (elPositive) elPositive.textContent = all.filter(n => n.sentiment === 'positive').length;
    if (elNegative) elNegative.textContent = all.filter(n => n.sentiment === 'negative').length;
    if (elStocks)   elStocks.textContent   = all.filter(n => n.symbol).length;

    if (!data.length) {
        feed.innerHTML = '<div class="empty-state"><i class="ri-newspaper-line"></i><div>No news found.</div></div>';
        return;
    }

    feed.innerHTML = data.map(newsCardHTML).join('');
}

function newsCardHTML(n) {
    const sentCls = n.sentiment === 'positive' ? 'positive'
                  : n.sentiment === 'negative' ? 'negative' : 'neutral';
    const symTag  = n.symbol ? `<span class="news-symbol-tag">${n.symbol}</span>` : '';
    const time    = n.published_at ? `<span class="news-time">${fmtNewsTime(n.published_at)}</span>` : '';
    const text    = escHtml(n.summary || n.headline || '');
    return `<div class="news-card news-card-${sentCls}">
        <div class="news-body">${text}</div>
        <div class="news-meta">${symTag}${time}</div>
    </div>`;
}

function fmtNewsTime(dtStr) {
    const d = new Date(dtStr.replace(' ', 'T') + 'Z'); // stored as UTC
    if (isNaN(d)) return dtStr.slice(11, 16);
    const now = new Date();
    const diffMs = now - d;
    const diffM = Math.floor(diffMs / 60000);
    if (diffM < 1)   return 'Just now';
    if (diffM < 60)  return `${diffM}m ago`;
    if (diffM < 1440) return `${Math.floor(diffM / 60)}h ago`;
    return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

function escHtml(str) {
    return (str || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function renderDiagnostics(data) {
    document.getElementById('diagnostics-loading').style.display = 'none';
    document.getElementById('diagnostics-content').style.display = 'block';
    
    const t = data.total || 1;
    function makeBar(label, count, color) {
        const pct = (count / t * 100).toFixed(1);
        return `
        <div style="font-size:11px;display:flex;flex-direction:column;gap:2px">
            <div style="display:flex;justify-content:space-between;color:var(--smk-text-2)">
                <span>${label}</span>
                <span style="font-weight:600;color:var(--smk-text)">${count} (${pct}%)</span>
            </div>
            <div style="width:100%;height:6px;background:var(--smk-bg);border-radius:3px;overflow:hidden;border:1px solid var(--smk-border)">
                <div style="width:${pct}%;height:100%;background:${color};border-radius:3px"></div>
            </div>
        </div>`;
    }

    const cGreen = '#22c55e';
    const cRed = '#ef4444';

    const boHTML = `
        <div style="font-size:11px;color:var(--smk-text-3);margin-bottom:8px">Total Liquid Universe evaluated: <strong>${t} stocks</strong></div>
        ${makeBar('Failed C1 (Price Breakout)', data.bo_c1, cGreen)}
        ${makeBar('Failed Gap (+0.5% to +2.0%)', data.bo_gap, cGreen)}
        ${makeBar('Failed C3 (Market Breadth >1.2)', data.bo_c4, cGreen)}
        ${makeBar('Failed C2 (Stock Beats Sector)', data.bo_c3, cGreen)}
        ${makeBar('Failed C4 (Volume Surge >1.5x)', data.bo_c5, cGreen)}
        ${makeBar('Failed C6 (VWAP Confirmed)', data.bo_c7, cGreen)}
    `;

    const bdHTML = `
        <div style="font-size:11px;color:var(--smk-text-3);margin-bottom:8px">Total Liquid Universe evaluated: <strong>${t} stocks</strong></div>
        ${makeBar('Failed C3 (Market Breadth <1.2)', data.bd_c4, cRed)}
        ${makeBar('Failed C1 (Price Breakdown)', data.bd_c1, cRed)}
        ${makeBar('Failed C2 (Stock Lags Sector)', data.bd_c3, cRed)}
        ${makeBar('Failed Gap (-0.5% to -2.0%)', data.bd_gap, cRed)}
        ${makeBar('Failed C4 (Volume Surge >1.5x)', data.bd_c5, cRed)}
        ${makeBar('Failed C6 (VWAP Confirmed)', data.bd_c7, cRed)}
    `;

    document.getElementById('diag-bo-container').innerHTML = boHTML;
    document.getElementById('diag-bd-container').innerHTML = bdHTML;
}

function renderSwingDiagnostics(data) {
    document.getElementById('swing-diagnostics-loading').style.display = 'none';
    document.getElementById('swing-diagnostics-content').style.display = 'block';
    
    const t = data.total || 1;
    function makeBar(label, count, color) {
        const pct = (count / t * 100).toFixed(1);
        return `
        <div style="font-size:11px;display:flex;flex-direction:column;gap:2px">
            <div style="display:flex;justify-content:space-between;color:var(--smk-text-2)">
                <span>${label}</span>
                <span style="font-weight:600;color:var(--smk-text)">${count} (${pct}%)</span>
            </div>
            <div style="width:100%;height:6px;background:var(--smk-bg);border-radius:3px;overflow:hidden;border:1px solid var(--smk-border)">
                <div style="width:${pct}%;height:100%;background:${color};border-radius:3px"></div>
            </div>
        </div>`;
    }

    const cBlue = '#3b82f6';
    const cGray = '#64748b';

    const volHTML = `
        <div style="font-size:11px;color:var(--smk-text-3);margin-bottom:8px">Total High-Quality Universe evaluated: <strong>${t} stocks</strong></div>
        ${makeBar('Failed C2 (Volume Surge ≥ 1.5x)', data.c2, cBlue)}
        ${makeBar('Failed C4 (Volume Trend ≥ 4 Days)', data.c4, cBlue)}
        ${makeBar('Failed C1 (Delivery Surge ≥ 2.0x)', data.c1, cBlue)}
        ${makeBar('Failed C3 (Delivery Trend ≥ 4 Days)', data.c3, cBlue)}
        ${makeBar('Failed C6 (Delivery Quality Ratio ≥ 1.0)', data.c6, cBlue)}
        ${makeBar('Failed C9 (Free Float Traded)', data.c9, cBlue)}
    `;

    const priceHTML = `
        <div style="font-size:11px;color:var(--smk-text-3);margin-bottom:8px">Total High-Quality Universe evaluated: <strong>${t} stocks</strong></div>
        ${makeBar('Failed C5 (Price Consolidation ±4%)', data.c5, cGray)}
        ${makeBar('Failed C7 (ATR Range Compression)', data.c7, cGray)}
        ${makeBar('Failed C8 (SMA20 Trend Confirmed)', data.c8, cGray)}
    `;

    document.getElementById('diag-swing-vol-container').innerHTML = volHTML;
    document.getElementById('diag-swing-price-container').innerHTML = priceHTML;
}

function setValidateLoading(sub) {
    const rowsId  = `validate-${sub}-rows`;
    const bodyId  = `validate-${sub}-body`;
    const cols    = sub === 'swing' ? 21 : 22;
    const spinner = `<div class="empty-state"><i class="ri-loader-4-line ri-spin"></i><div>Loading…</div></div>`;
    document.getElementById(rowsId) && (document.getElementById(rowsId).innerHTML = spinner);
    document.getElementById(bodyId) && (document.getElementById(bodyId).innerHTML =
        `<tr><td colspan="${cols}" class="empty-state"><i class="ri-loader-4-line ri-spin"></i><div>Loading…</div></td></tr>`);
}

// ── Validate Render: Swing ─────────────────────────────────────────────────
function renderValidateSwing() {
    const data   = validateSwingData || [];
    const rowsEl = document.getElementById('validate-swing-rows');
    const bodyEl = document.getElementById('validate-swing-body');

    if (!data.length) {
        const empty = `<div class="empty-state"><i class="ri-inbox-line"></i>No swing data available.</div>`;
        if (rowsEl) rowsEl.innerHTML = empty;
        if (bodyEl) bodyEl.innerHTML = `<tr><td colspan="21">${empty}</td></tr>`;
        return;
    }
    if (rowsEl) rowsEl.innerHTML  = data.map(r => validateSwingMobileRow(r)).join('');
    if (bodyEl) bodyEl.innerHTML  = data.map(r => validateSwingTableRow(r)).join('');
}

function validateSwingMobileRow(r) {
    const allPass = r.c1_del_pass == 1 && r.c2_vol_pass == 1 && r.c3_del_days_pass == 1 && r.c4_vol_days_pass == 1;
    const del = parseFloat(r.del_ratio) || 0;
    const vol = parseFloat(r.vol_ratio) || 0;
    return `<div class="stock-row ${allPass ? 'cat-buy' : ''}">
        <div class="stock-row-header">
            <div class="stock-row-left" style="flex:1;min-width:0">
                <div class="stock-row-symbol">${r.symbol} <span style="font-size:10px;font-weight:400;color:var(--smk-text-3)">${r.index_label || ''}</span></div>
            </div>
            <div class="stock-row-right" style="flex-shrink:0">
                ${actionBadge(r.signal_class, allPass ? 'active' : 'neutral')}
            </div>
        </div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
            ${passBadge(r.c1_del_pass, 'C1 Del≥2x')}
            ${passBadge(r.c2_vol_pass, 'C2 Vol≥1.5x')}
            ${passBadge(r.c3_del_days_pass, 'C3 Del Days')}
            ${passBadge(r.c4_vol_days_pass, 'C4 Vol Days')}
        </div>
        <div style="font-size:10px;color:var(--smk-text-3);">
            Del: 5D ${fmtVol(r.avg_del_5)} / 30D ${fmtVol(r.avg_del_30)} = <strong>${del.toFixed(2)}x</strong>
            &nbsp;·&nbsp;
            Vol: 5D ${fmtVol(r.avg_vol_5)} / 30D ${fmtVol(r.avg_vol_30)} = <strong>${vol.toFixed(2)}x</strong>
            <br>
            <span style="color:var(--smk-blue);font-weight:600">Entry: ${r.entry_price || '—'}</span> &nbsp;
            <span style="color:var(--smk-red);font-weight:600">SL: ${r.stop_loss || '—'}</span> &nbsp;
            <span style="color:var(--smk-green);font-weight:600">Target: ${r.target_price || '—'}</span>
        </div>
    </div>`;
}

function validateSwingTableRow(r) {
    const sc  = r.signal_class || 'NONE';
    const del = parseFloat(r.del_ratio) || 0;
    const vol = parseFloat(r.vol_ratio) || 0;
    const delBg = del >= 2.0 ? 'color:#15803d;font-weight:700' : del >= 1.5 ? 'color:var(--smk-orange);font-weight:600' : 'color:var(--smk-red)';
    const volBg = vol >= 1.5 ? 'color:#15803d;font-weight:700' : vol >= 1.0 ? 'color:var(--smk-orange);font-weight:600' : 'color:var(--smk-red)';
    return `<tr>
        <td><span class="symbol-bold">${r.symbol}</span></td>
        <td style="color:var(--smk-text-2)">${r.index_label || '—'}</td>
        <td>${actionBadge(sc, r.signal_active == 1 ? 'active' : 'neutral')}</td>
        <td style="text-align:center">${r.signal_active == 1 ? '<span style="color:var(--smk-green);font-weight:700">✓ Yes</span>' : '<span style="color:var(--smk-text-3)">—</span>'}</td>
        <td style="text-align:center">${r.signal_age > 0 ? r.signal_age + 'd' : '—'}</td>
        <!-- Delivery block -->
        <td style="background:#f9fefb;border-left:2px solid #bbf7d0">${fmtVol(r.avg_del_5)}</td>
        <td style="background:#f9fefb;color:var(--smk-text-3)">${fmtVol(r.avg_del_30)}</td>
        <td style="background:#f9fefb;${delBg}">${del.toFixed(2)}x</td>
        <td style="background:#f9fefb;text-align:center">${passBadge(r.c1_del_pass, '')}</td>
        <td style="background:#f9fefb;text-align:center">${r.del_days_above_5 ?? '—'}/5</td>
        <td style="background:#f9fefb;text-align:center;border-right:2px solid #bbf7d0">${passBadge(r.c3_del_days_pass, '')}</td>
        <!-- Volume block -->
        <td style="background:#f0f7ff;border-left:2px solid #bfdbfe">${fmtVol(r.avg_vol_5)}</td>
        <td style="background:#f0f7ff;color:var(--smk-text-3)">${fmtVol(r.avg_vol_30)}</td>
        <td style="background:#f0f7ff;${volBg}">${vol.toFixed(2)}x</td>
        <td style="background:#f0f7ff;text-align:center">${passBadge(r.c2_vol_pass, '')}</td>
        <td style="background:#f0f7ff;text-align:center">${r.vol_days_above_5 ?? '—'}/5</td>
        <td style="background:#f0f7ff;text-align:center;border-right:2px solid #bfdbfe">${passBadge(r.c4_vol_days_pass, '')}</td>
        <!-- Context -->
        <td style="text-align:center;color:var(--smk-text-2)">${r.close_position != null ? parseFloat(r.close_position).toFixed(2) : '—'}</td>
        <td style="color:var(--smk-blue);font-weight:600">${r.entry_price ? parseFloat(r.entry_price).toFixed(2) : '—'}</td>
        <td style="color:var(--smk-red);font-weight:600">${r.stop_loss ? parseFloat(r.stop_loss).toFixed(2) : '—'}</td>
        <td style="color:var(--smk-green);font-weight:600">${r.target_price ? parseFloat(r.target_price).toFixed(2) : '—'}</td>
    </tr>`;
}

// ── Validate Render: Intraday ──────────────────────────────────────────────
function renderValidateIntraday() {
    const raw    = validateIntradayData || [];
    const data   = firstCandleFilter(raw);
    const rowsEl = document.getElementById('validate-intraday-rows');
    const bodyEl = document.getElementById('validate-intraday-body');

    if (!data.length) {
        const empty = `<div class="empty-state"><i class="ri-inbox-line"></i>No intraday signals today.</div>`;
        if (rowsEl) rowsEl.innerHTML = empty;
        if (bodyEl) bodyEl.innerHTML = `<tr><td colspan="20">${empty}</td></tr>`;
        return;
    }
    if (rowsEl) rowsEl.innerHTML = data.map(r => validateIntradayMobileRow(r)).join('');
    if (bodyEl) bodyEl.innerHTML = data.map(r => validateIntradayTableRow(r)).join('');
}

function validateIntradayMobileRow(r) {
    const time = r.signal_dt ? r.signal_dt.slice(11, 16) : '';
    const pct  = parseFloat(r.pct_from_open) || 0;
    const isBreakout = r.signal_type === 'breakout';
    return `<div class="stock-row ${isBreakout ? 'cat-intraday-breakout' : 'cat-intraday-breakdown'}">
        <div class="stock-row-header">
            <div class="stock-row-left" style="flex:1;min-width:0">
                <div class="stock-row-symbol">${r.symbol} <span style="font-size:10px;font-weight:400;color:var(--smk-text-3)">${time}</span></div>
            </div>
            <div class="stock-row-right" style="flex-shrink:0">
                ${intradayBadgeHTML(r.signal_type)}
            </div>
        </div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
            ${passBadge(r.c1_orl_pass,       'C1 Price Break')}
            ${passBadge(r.c3_relative_pass,   'C2 Relative')}
            ${passBadge(r.c4_adv_dec_pass,    'C3 A/D')}
            ${passBadge(r.c5_vol_pass,        'C4 Volume')}
            ${passBadge(r.c6_momentum_pass,   'C5 Not Extended')}
            ${passBadge(r.c7_vwap_pass,       'C6 VWAP')}
        </div>
        <div style="font-size:10px;color:var(--smk-text-3);">
            Stock ${(pct >= 0 ? '+' : '') + pct.toFixed(2)}% · Sector ${parseFloat(r.sector_pct_from_open || 0).toFixed(2)}% · Vol ${parseFloat(r.volume_ratio).toFixed(1)}x
            <br>
            <span style="color:var(--smk-blue);font-weight:600">Entry: ${r.entry_price || '—'}</span> &nbsp;
            <span style="color:var(--smk-red);font-weight:600">SL: ${r.stop_loss || '—'}</span> &nbsp;
            <span style="color:var(--smk-green);font-weight:600">Target: ${r.target_price || '—'}</span>
        </div>
    </div>`;
}

function validateIntradayTableRow(r) {
    const time  = r.signal_dt ? r.signal_dt.slice(11, 16) : '';
    const pct   = parseFloat(r.pct_from_open) || 0;
    const isBreakout = r.signal_type === 'breakout';
    const orl   = isBreakout ? parseFloat(r.opening_range_high) : parseFloat(r.opening_range_low);
    return `<tr>
        <td><span class="symbol-bold">${r.symbol}</span></td>
        <td style="font-size:11px">${time}</td>
        <td>${intradayBadgeHTML(r.signal_type)}</td>
        <td style="font-weight:600">${r.ltp ? parseFloat(r.ltp).toFixed(2) : parseFloat(r.close_price).toFixed(2)}</td>
        <td>${parseFloat(r.open_price).toFixed(2)}</td>
        <td style="font-weight:600">${isNaN(orl) ? '—' : orl.toFixed(2)}</td>
        <td style="text-align:center">${passBadge(r.c1_orl_pass, '')}</td>
        <td class="${pct < 0 ? 'trend-down' : 'trend-up'}" style="font-weight:600">${(pct >= 0 ? '+' : '') + pct.toFixed(2)}%</td>
        <td style="color:var(--smk-text-2)">${r.sector_pct_from_open != null ? parseFloat(r.sector_pct_from_open).toFixed(2) + '%' : '—'}</td>
        <td style="text-align:center">${passBadge(r.c3_relative_pass, '')}</td>
        <td>${parseFloat(r.adv_dec_ratio).toFixed(2)}</td>
        <td style="text-align:center">${passBadge(r.c4_adv_dec_pass, '')}</td>
        <td>${parseFloat(r.volume_ratio).toFixed(2)}x</td>
        <td style="text-align:center">${passBadge(r.c5_vol_pass, '')}</td>
        <td style="text-align:center">${passBadge(r.c6_momentum_pass, '')}</td>
        <td style="color:var(--smk-text-2)">${fmtVol(r.volume)}</td>
        <td style="color:var(--smk-text-2)">${fmtVol(r.avg_volume_20)}</td>
        <td style="color:var(--smk-text-2)">${r.vwap ? parseFloat(r.vwap).toFixed(2) : '—'}</td>
        <td style="text-align:center">${passBadge(r.c7_vwap_pass, '')}</td>
        <td style="color:var(--smk-blue);font-weight:600">${r.entry_price ? parseFloat(r.entry_price).toFixed(2) : '—'}</td>
        <td style="color:var(--smk-red);font-weight:600">${r.stop_loss ? parseFloat(r.stop_loss).toFixed(2) : '—'}</td>
        <td style="color:var(--smk-green);font-weight:600">${r.target_price ? parseFloat(r.target_price).toFixed(2) : '—'}</td>
    </tr>`;
}

// ── Pass/Fail Badge ────────────────────────────────────────────────────────
function passBadge(val, label) {
    const pass = parseInt(val) === 1;
    const icon = pass ? '✓' : '✗';
    const style = pass
        ? 'background:#dcfce7;color:#15803d;border:1px solid #86efac'
        : 'background:#fee2e2;color:#b91c1c;border:1px solid #fca5a5';
    const text = label ? `${icon} ${label}` : icon;
    return `<span style="display:inline-block;padding:1px 6px;border-radius:4px;font-size:11px;font-weight:600;${style}">${text}</span>`;
}

function animateCount(el, from, to, dur) {
    if (!el) return;
    let start = null;
    const tick = ts => {
        if (!start) start = ts;
        const p = Math.min((ts - start) / dur, 1);
        el.textContent = Math.floor(p * (to - from) + from);
        if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
}

// ── Scanner ────────────────────────────────────────────────────────────────
function initScannerSubToggle() {
    document.addEventListener('click', e => {
        const btn = e.target.closest('[data-scanner-panel]');
        if (!btn) return;
        const panelId = btn.getAttribute('data-scanner-panel');
        scannerSubView = panelId === 'scanner-swing' ? 'swing' : 'intraday';

        document.querySelectorAll('[data-scanner-panel]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        document.querySelectorAll('.scanner-panel').forEach(p => p.style.display = 'none');
        document.getElementById(panelId)?.style.removeProperty('display');

        // Swap preset chip rows
        document.getElementById('scanner-presets-intraday').style.display = scannerSubView === 'intraday' ? '' : 'none';
        document.getElementById('scanner-presets-swing').style.display    = scannerSubView === 'swing'    ? '' : 'none';
        // Reset preset to 'all' when switching tab
        scannerActivePreset = 'all';
        document.querySelectorAll('[data-scanner-preset]').forEach(b => b.classList.toggle('active', b.getAttribute('data-scanner-preset') === 'all'));

        // Close filter panel when switching sub-view
        const fp = document.getElementById('scanner-filter-panel');
        if (fp) fp.style.display = 'none';

        updateScannerCsvLink();
        populateScannerSectorDropdown();
        if (scannerSubView === 'intraday') {
            if (scannerIntradayData === null) fetchScannerIntraday();
            else renderScannerIntraday();
        } else {
            if (scannerSwingData === null) fetchScannerSwing();
            else renderScannerSwing();
        }
        renderColDropdown();
    });

    // Preset chip clicks
    document.addEventListener('click', e => {
        const btn = e.target.closest('[data-scanner-preset]');
        if (!btn) return;
        scannerActivePreset = btn.getAttribute('data-scanner-preset');
        // Update active chip — only within the visible preset row
        const presetRow = scannerSubView === 'swing'
            ? document.getElementById('scanner-presets-swing')
            : document.getElementById('scanner-presets-intraday');
        presetRow?.querySelectorAll('[data-scanner-preset]').forEach(b =>
            b.classList.toggle('active', b === btn)
        );
        renderScanner();
    });
}

function initScannerSorting() {
    document.addEventListener('click', e => {
        const th = e.target.closest('th[data-scanner-sort]');
        if (!th) return;
        const col = th.getAttribute('data-scanner-sort');
        scannerSortAsc = scannerSortCol === col ? !scannerSortAsc : false;
        scannerSortCol = col;
        // Reset all scanner sort icons
        document.querySelectorAll('th[data-scanner-sort] i').forEach(i => {
            i.className = 'ri-arrow-up-down-line'; i.style.opacity = '0.4';
        });
        const icon = th.querySelector('i');
        if (icon) { icon.className = scannerSortAsc ? 'ri-arrow-up-line' : 'ri-arrow-down-line'; icon.style.opacity = '1'; }
        renderScanner();
    });
}

function updateScannerCsvLink() {
    const link = document.getElementById('scanner-csv-link');
    if (!link) return;
    const type = scannerSubView === 'swing' ? 'scanner_swing' : 'scanner_intraday';
    link.href = `${API_BASE}?type=${type}&format=csv`;
    link.setAttribute('download', `smk_${type}.csv`);
}

async function fetchScannerIntraday() {
    setScannerLoading('intraday');
    try {
        const res  = await fetch(API_SCAN_INTRADAY);
        const json = await res.json();
        scannerIntradayData = json?.data || [];
        populateScannerSectorDropdown();
        renderScannerIntraday();
    } catch (err) {
        console.error('Scanner intraday fetch failed', err);
        scannerIntradayData = [];
        renderScannerIntraday();
    }
}

async function fetchScannerSwing() {
    setScannerLoading('swing');
    try {
        const res  = await fetch(API_SCAN_SWING);
        const json = await res.json();
        scannerSwingData = json?.data || [];
        populateScannerSectorDropdown();
        renderScannerSwing();
    } catch (err) {
        console.error('Scanner swing fetch failed', err);
        scannerSwingData = [];
        renderScannerSwing();
    }
}

function setScannerLoading(sub) {
    const rowsId = `scanner-${sub}-rows`;
    const bodyId = `scanner-${sub}-body`;
    const cols   = sub === 'swing' ? 9 : 10;
    const spin   = `<div class="empty-state"><i class="ri-loader-4-line ri-spin"></i><div>Loading…</div></div>`;
    document.getElementById(rowsId) && (document.getElementById(rowsId).innerHTML = spin);
    document.getElementById(bodyId) && (document.getElementById(bodyId).innerHTML =
        `<tr><td colspan="${cols}" class="empty-state"><i class="ri-loader-4-line ri-spin"></i><div>Loading…</div></td></tr>`);
}

function renderScanner() {
    if (scannerSubView === 'intraday') renderScannerIntraday();
    else renderScannerSwing();
}

function applyScannerFilters(data, tab) {
    const term = (document.getElementById('scanner-search')?.value || '').toUpperCase().trim();
    if (term) data = data.filter(d => (d.symbol || '').toUpperCase().includes(term));
    if (scannerIndexFilter === 'N500')       data = data.filter(d => d.index_label !== '');
    else if (scannerIndexFilter === 'OTHER') data = data.filter(d => d.index_label === '');
    else if (scannerIndexFilter !== 'all')   data = data.filter(d => d.index_label === scannerIndexFilter);
    if (scannerSectorFilter !== 'all') data = data.filter(d => d.sector === scannerSectorFilter);

    // ── Preset filters (one-click) ──────────────────────────────────────────
    const preset = scannerActivePreset;
    if (preset && preset !== 'all') {
        if (scannerSubView === 'intraday' || (tab || scannerSubView) === 'intraday') {
            if (preset === 'breakouts')  data = data.filter(r => r.bo_c1 == 1);
            if (preset === 'breakdowns') data = data.filter(r => r.bd_c1 == 1);
            if (preset === 'highvol')    data = data.filter(r => parseFloat(r.volume_ratio) >= 2.0);
            if (preset === 'withsignal') data = data.filter(r => r.signal_fired && r.signal_fired !== '');
        } else {
            if (preset === 'active')      data = data.filter(r => r.signal_active == 1);
            if (preset === 'freshbuy')    data = data.filter(r => ['FRESH_BUY','ACTIVE_BUY'].includes(r.signal_class));
            if (preset === 'distribute')  data = data.filter(r => ['FRESH_DISTRIBUTE','ACTIVE_DISTRIBUTE'].includes(r.signal_class));
            if (preset === 'watch')       data = data.filter(r => r.signal_class === 'WATCH');
            if (preset === 'strong')      data = data.filter(r => parseFloat(r.del_ratio) >= 2.0 && parseFloat(r.vol_ratio) >= 1.5);
            if (preset === 'consolidating') data = data.filter(r => { const c = parseFloat(r.pct_change_5d); return !isNaN(c) && Math.abs(c) <= 3; });
        }
    }

    // Column-level filters — use explicit tab param, not global scannerSubView
    const isIntraday = (tab || scannerSubView) === 'intraday';
    const colDefs  = isIntraday ? SCANNER_INTRA_COLS    : SCANNER_SWING_COLS;
    const colFilt  = isIntraday ? scannerIntraFilters   : scannerSwingFilters;
    colDefs.forEach(col => {
        const f = colFilt[col.key];
        if (!f) return;
        if (col.type === 'num') {
            const fk = _colDataKey(col);
            const minVal = parseFloat(f.min);
            const maxVal = parseFloat(f.max);
            if (!isNaN(minVal)) data = data.filter(r => { const v = parseFloat(r[fk]); return !isNaN(v) && v >= minVal; });
            if (!isNaN(maxVal)) data = data.filter(r => { const v = parseFloat(r[fk]); return !isNaN(v) && v <= maxVal; });
        } else if (col.type === 'sel') {
            if (!f.val) return;
            if (col.key === 'c1') {
                if (f.val === 'breakout')  data = data.filter(r => r.bo_c1 == 1);
                if (f.val === 'breakdown') data = data.filter(r => r.bd_c1 == 1);
                if (f.val === 'none')      data = data.filter(r => r.bo_c1 != 1 && r.bd_c1 != 1);
            } else {
                const fk = col.key === 'signal' ? 'signal_class' : col.key;
                data = data.filter(r => (r[fk] || '') === f.val);
            }
        } else if (col.type === 'data-sel') {
            if (f.val) data = data.filter(r => (r[col.key] || '') === f.val);
        }
    });
    return data;
}

function sortScanner(data) {
    if (!scannerSortCol) return data;
    return [...data].sort((a, b) => {
        const av = isNaN(a[scannerSortCol]) ? (a[scannerSortCol] || '') : parseFloat(a[scannerSortCol]);
        const bv = isNaN(b[scannerSortCol]) ? (b[scannerSortCol] || '') : parseFloat(b[scannerSortCol]);
        if (av < bv) return scannerSortAsc ? -1 : 1;
        if (av > bv) return scannerSortAsc ? 1 : -1;
        return 0;
    });
}

function populateScannerSectorDropdown() {
    const el = document.getElementById('scanner-sector-filter');
    if (!el) return;
    const source = scannerSubView === 'swing' ? (scannerSwingData || []) : (scannerIntradayData || []);
    const sectors = [...new Set(source.map(d => d.sector).filter(Boolean))].sort();
    const current = scannerSectorFilter;
    el.innerHTML = '<option value="all">All Sectors</option>' +
        sectors.map(s => `<option value="${s}"${s === current ? ' selected' : ''}>${s}</option>`).join('');
}

function renderScannerIntraday() {
    let data = applyScannerFilters(scannerIntradayData || [], 'intraday');
    data = sortScanner(data);

    const rowsEl = document.getElementById('scanner-intraday-rows');
    const bodyEl = document.getElementById('scanner-intraday-body');
    const empty  = `<div class="empty-state"><i class="ri-equalizer-2-line"></i>No data yet. Market opens at 09:20 AM.</div>`;

    if (!data.length) {
        if (rowsEl) rowsEl.innerHTML = empty;
        if (bodyEl) bodyEl.innerHTML = `<tr><td colspan="15">${empty}</td></tr>`;
        updateResultsCount(0, scannerIntradayData?.length);
    } else {
        if (rowsEl) rowsEl.innerHTML = data.map(r => scannerIntradayMobileRow(r)).join('');
        if (bodyEl) bodyEl.innerHTML = data.map(r => scannerIntradayTableRow(r)).join('');
        updateResultsCount(data.length, scannerIntradayData?.length);
        applyColVis();
    }
    renderFilterPanel();
    renderFilterChips();
    _updateFilterBadge();
}

function renderScannerSwing() {
    let data = applyScannerFilters(scannerSwingData || [], 'swing');
    data = sortScanner(data);

    const rowsEl = document.getElementById('scanner-swing-rows');
    const bodyEl = document.getElementById('scanner-swing-body');
    const empty  = `<div class="empty-state"><i class="ri-radar-line"></i>No swing data available.</div>`;

    if (!data.length) {
        if (rowsEl) rowsEl.innerHTML = empty;
        if (bodyEl) bodyEl.innerHTML = `<tr><td colspan="19">${empty}</td></tr>`;
        updateResultsCount(0, scannerSwingData?.length);
    } else {
        if (rowsEl) rowsEl.innerHTML = data.map(r => scannerSwingMobileRow(r)).join('');
        if (bodyEl) bodyEl.innerHTML = data.map(r => scannerSwingTableRow(r)).join('');
        updateResultsCount(data.length, scannerSwingData?.length);
        applyColVis();
    }
    renderFilterPanel();
    renderFilterChips();
    _updateFilterBadge();
}

function updateResultsCount(shown, total) {
    const el = document.getElementById('scanner-results-count');
    if (!el) return;
    if (total == null || shown === total) {
        el.textContent = `${shown.toLocaleString()} stocks`;
    } else {
        el.textContent = `Showing ${shown.toLocaleString()} of ${total.toLocaleString()} stocks`;
    }
}

function scannerIntradayMobileRow(r) {
    const gap     = parseFloat(r.gap_pct)       || 0;
    const pct     = parseFloat(r.pct_from_open) || 0;
    const volR    = parseFloat(r.volume_ratio)  || 0;
    const close   = parseFloat(r.close_price)   || 0;
    const vwap    = parseFloat(r.vwap)          || 0;
    const gapCls  = gap >= 0 ? 'trend-up' : 'trend-down';
    const pctCls  = pct >= 0 ? 'trend-up' : 'trend-down';
    const vwapCls = close > 0 && vwap > 0 ? (close > vwap ? 'trend-up' : 'trend-down') : '';
    const c1Txt   = r.bo_c1 == 1 ? '↑BreakOut' : r.bd_c1 == 1 ? '↓BreakDown' : '—';
    const c1Style = r.bo_c1 == 1 ? 'color:var(--smk-green);font-weight:700'
                  : r.bd_c1 == 1 ? 'color:var(--smk-red);font-weight:700' : 'color:var(--smk-text-3)';
    const sig = r.signal_fired ? intradayBadgeHTML(r.signal_fired) : '';
    return `<div class="stock-row">
        <div class="stock-row-header">
            <div class="stock-row-left">
                <div class="stock-row-symbol">${r.symbol} ${indexChipSubtleHTML(r.index_label)}</div>
                <div class="stock-row-sub" style="font-size:11px;color:var(--smk-text-3)">${r.sector || '—'}</div>
            </div>
            <div class="stock-row-right">${sig}</div>
        </div>
        <div class="trade-plan-grid" style="grid-template-columns:repeat(4,1fr)">
            <div class="trade-metric"><span class="lbl">Gap%</span><span class="val ${gapCls}">${(gap>=0?'+':'')+gap.toFixed(2)}%</span></div>
            <div class="trade-metric"><span class="lbl">%Open</span><span class="val ${pctCls}">${(pct>=0?'+':'')+pct.toFixed(2)}%</span></div>
            <div class="trade-metric"><span class="lbl">VWAP</span><span class="val ${vwapCls}">${vwap > 0 ? vwap.toFixed(2) : '—'}</span></div>
            <div class="trade-metric"><span class="lbl">Vol</span><span class="val ${volR >= 1.5 ? 'trend-up' : ''}">${volR.toFixed(2)}x</span></div>
        </div>
        <div class="trade-plan-grid" style="grid-template-columns:repeat(3,1fr);margin-top:4px">
            <div class="trade-metric"><span class="lbl">ORL</span><span class="val">${parseFloat(r.orl) > 0 ? parseFloat(r.orl).toFixed(2) : '—'}</span></div>
            <div class="trade-metric"><span class="lbl">Close</span><span class="val">${close > 0 ? close.toFixed(2) : '—'}</span></div>
            <div class="trade-metric"><span class="lbl">C1</span><span class="val" style="${c1Style}">${c1Txt}</span></div>
        </div>
    </div>`;
}

function scannerIntradayTableRow(r) {
    const gap  = parseFloat(r.gap_pct)       || 0;
    const pct  = parseFloat(r.pct_from_open) || 0;
    const volR = parseFloat(r.volume_ratio)  || 0;
    const fmtP = v => { const n = parseFloat(v); return n > 0 ? n.toLocaleString('en-IN', {maximumFractionDigits:2}) : '—'; };
    const fmtV = v => { const n = parseFloat(v); return n > 0 ? (n >= 1e7 ? (n/1e7).toFixed(2)+'Cr' : n >= 1e5 ? (n/1e5).toFixed(1)+'L' : n.toFixed(0)) : '—'; };
    const c1   = r.bo_c1 == 1 ? `<span style="color:var(--smk-green);font-weight:700">↑ Out</span>`
               : r.bd_c1 == 1 ? `<span style="color:var(--smk-red);font-weight:700">↓ Down</span>`
               : `<span style="color:var(--smk-text-3)">—</span>`;
    const vwap = parseFloat(r.vwap) > 0 ? parseFloat(r.vwap).toFixed(2) : '—';
    const vwapCls = r.close_price && r.vwap
        ? (parseFloat(r.close_price) > parseFloat(r.vwap) ? 'trend-up' : 'trend-down') : '';
    const sig  = r.signal_fired ? intradayBadgeHTML(r.signal_fired) : '';
    return `<tr>
        <td><span class="symbol-bold">${r.symbol}</span> ${indexChipHTML(r.index_label)}</td>
        <td class="scanner-col-sector" style="color:var(--smk-text-2)">${r.sector || '—'}</td>
        <td class="scanner-col-gap_pct ${gap >= 0 ? 'trend-up' : 'trend-down'}" style="font-weight:600">${(gap>=0?'+':'')+gap.toFixed(2)}%</td>
        <td class="scanner-col-prev_close" style="color:var(--smk-text-2)">${fmtP(r.prev_close)}</td>
        <td class="scanner-col-open_price" style="color:var(--smk-text-2)">${fmtP(r.open_price)}</td>
        <td class="scanner-col-orl" style="color:var(--smk-text-3)">${fmtP(r.orl)}</td>
        <td class="scanner-col-orh" style="color:var(--smk-text-3)">${fmtP(r.orh)}</td>
        <td class="scanner-col-close_price" style="font-weight:600">${fmtP(r.close_price)}</td>
        <td class="scanner-col-vwap ${vwapCls}" style="font-weight:600">${vwap}</td>
        <td class="scanner-col-pct_from_open ${pct >= 0 ? 'trend-up' : 'trend-down'}" style="font-weight:600">${(pct>=0?'+':'')+pct.toFixed(2)}%</td>
        <td class="scanner-col-volume" style="color:var(--smk-text-2)">${fmtV(r.volume)}</td>
        <td class="scanner-col-avg_volume" style="color:var(--smk-text-3)">${fmtV(r.avg_volume)}</td>
        <td class="scanner-col-volume_ratio ${volR >= 1.5 ? 'trend-up' : ''}" style="font-weight:600">${volR.toFixed(2)}x</td>
        <td class="scanner-col-c1">${c1}</td>
        <td class="scanner-col-signal_fired">${sig}</td>
    </tr>`;
}

function scannerSwingMobileRow(r) {
    const del    = parseFloat(r.del_ratio)     || 0;
    const vol    = parseFloat(r.vol_ratio)     || 0;
    const delPct = parseFloat(r.del_pct_ratio) || 0;
    const chg5d  = parseFloat(r.pct_change_5d);
    const delCls = del >= 2.0 ? 'trend-up' : del >= 1.5 ? '' : 'trend-down';
    const volCls = vol >= 1.5 ? 'trend-up' : vol >= 1.0 ? '' : 'trend-down';
    const chgTxt = isNaN(chg5d) ? '—' : `${chg5d >= 0 ? '+' : ''}${chg5d.toFixed(2)}%`;
    const chgCls = isNaN(chg5d) ? '' : (Math.abs(chg5d) < 3 ? 'trend-up' : 'trend-down');
    return `<div class="stock-row">
        <div class="stock-row-header">
            <div class="stock-row-left">
                <div class="stock-row-symbol">${r.symbol} ${indexChipSubtleHTML(r.index_label)}</div>
                <div class="stock-row-sub" style="font-size:11px;color:var(--smk-text-3)">${r.sector || '—'}</div>
            </div>
            <div class="stock-row-right">${actionBadge(r.signal_class, r.signal_active == 1 ? 'active' : 'neutral')}</div>
        </div>
        <div class="trade-plan-grid" style="grid-template-columns:repeat(4,1fr)">
            <div class="trade-metric"><span class="lbl">Del</span><span class="val ${delCls}">${del.toFixed(2)}x</span></div>
            <div class="trade-metric"><span class="lbl">Vol</span><span class="val ${volCls}">${vol.toFixed(2)}x</span></div>
            <div class="trade-metric"><span class="lbl">Del Days</span><span class="val">${r.del_days_above_5 ?? '—'}</span></div>
            <div class="trade-metric"><span class="lbl">Vol Days</span><span class="val">${r.vol_days_above_5 ?? '—'}</span></div>
        </div>
        <div class="trade-plan-grid" style="grid-template-columns:repeat(3,1fr);margin-top:4px">
            <div class="trade-metric"><span class="lbl">Del%</span><span class="val ${delPct >= 1.0 ? 'trend-up' : ''}">${delPct > 0 ? delPct.toFixed(2)+'x' : '—'}</span></div>
            <div class="trade-metric"><span class="lbl">5D Chg</span><span class="val ${chgCls}">${chgTxt}</span></div>
            <div class="trade-metric"><span class="lbl">SMA Slp</span><span class="val">${isNaN(parseFloat(r.sma_20_slope_pct)) ? '—' : parseFloat(r.sma_20_slope_pct).toFixed(2)+'%'}</span></div>
        </div>
    </div>`;
}

function scannerSwingTableRow(r) {
    const del     = parseFloat(r.del_ratio)      || 0;
    const vol     = parseFloat(r.vol_ratio)      || 0;
    const pos     = parseFloat(r.close_position) || 0;
    const delPct  = parseFloat(r.del_pct_ratio)  || 0;
    const chg5d   = parseFloat(r.pct_change_5d);
    const atrR    = parseFloat(r.atr_ratio)      || 0;
    const smaSlp  = parseFloat(r.sma_20_slope_pct);
    const floatD  = parseFloat(r.float_del_pct)  || 0;
    const fmtQ    = v => { const n = parseFloat(v); return n > 0 ? (n >= 1e7 ? (n/1e7).toFixed(2)+'Cr' : n >= 1e5 ? (n/1e5).toFixed(1)+'L' : n.toFixed(0)) : '—'; };
    const delStyle = del >= 2.0 ? 'color:#15803d;font-weight:700' : del >= 1.5 ? 'color:var(--smk-orange);font-weight:600' : 'color:var(--smk-text-2)';
    const volStyle = vol >= 1.5 ? 'color:#15803d;font-weight:700' : vol >= 1.0 ? 'color:var(--smk-orange);font-weight:600' : 'color:var(--smk-text-2)';
    const ltp      = parseFloat(r.ltp) > 0 ? `₹${parseFloat(r.ltp).toLocaleString('en-IN', {minimumFractionDigits:2,maximumFractionDigits:2})}` : '—';
    const chgTxt   = isNaN(chg5d) ? '—' : `${chg5d >= 0 ? '+' : ''}${chg5d.toFixed(2)}%`;
    const chgCls   = isNaN(chg5d) ? '' : (Math.abs(chg5d) < 3 ? 'trend-up' : 'trend-down');  // tight = good
    const slpTxt   = isNaN(smaSlp) ? '—' : `${smaSlp >= 0 ? '+' : ''}${smaSlp.toFixed(2)}%`;
    const slpCls   = isNaN(smaSlp) ? '' : (smaSlp >= -5 ? 'trend-up' : 'trend-down');
    const floatTxt = floatD > 0 ? floatD.toFixed(4)+'%' : '—';
    const floatCls = floatD >= 0.15 ? 'trend-up' : '';
    return `<tr>
        <td><span class="symbol-bold">${r.symbol}</span> ${indexChipHTML(r.index_label)}</td>
        <td class="scanner-col-sector" style="color:var(--smk-text-2)">${r.sector || '—'}</td>
        <td class="scanner-col-avg_del_5" style="color:var(--smk-text-3)">${fmtQ(r.avg_del_5)}</td>
        <td class="scanner-col-avg_del_30" style="color:var(--smk-text-3)">${fmtQ(r.avg_del_30)}</td>
        <td class="scanner-col-avg_vol_5" style="color:var(--smk-text-3)">${fmtQ(r.avg_vol_5)}</td>
        <td class="scanner-col-avg_vol_30" style="color:var(--smk-text-3)">${fmtQ(r.avg_vol_30)}</td>
        <td class="scanner-col-del_ratio" style="${delStyle}">${del.toFixed(2)}x</td>
        <td class="scanner-col-vol_ratio" style="${volStyle}">${vol.toFixed(2)}x</td>
        <td class="scanner-col-del_days" style="text-align:center;color:var(--smk-text-2)">${r.del_days_above_5 ?? '—'}</td>
        <td class="scanner-col-vol_days" style="text-align:center;color:var(--smk-text-2)">${r.vol_days_above_5 ?? '—'}</td>
        <td class="scanner-col-del_pct_ratio ${delPct >= 1.0 ? 'trend-up' : ''}" style="font-weight:600">${delPct > 0 ? delPct.toFixed(2)+'x' : '—'}</td>
        <td class="scanner-col-pct_change_5d ${chgCls}">${chgTxt}</td>
        <td class="scanner-col-atr_ratio ${atrR > 0 && atrR < 1.0 ? 'trend-up' : ''}">${atrR > 0 ? atrR.toFixed(2) : '—'}</td>
        <td class="scanner-col-sma_slope ${slpCls}">${slpTxt}</td>
        <td class="scanner-col-float_del_pct ${floatCls}">${floatTxt}</td>
        <td class="scanner-col-free_float" style="color:var(--smk-text-3)">${parseFloat(r.free_float) > 0 ? parseFloat(r.free_float).toLocaleString('en-IN') : '—'}</td>
        <td class="scanner-col-close_pos" style="text-align:center;color:var(--smk-text-2)">${(pos * 100).toFixed(0)}%</td>
        <td class="scanner-col-ltp" style="font-weight:600">${ltp}</td>
        <td class="scanner-col-signal">${actionBadge(r.signal_class, r.signal_active == 1 ? 'active' : 'neutral')}</td>
    </tr>`;
}

// ── Column visibility dropdown ─────────────────────────────────────────────
window.toggleScannerColPanel = function(e) {
    e.stopPropagation();
    const panel = document.getElementById('scanner-col-panel');
    if (!panel) return;
    const opening = panel.style.display === 'none' || panel.style.display === '';
    if (opening) {
        renderColDropdown();
        panel.style.display = 'block';
        // close when clicking outside
        setTimeout(() => {
            document.addEventListener('click', _colPanelOutside);
        }, 0);
    } else {
        panel.style.display = 'none';
        document.removeEventListener('click', _colPanelOutside);
    }
};

function _colPanelOutside(e) {
    const panel = document.getElementById('scanner-col-panel');
    const btn   = document.getElementById('scanner-col-btn');
    if (panel && !panel.contains(e.target) && e.target !== btn && !btn?.contains(e.target)) {
        panel.style.display = 'none';
        document.removeEventListener('click', _colPanelOutside);
    }
}

function renderColDropdown() {
    const box = document.getElementById('scanner-col-checkboxes');
    if (!box) return;
    const isIntraday = scannerSubView === 'intraday';
    const cols  = isIntraday ? SCANNER_INTRA_COLS : SCANNER_SWING_COLS;
    const vis   = isIntraday ? scannerIntraColVis  : scannerSwingColVis;
    const lsKey = isIntraday ? 'smk_intra_cols'    : 'smk_swing_cols';

    box.innerHTML = cols.map(col => `
        <label style="display:flex;align-items:center;gap:8px;padding:5px 10px;cursor:pointer;border-radius:4px;font-size:12px;color:var(--smk-text-2);white-space:nowrap"
               onmouseover="this.style.background='var(--smk-surface-2)'" onmouseout="this.style.background=''">
            <input type="checkbox" ${vis[col.key] ? 'checked' : ''}
                   onclick="event.stopPropagation()"
                   onchange="toggleCol('${col.key}','${lsKey}',this.checked)"
                   style="accent-color:var(--smk-accent);width:14px;height:14px;cursor:pointer">
            ${col.label}
        </label>`).join('');
}

window.toggleCol = function(key, lsKey, checked) {
    const isIntraday = lsKey === 'smk_intra_cols';
    const vis = isIntraday ? scannerIntraColVis : scannerSwingColVis;
    vis[key] = checked;
    try { localStorage.setItem(lsKey, JSON.stringify(vis)); } catch {}
    applyColVis();
};

function applyColVis() {
    const isIntraday = scannerSubView === 'intraday';
    const cols = isIntraday ? SCANNER_INTRA_COLS : SCANNER_SWING_COLS;
    const vis  = isIntraday ? scannerIntraColVis  : scannerSwingColVis;
    cols.forEach(col => {
        const show = vis[col.key] !== false;
        document.querySelectorAll(`.scanner-col-${col.key}`).forEach(el => {
            el.style.display = show ? '' : 'none';
        });
    });
}

// ── Scanner Column Filter Panel ───────────────────────────────────────────

function _colDataKey(col) {
    return col.key === 'del_days'  ? 'del_days_above_5'
         : col.key === 'vol_days'  ? 'vol_days_above_5'
         : col.key === 'close_pos' ? 'close_position'
         : col.key === 'sma_slope' ? 'sma_20_slope_pct'
         : col.key;
}

function _fmtRangeVal(v) {
    if (Math.abs(v) >= 1e6)  return (v / 1e6).toFixed(1) + 'M';
    if (Math.abs(v) >= 1000) return (v / 1000).toFixed(0) + 'K';
    if (Math.abs(v) < 10)    return parseFloat(v.toFixed(2)).toString();
    if (Math.abs(v) < 100)   return parseFloat(v.toFixed(1)).toString();
    return Math.round(v).toString();
}

function _rangeStep(min, max) {
    const r = max - min;
    if (r === 0)       return 1;
    if (r > 100000)    return Math.max(1, Math.round(r / 200));
    if (r > 1000)      return Math.max(1, Math.round(r / 100));
    if (r > 100)       return 1;
    if (r > 10)        return 0.5;
    if (r > 1)         return 0.1;
    return 0.01;
}

function _updateRangeFill(wrap, minV, maxV, dataMin, dataMax) {
    const fill = wrap.querySelector('.smk-range-fill');
    if (!fill || dataMax === dataMin) return;
    const left  = (minV - dataMin) / (dataMax - dataMin) * 100;
    const right = (maxV - dataMin) / (dataMax - dataMin) * 100;
    fill.style.left  = left + '%';
    fill.style.width = (right - left) + '%';
}

function _isFilterActive(filters, key) {
    const f = filters[key];
    if (!f) return false;
    if (f.val !== undefined && f.val !== '') return true;
    if (!isNaN(parseFloat(f.min))) return true;
    if (!isNaN(parseFloat(f.max))) return true;
    return false;
}

function _getActiveFilterCount(tab) {
    const filters = tab === 'intraday' ? scannerIntraFilters : scannerSwingFilters;
    const cols    = tab === 'intraday' ? SCANNER_INTRA_COLS  : SCANNER_SWING_COLS;
    return cols.filter(c => _isFilterActive(filters, c.key)).length;
}

function _updateFilterBadge() {
    const btn = document.getElementById('scanner-filter-btn');
    if (!btn) return;
    const count = _getActiveFilterCount(scannerSubView);
    btn.innerHTML = count > 0
        ? `<i class="ri-filter-3-line"></i> Filter <span class="badge bg-primary rounded-pill" style="font-size:10px;vertical-align:middle">${count}</span>`
        : `<i class="ri-filter-3-line"></i> Filter`;
}

function renderFilterPanel() {
    const panel = document.getElementById('scanner-filter-panel');
    if (!panel) return;
    panel.style.display = 'block';
    const tab     = scannerSubView;
    const cols    = tab === 'intraday' ? SCANNER_INTRA_COLS  : SCANNER_SWING_COLS;
    const filters = tab === 'intraday' ? scannerIntraFilters : scannerSwingFilters;
    const allData = tab === 'intraday' ? (scannerIntradayData || []) : (scannerSwingData || []);

    const items = cols.map(col => {
        const f        = filters[col.key] || {};
        const isActive = _isFilterActive(filters, col.key);
        let control    = '';

        if (col.type === 'num') {
            const dk   = _colDataKey(col);
            const vals = allData.map(r => parseFloat(r[dk])).filter(v => !isNaN(v));
            if (!vals.length) return '';          // no data yet — skip
            const dMin = Math.min(...vals);
            const dMax = Math.max(...vals);
            if (dMin === dMax) return '';          // no range — nothing to filter
            const step = _rangeStep(dMin, dMax);
            const curMin = !isNaN(parseFloat(f.min)) ? parseFloat(f.min) : dMin;
            const curMax = !isNaN(parseFloat(f.max)) ? parseFloat(f.max) : dMax;
            const fillL  = (curMin - dMin) / (dMax - dMin) * 100;
            const fillW  = (curMax - dMin) / (dMax - dMin) * 100 - fillL;
            control = `<div class="smk-range-wrap">
                <div class="smk-range-track">
                    <div class="smk-range-fill" style="left:${fillL.toFixed(1)}%;width:${fillW.toFixed(1)}%"></div>
                    <input type="range" class="smk-range smk-range-min"
                        min="${dMin}" max="${dMax}" step="${step}" value="${curMin}"
                        oninput="onRangeInput('${tab}','${col.key}','min',this)">
                    <input type="range" class="smk-range smk-range-max"
                        min="${dMin}" max="${dMax}" step="${step}" value="${curMax}"
                        oninput="onRangeInput('${tab}','${col.key}','max',this)">
                </div>
            </div>`;
            const valLabel = isActive
                ? `<span class="smk-filter-range-val" id="rfv-${col.key}">${_fmtRangeVal(curMin)} – ${_fmtRangeVal(curMax)}</span>`
                : `<span class="smk-filter-range-val" id="rfv-${col.key}" style="opacity:.4">${_fmtRangeVal(dMin)} – ${_fmtRangeVal(dMax)}</span>`;
            return `<div class="smk-filter-item${isActive ? ' filter-active' : ''}">
                <div class="smk-filter-label">${col.label} ${valLabel}</div>
                ${control}
            </div>`;

        } else if (col.type === 'sel') {
            const opts = col.options.map(o =>
                `<option value="${o.v}"${f.val === o.v ? ' selected' : ''}>${o.l}</option>`).join('');
            control = `<select class="form-select form-select-sm"
                onchange="setScannerFilter('${tab}','${col.key}','val',this.value)">${opts}</select>`;
        } else if (col.type === 'data-sel') {
            const unique = [...new Set(allData.map(r => r[col.key]).filter(Boolean))].sort();
            const opts = [{v:'',l:'All'}, ...unique.map(v => ({v,l:v}))].map(o =>
                `<option value="${o.v}"${f.val === o.v ? ' selected' : ''}>${o.l}</option>`).join('');
            control = `<select class="form-select form-select-sm"
                onchange="setScannerFilter('${tab}','${col.key}','val',this.value)">${opts}</select>`;
        }

        return `<div class="smk-filter-item${isActive ? ' filter-active' : ''}">
            <div class="smk-filter-label">${col.label}</div>
            ${control}
        </div>`;
    }).filter(Boolean).join('');

    const count = _getActiveFilterCount(tab);
    panel.innerHTML = `
        <div class="smk-filter-grid">${items}</div>
        <div class="d-flex justify-content-between align-items-center mt-2 pt-2" style="border-top:1px solid var(--smk-border)">
            <small style="color:var(--smk-text-3);font-size:11px">${count} filter${count !== 1 ? 's' : ''} active</small>
            <button class="btn btn-sm btn-link text-danger p-0" style="font-size:12px" onclick="clearAllScannerFilters()">
                <i class="ri-close-circle-line"></i> Clear all
            </button>
        </div>`;
}

window.onRangeInput = function(tab, key, which, el) {
    const wrap  = el.closest('.smk-range-wrap');
    const minEl = wrap.querySelector('.smk-range-min');
    const maxEl = wrap.querySelector('.smk-range-max');
    let minV = parseFloat(minEl.value);
    let maxV = parseFloat(maxEl.value);
    // Enforce min ≤ max
    if (which === 'min' && minV > maxV) { minV = maxV; minEl.value = minV; }
    if (which === 'max' && maxV < minV) { maxV = minV; maxEl.value = maxV; }
    const dMin = parseFloat(minEl.min);
    const dMax = parseFloat(maxEl.max);
    // Update fill
    _updateRangeFill(wrap, minV, maxV, dMin, dMax);
    // Update value label
    const valEl = document.getElementById(`rfv-${key}`);
    if (valEl) {
        valEl.textContent = `${_fmtRangeVal(minV)} – ${_fmtRangeVal(maxV)}`;
        valEl.style.opacity = '1';
    }
    // Update filters — treat "at data bounds" as no filter
    const filters = tab === 'intraday' ? scannerIntraFilters : scannerSwingFilters;
    if (!filters[key]) filters[key] = {};
    filters[key].min = minV <= dMin ? '' : String(minV);
    filters[key].max = maxV >= dMax ? '' : String(maxV);
    // Highlight card if active
    const card = wrap.closest('.smk-filter-item');
    if (card) card.classList.toggle('filter-active', _isFilterActive(filters, key));
    _reRenderScannerBody(tab);
};

function renderFilterChips() {
    const el = document.getElementById('scanner-filter-chips');
    if (!el) return;
    const tab     = scannerSubView;
    const cols    = tab === 'intraday' ? SCANNER_INTRA_COLS  : SCANNER_SWING_COLS;
    const filters = tab === 'intraday' ? scannerIntraFilters : scannerSwingFilters;

    const chips = [];
    cols.forEach(col => {
        if (!_isFilterActive(filters, col.key)) return;
        const f = filters[col.key];
        let label = col.label + ': ';
        if (col.type === 'num') {
            const minV = !isNaN(parseFloat(f.min)) ? parseFloat(f.min) : null;
            const maxV = !isNaN(parseFloat(f.max)) ? parseFloat(f.max) : null;
            if (minV !== null && maxV !== null) label += `${minV} – ${maxV}`;
            else if (minV !== null) label += `≥ ${minV}`;
            else if (maxV !== null) label += `≤ ${maxV}`;
        } else {
            const opt = (col.options || []).find(o => o.v === f.val);
            label += opt ? opt.l : f.val;
        }
        chips.push(`<span class="smk-active-chip">
            ${label}
            <button class="smk-chip-remove" onclick="removeScannerFilter('${tab}','${col.key}')" title="Remove">
                <i class="ri-close-line" style="font-size:12px"></i>
            </button>
        </span>`);
    });

    if (chips.length) {
        el.style.display = 'flex';
        el.innerHTML = chips.join('') +
            `<button class="btn btn-link p-0 ms-1" style="font-size:11px;color:var(--smk-text-3)"
                onclick="clearAllScannerFilters()">Clear all</button>`;
    } else {
        el.style.display = 'none';
        el.innerHTML = '';
    }
}

function _reRenderScannerBody(tab) {
    const isIntraday = tab === 'intraday';
    const src  = isIntraday ? scannerIntradayData : scannerSwingData;
    let data = applyScannerFilters(src || [], tab);
    data = sortScanner(data);
    const bodyEl = document.getElementById(`scanner-${tab}-body`);
    if (bodyEl) {
        const empty = `<div class="empty-state"><i class="ri-filter-3-line"></i>No results match filters.</div>`;
        bodyEl.innerHTML = data.length
            ? data.map(r => isIntraday ? scannerIntradayTableRow(r) : scannerSwingTableRow(r)).join('')
            : `<tr><td colspan="${isIntraday ? 15 : 19}">${empty}</td></tr>`;
        applyColVis();
    }
    updateResultsCount(data.length, (src || []).length);
    renderFilterChips();
    _updateFilterBadge();
}

window.setScannerFilter = function(tab, key, field, value) {
    const filters = tab === 'intraday' ? scannerIntraFilters : scannerSwingFilters;
    if (!filters[key]) filters[key] = {};
    filters[key][field] = value;
    _reRenderScannerBody(tab);
};

window.removeScannerFilter = function(tab, key) {
    const filters = tab === 'intraday' ? scannerIntraFilters : scannerSwingFilters;
    delete filters[key];
    _reRenderScannerBody(tab);
    const panel = document.getElementById('scanner-filter-panel');
    if (panel && panel.style.display !== 'none') renderFilterPanel();
};

window.clearAllScannerFilters = function() {
    const tab = scannerSubView;
    if (tab === 'intraday') scannerIntraFilters = {};
    else scannerSwingFilters = {};
    _reRenderScannerBody(tab);
    const panel = document.getElementById('scanner-filter-panel');
    if (panel && panel.style.display !== 'none') renderFilterPanel();
};

let _filterPanelOutsideHandler = null;
window.toggleFilterPanel = function(e) {
    e.stopPropagation();
    const panel = document.getElementById('scanner-filter-panel');
    if (!panel) return;
    const opening = panel.style.display === 'none';
    if (opening) {
        renderFilterPanel();
    } else {
        panel.style.display = 'none';
        if (_filterPanelOutsideHandler) {
            document.removeEventListener('click', _filterPanelOutsideHandler);
            _filterPanelOutsideHandler = null;
        }
    }
};
