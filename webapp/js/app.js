// ── SMK Screener — App Logic ──────────────────────────────────────────────
'use strict';

const API_SIGNALS = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=signals&format=json';
const API_ANALYSIS = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=analysis&format=json';

let globalData = [];
let currentView = 'dashboard';
let sortCol = 'total_30d_vol';
let sortAsc = false;
let watchlist = JSON.parse(localStorage.getItem('smk_watchlist') || '[]');
let ui = {};

// Chart instances
let chartVol30Instance = null;
let chartScoreInstance = null;
let chartMomentumInstance = null;

// ── Watchlist toggle (global so inline HTML can call it)
window.toggleWatchlist = function (symbol) {
    if (watchlist.includes(symbol)) {
        watchlist = watchlist.filter(s => s !== symbol);
    } else {
        watchlist.push(symbol);
    }
    localStorage.setItem('smk_watchlist', JSON.stringify(watchlist));
    // Refresh current view
    if (currentView === 'dashboard') renderDashboard();
    else renderListView();
};

// ── Initialise ────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
    // 1. Load HTML partials
    await loadComponent('layout-sidebar', 'partials/sidebar.html');
    await loadComponent('layout-header', 'partials/header.html');
    await loadComponent('layout-view-dashboard', 'partials/dashboard.html');
    await loadComponent('layout-view-generic', 'partials/table.html');

    // 2. Bind UI references
    bindUI();

    // 3. Chart.js defaults
    Chart.defaults.color = '#64748b';
    Chart.defaults.font.family = "'Inter', sans-serif";
    Chart.defaults.scale.grid.color = 'rgba(255,255,255,0.05)';

    // 4. Wire up all nav items (sidebar + bottom nav)
    initNavigation();
    initSorting();

    // 5. Refresh btn
    ui.btnRefresh.addEventListener('click', () => {
        const icon = ui.btnRefresh.querySelector('i');
        icon.className = 'ri-loader-4-line ri-spin';
        fetchData().finally(() => { icon.className = 'ri-refresh-line'; });
    });

    // 6. Search (guard against partial not having input)
    if (ui.searchInput) {
        ui.searchInput.addEventListener('input', renderListView);
    }

    // 7. Fetch data
    fetchData();
});

// ── Partial loader ────────────────────────────────────────────────────────
async function loadComponent(id, path) {
    try {
        const res = await fetch(path);
        const html = await res.text();
        document.getElementById(id).innerHTML = html;
    } catch (e) {
        console.error('Failed to load', path, e);
    }
}

// ── Bind DOM refs ─────────────────────────────────────────────────────────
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
        dashTableBody: document.getElementById('dashboard-table-body'),
        dashCards: document.getElementById('dashboard-cards'),
        listTableBody: document.getElementById('detailed-table-body'),
        listCards: document.getElementById('list-cards'),
        searchInput: document.getElementById('table-search'),
        pageTitle: document.getElementById('page-title'),
        eduBanner: document.getElementById('edu-banner'),
    };
}

// ── Navigation ────────────────────────────────────────────────────────────
function initNavigation() {
    // All clickable nav links (sidebar, offcanvas, bottom bar)
    document.querySelectorAll('[data-view]').forEach(el => {
        el.addEventListener('click', e => {
            e.preventDefault();
            switchView(el.getAttribute('data-view'));
        });
    });
}

function switchView(view) {
    currentView = view;

    // Update active state on every nav group
    document.querySelectorAll('[data-view]').forEach(el => {
        const isActive = el.getAttribute('data-view') === view;
        el.classList.toggle('active', isActive);
    });

    // Show/hide view sections
    document.querySelectorAll('.view-section').forEach(s => s.classList.remove('active'));

    if (view === 'dashboard') {
        document.getElementById('view-dashboard').classList.add('active');
        document.getElementById('view-generic').classList.remove('active');
        if (ui.pageTitle) ui.pageTitle.textContent = 'Market Overview';
    } else {
        document.getElementById('view-generic').classList.add('active');
        document.getElementById('view-dashboard').classList.remove('active');

        // Educational banner only for Signals
        if (ui.eduBanner) {
            if (view === 'signals') {
                ui.eduBanner.classList.remove('hidden');
            } else {
                ui.eduBanner.classList.add('hidden');
            }
        }

        if (view === 'signals') ui.pageTitle.textContent = 'Active Signals';
        if (view === 'watchlist') ui.pageTitle.textContent = 'My Watchlist';

        renderListView();
    }
}

// ── Data Fetching ─────────────────────────────────────────────────────────
async function fetchData() {
    setStatus('loading');
    try {
        const [sigRes, anaRes] = await Promise.all([
            fetch(API_SIGNALS),
            fetch(API_ANALYSIS),
        ]);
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
        showError();
    }
}

function setStatus(state) {
    const dot = ['status-dot-desktop', 'status-dot-mobile'].map(id => document.getElementById(id));
    const texts = [ui.apiStatus, ui.apiStatusMobile];
    dot.forEach(d => { if (d) d.className = `status-dot${state === 'online' ? ' online' : state === 'offline' ? ' offline' : ''}`; });
    texts.forEach(t => {
        if (!t) return;
        if (state === 'online') t.textContent = 'Live';
        if (state === 'offline') t.textContent = 'Offline';
        if (state === 'loading') t.textContent = 'Loading…';
    });
}

function showError() {
    const msg = `<tr><td colspan="8" class="text-center py-5 text-danger">
        <i class="ri-error-warning-line fs-3"></i>
        <div class="mt-2 small">Could not connect to API. Please try refreshing.</div>
    </td></tr>`;
    if (ui.dashTableBody) ui.dashTableBody.innerHTML = msg;
}

// ── Data Processing ───────────────────────────────────────────────────────
function processData(sigData, anaData, meta) {
    const anaMap = {};
    anaData.forEach(r => { anaMap[r.symbol] = r; });

    globalData = sigData.map(row => {
        const del = parseFloat(row.del_ratio) || 0;
        const vol = parseFloat(row.vol_ratio) || 0;
        const active = parseInt(row.signal_active) === 1;

        let category = 'neutral';
        if (active) category = 'active';
        else if (del >= 1.5 && vol >= 1.3) category = 'near';
        else if (vol >= 1.5) category = 'vol';

        const ana = anaMap[row.symbol] || {};
        const d0vol = parseFloat(ana.d0_vol) || 0;
        const d1vol = parseFloat(ana.d1_vol) || 0;
        const v30 = parseFloat(ana.total_30d_vol) || 0;
        const d30 = parseFloat(ana.total_30d_deliv) || 0;
        const momPct = d1vol > 0 ? ((d0vol - d1vol) / d1vol) * 100 : 0;

        return {
            symbol: row.symbol || 'UNKNOWN',
            del, vol,
            score: del * vol,
            active, category,
            d0_vol: d0vol,
            d1_vol: d1vol,
            total_30d_vol: v30,
            total_30d_deliv: d30,
            momentum_pct: momPct,
        };
    });

    if (meta?.trade_date) {
        ui.lastUpdated.textContent = `Date: ${meta.trade_date}  ·  ${globalData.length} NSE 500 stocks tracked`;
    }

    updateKPIs();
    renderCharts();
    renderDashboard();
    if (currentView !== 'dashboard') renderListView();
}

// ── KPI ───────────────────────────────────────────────────────────────────
function updateKPIs() {
    const total = globalData.length;
    const active = globalData.filter(d => d.category === 'active').length;
    const near = globalData.filter(d => d.category === 'near').length;
    const vol = globalData.filter(d => d.category === 'vol').length;
    animateCount(ui.kpiTotal, 0, total, 900);
    animateCount(ui.kpiActive, 0, active, 900);
    animateCount(ui.kpiNear, 0, near, 900);
    animateCount(ui.kpiVol, 0, vol, 900);
}

// ── Charts ────────────────────────────────────────────────────────────────
function renderCharts() {
    if (!globalData.length) return;

    const byVol = [...globalData].sort((a, b) => b.total_30d_vol - a.total_30d_vol).slice(0, 15);
    const topScore = [...globalData].sort((a, b) => b.score - a.score).slice(0, 15);
    const byMomentum = [...globalData].filter(x => x.momentum_pct !== 0)
        .sort((a, b) => Math.abs(b.momentum_pct) - Math.abs(a.momentum_pct))
        .slice(0, 20);

    const baseOptions = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { bodyFont: { family: "'Inter', sans-serif" } } },
        scales: { x: { ticks: { font: { size: 10 } } }, y: { ticks: { font: { size: 10 } } } },
    };

    if (chartVol30Instance) chartVol30Instance.destroy();
    if (chartScoreInstance) chartScoreInstance.destroy();
    if (chartMomentumInstance) chartMomentumInstance.destroy();

    chartVol30Instance = new Chart(document.getElementById('chartVol30'), {
        type: 'bar',
        data: {
            labels: byVol.map(d => d.symbol),
            datasets: [{ data: byVol.map(d => d.total_30d_vol), backgroundColor: 'rgba(239,68,68,0.75)', borderRadius: 4 }]
        },
        options: baseOptions,
    });

    chartScoreInstance = new Chart(document.getElementById('chartScore'), {
        type: 'bar',
        data: {
            labels: topScore.map(d => d.symbol),
            datasets: [{ data: topScore.map(d => d.score), backgroundColor: 'rgba(245,158,11,0.75)', borderRadius: 4 }]
        },
        options: baseOptions,
    });

    chartMomentumInstance = new Chart(document.getElementById('chartMomentum'), {
        type: 'bar',
        data: {
            labels: byMomentum.map(d => d.symbol),
            datasets: [{
                data: byMomentum.map(d => d.momentum_pct),
                backgroundColor: byMomentum.map(d => d.momentum_pct > 0 ? 'rgba(16,185,129,0.75)' : 'rgba(239,68,68,0.5)'),
                borderRadius: 4,
            }]
        },
        options: baseOptions,
    });
}

// ── Dashboard ─────────────────────────────────────────────────────────────
function renderDashboard() {
    let data = globalData.filter(d => d.category === 'active')
        .sort((a, b) => b.total_30d_vol - a.total_30d_vol)
        .slice(0, 20);

    if (data.length < 6) {
        const pad = globalData.filter(d => d.category === 'near')
            .sort((a, b) => b.score - a.score)
            .slice(0, 8 - data.length);
        data = [...data, ...pad];
    }

    if (!data.length) {
        const empty = `<p class="text-secondary text-center py-4">No signals to display.</p>`;
        if (ui.dashTableBody) ui.dashTableBody.innerHTML = `<tr><td colspan="8" class="text-center py-4 text-secondary">No signals to display.</td></tr>`;
        if (ui.dashCards) ui.dashCards.innerHTML = empty;
        return;
    }

    // Desktop table rows
    if (ui.dashTableBody) {
        ui.dashTableBody.innerHTML = data.map(row => tableRowHTML(row)).join('');
    }

    // Mobile cards
    if (ui.dashCards) {
        ui.dashCards.innerHTML = data.map(row => stockCardHTML(row)).join('');
    }
}

// ── List View (Watchlist / Active Signals) ────────────────────────────────
function renderListView() {
    let data = [...globalData];

    if (currentView === 'signals') data = data.filter(d => d.category === 'active');
    if (currentView === 'watchlist') data = data.filter(d => watchlist.includes(d.symbol));

    const term = ui.searchInput?.value?.toUpperCase() || '';
    if (term) data = data.filter(d => d.symbol.includes(term));

    data.sort((a, b) => {
        const vA = a[sortCol], vB = b[sortCol];
        if (typeof vA === 'string') return sortAsc ? vA.localeCompare(vB) : vB.localeCompare(vA);
        return sortAsc ? vA - vB : vB - vA;
    });

    if (!data.length) {
        const empty = `<p class="text-secondary text-center py-5">
            <i class="ri-inbox-line fs-2 d-block mb-2"></i>
            ${currentView === 'watchlist' ? 'Star a stock to add it to your Watchlist.' : 'No stocks match your criteria.'}
        </p>`;
        if (ui.listTableBody) ui.listTableBody.innerHTML = `<tr><td colspan="8">${empty}</td></tr>`;
        if (ui.listCards) ui.listCards.innerHTML = empty;
        return;
    }

    if (ui.listTableBody) {
        ui.listTableBody.innerHTML = data.map(row => tableRowHTML(row)).join('');
    }

    if (ui.listCards) {
        ui.listCards.innerHTML = data.map(row => stockCardHTML(row)).join('');
    }
}

// ── Render Helpers ────────────────────────────────────────────────────────
function tableRowHTML(row) {
    const isFav = watchlist.includes(row.symbol);
    const trend = formatTrend(row.momentum_pct);
    const badge = badgeHTML(row.category);
    const conv = convictionHTML(row.score);

    return `<tr>
        <td class="ps-3"><i class="${isFav ? 'ri-star-fill active' : 'ri-star-line'} star-btn" onclick="toggleWatchlist('${row.symbol}')"></i></td>
        <td><span class="symbol-bold">${row.symbol}</span></td>
        <td>${conv}</td>
        <td class="fw-semibold">${fmtVol(row.total_30d_vol)}</td>
        <td class="${row.del >= 2 ? 'text-success' : row.del >= 1 ? 'text-warning' : 'text-secondary'}">${row.del.toFixed(2)}x</td>
        <td class="${row.vol >= 1.5 ? 'text-success' : row.vol >= 1 ? 'text-warning' : 'text-secondary'}">${row.vol.toFixed(2)}x</td>
        <td class="${trend.cls}">${trend.text}</td>
        <td class="pe-3">${badge}</td>
    </tr>`;
}

function stockCardHTML(row) {
    const isFav = watchlist.includes(row.symbol);
    const trend = formatTrend(row.momentum_pct);
    const badge = badgeHTML(row.category);
    const conv = convictionHTML(row.score);

    return `<div class="stock-card">
        <div class="stock-card-header">
            <div class="d-flex align-items-center gap-3">
                <span class="stock-card-symbol">${row.symbol}</span>
                ${conv}
            </div>
            <div class="d-flex align-items-center gap-3">
                ${badge}
                <i class="${isFav ? 'ri-star-fill active' : 'ri-star-line'} star-btn" onclick="toggleWatchlist('${row.symbol}')"></i>
            </div>
        </div>
        <div class="stock-card-body">
            <div class="stock-metric">
                <div class="stock-metric-label">30D Volume</div>
                <div class="stock-metric-value">${fmtVol(row.total_30d_vol)}</div>
            </div>
            <div class="stock-metric">
                <div class="stock-metric-label">30D Delivery</div>
                <div class="stock-metric-value">${fmtVol(row.total_30d_deliv)}</div>
            </div>
            <div class="stock-metric">
                <div class="stock-metric-label">Del Ratio</div>
                <div class="stock-metric-value ${row.del >= 2 ? 'text-success' : row.del >= 1 ? 'text-warning' : 'text-secondary'}">${row.del.toFixed(2)}x</div>
            </div>
            <div class="stock-metric">
                <div class="stock-metric-label">Momentum</div>
                <div class="stock-metric-value ${trend.cls}">${trend.text}</div>
            </div>
        </div>
    </div>`;
}

function convictionHTML(score) {
    let level = score >= 5 ? 'on-red' : score >= 2 ? 'on-orange' : 'on-green';
    const count = score >= 5 ? 3 : score >= 2 ? 2 : 1;
    const pips = [1, 2, 3].map(i => `<span class="pip ${i <= count ? level : ''}"></span>`).join('');
    return `<span class="conviction-pip">${pips}</span>`;
}

function badgeHTML(category) {
    const map = {
        active: ['badge-active', 'SIGNAL'],
        near: ['badge-near', 'RISING'],
        vol: ['badge-vol', 'VOL⬆'],
        neutral: ['badge-neutral', 'WATCH'],
    };
    const [cls, label] = map[category] || map.neutral;
    return `<span class="${cls}">${label}</span>`;
}

function formatTrend(pct) {
    if (!pct || pct === 0) return { text: '─', cls: 'trend-flat' };
    if (pct > 20) return { text: `▲▲ +${Math.round(pct)}%`, cls: 'trend-up' };
    if (pct > 5) return { text: `▲ +${Math.round(pct)}%`, cls: 'trend-up' };
    if (pct < -20) return { text: `▼▼ ${Math.round(pct)}%`, cls: 'trend-down' };
    if (pct < -5) return { text: `▼ ${Math.round(pct)}%`, cls: 'trend-down' };
    return { text: `→ ${Math.round(pct)}%`, cls: 'trend-flat' };
}

function fmtVol(v) {
    if (!v || isNaN(v)) return '—';
    if (v >= 1e7) return (v / 1e7).toFixed(2) + ' Cr';
    if (v >= 1e5) return (v / 1e5).toFixed(2) + ' L';
    return Math.round(v).toLocaleString();
}

// ── Sorting ───────────────────────────────────────────────────────────────
function initSorting() {
    document.querySelectorAll('th.sortable').forEach(th => {
        th.addEventListener('click', () => {
            const col = th.getAttribute('data-sort');
            sortAsc = (sortCol === col) ? !sortAsc : false;
            sortCol = col;
            document.querySelectorAll('th.sortable i').forEach(i => i.className = 'ri-arrow-up-down-line ms-1 opacity-50');
            th.querySelector('i').className = `${sortAsc ? 'ri-arrow-up-line' : 'ri-arrow-down-line'} ms-1`;
            renderListView();
        });
    });
}

// ── Animated counter ──────────────────────────────────────────────────────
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
