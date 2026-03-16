// SMK Screener Web App Logic

const API_SIGNALS = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=signals&format=json';
const API_ANALYSIS = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=analysis&format=json';

let globalData = [];
let currentView = 'dashboard';
let sortCol = 'total_30d_vol';
let sortAsc = false;
let watchlist = JSON.parse(localStorage.getItem('smk_watchlist') || '[]');

window.toggleWatchlist = function (symbol) {
    if (watchlist.includes(symbol)) {
        watchlist = watchlist.filter(s => s !== symbol);
    } else {
        watchlist.push(symbol);
    }
    localStorage.setItem('smk_watchlist', JSON.stringify(watchlist));
    if (currentView === 'dashboard') renderDashboard();
    else renderDetailedTable();
};

// Charts
let chartVol30Instance = null;
let chartScoreInstance = null;
let chartMomentumInstance = null;

// DOM Elements - Set after HTML is dynamically loaded
let ui = {};

// Initialize App Architecture
document.addEventListener('DOMContentLoaded', async () => {
    // 1. Load HTML Partials Dynamically
    await loadComponent('layout-sidebar', 'partials/sidebar.html');
    await loadComponent('layout-header', 'partials/header.html');
    await loadComponent('layout-view-dashboard', 'partials/dashboard.html');
    await loadComponent('layout-view-generic', 'partials/table.html');

    // 2. Bind DOM Elements now that they exist
    bindUIElements();

    // 3. Configure Chart.js defaults
    Chart.defaults.color = '#94a3b8';
    Chart.defaults.font.family = "'Inter', sans-serif";
    Chart.defaults.scale.grid.color = 'rgba(255, 255, 255, 0.05)';

    // 4. Start Logic
    initNavigation();
    initSorting();

    ui.btnRefresh.addEventListener('click', () => {
        ui.btnRefresh.querySelector('i').classList.add('ri-settings-4-line', 'ri-spin');
        fetchData();
    });

    ui.searchInput.addEventListener('input', renderDetailedTable);

    // Initial API fetch
    fetchData();
});

// HTML Loader Helper
async function loadComponent(targetId, path) {
    try {
        const response = await fetch(path);
        const html = await response.text();
        document.getElementById(targetId).innerHTML = html;
    } catch (err) {
        console.error(`Failed to load component ` + path, err);
    }
}

function bindUIElements() {
    ui = {
        apiStatus: document.getElementById('api-status'),
        statusDot: document.querySelector('.status-dot'),
        lastUpdated: document.getElementById('last-updated'),
        btnRefresh: document.getElementById('refresh-btn'),
        kpiTotal: document.getElementById('kpi-total'),
        kpiActive: document.getElementById('kpi-active'),
        kpiNear: document.getElementById('kpi-near'),
        kpiVol: document.getElementById('kpi-vol'),
        dashboardBody: document.getElementById('dashboard-table-body'),
        detailedBody: document.getElementById('detailed-table-body'),
        searchInput: document.getElementById('table-search'),
        pageTitle: document.getElementById('page-title')
    };
}

// Navigation Handling
function initNavigation() {
    const navItems = document.querySelectorAll('.nav-item');
    navItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            navItems.forEach(n => n.classList.remove('active'));
            item.classList.add('active');

            const view = item.getAttribute('data-view');
            switchView(view);
        });
    });
}

function switchView(view) {
    currentView = view;

    // Hide all views
    document.querySelectorAll('.view-section').forEach(v => v.classList.remove('active'));

    if (view === 'dashboard') {
        document.getElementById('view-dashboard').classList.add('active');
        document.getElementById('view-generic').classList.add('hidden');
        ui.pageTitle.textContent = "Market Overview";
    } else {
        document.getElementById('view-generic').classList.remove('hidden');
        document.getElementById('view-generic').classList.add('active');

        const edu = document.getElementById('edu-banner');
        if (view === 'signals') {
            ui.pageTitle.textContent = "Active Signals";
            edu.classList.remove('hidden');
        } else {
            edu.classList.add('hidden');
            if (view === 'near-miss') ui.pageTitle.textContent = "Near Threshold Watchlist";
            if (view === 'all-stocks') ui.pageTitle.textContent = "All Tracked Stocks";
            if (view === 'watchlist') ui.pageTitle.textContent = "My Watchlist";
        }

        renderDetailedTable();
    }
}

// Data Fetching
async function fetchData() {
    try {
        ui.apiStatus.textContent = 'Fetching...';
        ui.statusDot.className = 'status-dot';

        const [sigReq, anaReq] = await Promise.all([
            fetch(API_SIGNALS),
            fetch(API_ANALYSIS)
        ]);

        if (!sigReq.ok || !anaReq.ok) throw new Error('API Response not OK');

        const sigJson = await sigReq.json();
        const anaJson = await anaReq.json();

        if (sigJson && sigJson.data && anaJson && anaJson.data) {
            processData(sigJson.data, anaJson.data, sigJson.meta);
            ui.statusDot.className = 'status-dot online';
            ui.apiStatus.textContent = 'API Connected';
        }
    } catch (err) {
        console.error("Fetch error:", err);
        ui.statusDot.className = 'status-dot offline';
        ui.apiStatus.textContent = 'Connection Failed';

        ui.dashboardBody.innerHTML = `<tr><td colspan="8" class="text-center loading-text" style="color:var(--accent-red)">Error loading data from API.</td></tr>`;
    } finally {
        setTimeout(() => {
            ui.btnRefresh.querySelector('i').classList.remove('ri-settings-4-line', 'ri-spin');
        }, 500);
    }
}

function processData(sigData, anaData, meta) {
    // Merge data arrays by symbol
    const anaMap = {};
    anaData.forEach(row => {
        anaMap[row.symbol] = row;
    });

    globalData = sigData.map(row => {
        const del = parseFloat(row.del_ratio) || 0;
        const vol = parseFloat(row.vol_ratio) || 0;
        const active = parseInt(row.signal_active) === 1;

        let category = 'neutral';
        if (active) category = 'active';
        else if (del >= 1.5 && vol >= 1.3) category = 'near';
        else if (del < 1.5 && vol >= 1.5) category = 'vol';

        const anaInfo = anaMap[row.symbol] || {};
        const d0vol = parseFloat(anaInfo.d0_vol) || 0;
        const d1vol = parseFloat(anaInfo.d1_vol) || 0;
        const total30dVol = parseFloat(anaInfo.total_30d_vol) || 0;
        const total30dDel = parseFloat(anaInfo.total_30d_deliv) || 0;

        // Momentum %
        let momentumPct = 0;
        if (d1vol > 0) momentumPct = ((d0vol - d1vol) / d1vol) * 100;

        return {
            symbol: row.symbol || 'UNKNOWN',
            del: del,
            vol: vol,
            score: (del * vol),
            active: active,
            category: category,
            days: parseInt(row.days_available) || 0,

            // From Analysis API
            d0_vol: d0vol,
            d1_vol: d1vol,
            total_30d_vol: total30dVol,
            total_30d_deliv: total30dDel,
            momentum_pct: momentumPct
        };
    });

    if (meta && meta.trade_date) {
        ui.lastUpdated.textContent = `Market Data Date: ${meta.trade_date} | Tracked: ${globalData.length} NSE 500 Stocks`;
    }

    updateKPIs();
    renderCharts();
    renderDashboard();
    if (currentView !== 'dashboard') renderDetailedTable();
}

function updateKPIs() {
    const total = globalData.length;
    const active = globalData.filter(d => d.category === 'active').length;
    const near = globalData.filter(d => d.category === 'near').length;
    const vol = globalData.filter(d => d.category === 'vol').length;

    animateValue(ui.kpiTotal, 0, total, 1000);
    animateValue(ui.kpiActive, 0, active, 1000);
    animateValue(ui.kpiNear, 0, near, 1000);
    animateValue(ui.kpiVol, 0, vol, 1000);
}

// Format numbers (Cr / L)
function fmtVol(v) {
    if (!v || isNaN(v)) return '—';
    if (v >= 1e7) return (v / 1e7).toFixed(2) + ' Cr';
    if (v >= 1e5) return (v / 1e5).toFixed(2) + ' L';
    return Math.round(v).toLocaleString();
}

function formatTrend(pct) {
    if (pct === 0) return { text: "— 0%", cls: "trend-flat" };
    if (pct > 20) return { text: `▲▲ +${Math.round(pct)}%`, cls: "trend-up" };
    if (pct > 5) return { text: `▲ +${Math.round(pct)}%`, cls: "trend-up" };
    if (pct < -20) return { text: `▼▼ ${Math.round(pct)}%`, cls: "trend-down" };
    if (pct < -5) return { text: `▼ ${Math.round(pct)}%`, cls: "trend-down" };
    return { text: `→ ${Math.round(pct)}%`, cls: "trend-flat" };
}

// Render Charts
function renderCharts() {
    if (!globalData || globalData.length === 0) return;

    // Sort array copies 
    const byVol = [...globalData].sort((a, b) => b.total_30d_vol - a.total_30d_vol).slice(0, 15);
    const topScore = [...globalData].sort((a, b) => b.score - a.score).slice(0, 20);
    const byMomentum = [...globalData].filter(x => x.momentum_pct !== 0).sort((a, b) => b.total_30d_vol - a.total_30d_vol).slice(0, 20);

    // 1. Volumes Chart
    if (chartVol30Instance) chartVol30Instance.destroy();
    chartVol30Instance = new Chart(document.getElementById('chartVol30'), {
        type: 'bar',
        data: {
            labels: byVol.map(d => d.symbol),
            datasets: [{
                label: '30-Day Traded Volume (shares)',
                data: byVol.map(d => d.total_30d_vol),
                backgroundColor: 'rgba(239, 68, 68, 0.8)',
                borderRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } }
        }
    });

    // 2. Score Chart
    if (chartScoreInstance) chartScoreInstance.destroy();
    chartScoreInstance = new Chart(document.getElementById('chartScore'), {
        type: 'bar',
        data: {
            labels: topScore.map(d => d.symbol),
            datasets: [{
                label: 'Score (DelRatio × VolRatio)',
                data: topScore.map(d => d.score),
                backgroundColor: 'rgba(139, 92, 246, 0.8)',
                borderRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } }
        }
    });

    // 3. Momentum Chart
    if (chartMomentumInstance) chartMomentumInstance.destroy();
    chartMomentumInstance = new Chart(document.getElementById('chartMomentum'), {
        type: 'bar',
        data: {
            labels: byMomentum.map(d => d.symbol),
            datasets: [{
                label: '% Change vs Prior Day',
                data: byMomentum.map(d => d.momentum_pct),
                backgroundColor: byMomentum.map(d => d.momentum_pct > 0 ? 'rgba(59, 130, 246, 0.8)' : 'rgba(148, 163, 184, 0.4)'),
                borderRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } }
        }
    });
}

// Rendering
function renderDashboard() {
    let dashData = globalData.filter(d => d.category === 'active').sort((a, b) => b.total_30d_vol - a.total_30d_vol).slice(0, 20);

    // If few active, pad with near miss
    if (dashData.length < 8) {
        let pad = globalData.filter(d => d.category === 'near').sort((a, b) => b.score - a.score).slice(0, 10);
        dashData = [...dashData, ...pad];
    }

    if (dashData.length === 0) {
        ui.dashboardBody.innerHTML = `<tr><td colspan="8" class="text-center loading-text">No signals to display.</td></tr>`;
        return;
    }

    ui.dashboardBody.innerHTML = '';
    dashData.forEach((row, i) => {
        ui.dashboardBody.appendChild(createRowHTML(row, false, i + 1));
    });
}

function renderDetailedTable() {
    let filteredData = [...globalData];

    if (currentView === 'signals') {
        filteredData = filteredData.filter(d => d.category === 'active');
    } else if (currentView === 'near-miss') {
        filteredData = filteredData.filter(d => d.category === 'near');
    } else if (currentView === 'watchlist') {
        filteredData = filteredData.filter(d => watchlist.includes(d.symbol));
    }

    const term = ui.searchInput.value.toUpperCase();
    if (term) filteredData = filteredData.filter(d => d.symbol.includes(term));

    filteredData.sort((a, b) => {
        let valA = a[sortCol];
        let valB = b[sortCol];

        if (typeof valA === 'string') return sortAsc ? valA.localeCompare(valB) : valB.localeCompare(valA);
        return sortAsc ? valA - valB : valB - valA;
    });

    ui.detailedBody.innerHTML = '';

    if (filteredData.length === 0) {
        ui.detailedBody.innerHTML = `<tr><td colspan="8" class="text-center loading-text">No stocks match your criteria.</td></tr>`;
        return;
    }

    filteredData.forEach((row, index) => {
        ui.detailedBody.appendChild(createRowHTML(row, true, index + 1));
    });
}

function createRowHTML(row, isDetailed, index = 0) {
    const tr = document.createElement('tr');

    const delClass = row.del >= 2.0 ? 'val-high' : (row.del >= 1.0 ? 'val-med' : 'val-low');
    const volClass = row.vol >= 1.5 ? 'val-high' : (row.vol >= 1.0 ? 'val-med' : 'val-low');
    const trend = formatTrend(row.momentum_pct);

    let convHtml = `<div class="conviction-meter conv-low"><i class="ri-fire-fill conv-fire"></i><i class="ri-fire-fill conv-fire"></i><i class="ri-fire-fill conv-fire"></i></div>`;
    if (row.score >= 5.0) {
        convHtml = `<div class="conviction-meter conv-high"><i class="ri-fire-fill conv-fire"></i><i class="ri-fire-fill conv-fire"></i><i class="ri-fire-fill conv-fire"></i></div>`;
    } else if (row.score >= 2.0) {
        convHtml = `<div class="conviction-meter conv-med"><i class="ri-fire-fill conv-fire"></i><i class="ri-fire-fill conv-fire"></i><i class="ri-fire-fill conv-fire"></i></div>`;
    }

    const isFav = watchlist.includes(row.symbol);
    const starIcon = isFav ? 'ri-star-fill active' : 'ri-star-line';
    const favHtml = `<i class="${starIcon} star-btn" onclick="toggleWatchlist('${row.symbol}')"></i>`;

    let badge = `<span class="badge badge-neutral">NEUTRAL</span>`;
    if (row.category === 'active') badge = `<span class="badge badge-active">ACTIVE SIGNAL</span>`;
    else if (row.category === 'near') badge = `<span class="badge badge-near">NEAR MISS</span>`;
    else if (row.category === 'vol') badge = `<span class="badge badge-vol">VOL STRONG</span>`;

    let html = ``;

    if (isDetailed) {
        html += `
            <td data-label="Watch">${favHtml}</td>
            <td data-label="Symbol" class="symbol-cell">${row.symbol}</td>
            <td data-label="Conviction">${convHtml}</td>
            <td data-label="30D Vol">${fmtVol(row.total_30d_vol)}</td>
            <td data-label="Del Ratio" class="${delClass}">${row.del.toFixed(2)}x</td>
            <td data-label="Vol Ratio" class="${volClass}">${row.vol.toFixed(2)}x</td>
            <td data-label="Trend" class="${trend.cls}">${trend.text}</td>
            <td data-label="Status">${badge}</td>
        `;
    } else {
        html += `
            <td data-label="Watch">${favHtml}</td>
            <td data-label="Symbol" class="symbol-cell">${row.symbol}</td>
            <td data-label="Conviction">${convHtml}</td>
            <td data-label="30D Vol" style="font-weight:600">${fmtVol(row.total_30d_vol)}</td>
            <td data-label="30D Del">${fmtVol(row.total_30d_deliv)}</td>
            <td data-label="D0 Vol">${row.d0_vol.toLocaleString()}</td>
            <td data-label="Trend" class="${trend.cls}">${trend.text}</td>
            <td data-label="Signal">${badge}</td>
        `;
    }

    tr.innerHTML = html;
    return tr;
}

// Sorting logic
function initSorting() {
    document.querySelectorAll('th.sortable').forEach(th => {
        th.addEventListener('click', () => {
            const col = th.getAttribute('data-sort');
            if (sortCol === col) sortAsc = !sortAsc;
            else {
                sortCol = col;
                sortAsc = (col === 'symbol') ? true : false;
            }

            document.querySelectorAll('th.sortable i').forEach(i => i.className = 'ri-arrow-up-down-line');
            th.querySelector('i').className = sortAsc ? 'ri-arrow-up-line' : 'ri-arrow-down-line';

            renderDetailedTable();
        });
    });
}

function animateValue(obj, start, end, duration) {
    let startTimestamp = null;
    const step = (timestamp) => {
        if (!startTimestamp) startTimestamp = timestamp;
        const progress = Math.min((timestamp - startTimestamp) / duration, 1);
        obj.innerHTML = Math.floor(progress * (end - start) + start);
        if (progress < 1) window.requestAnimationFrame(step);
    };
    window.requestAnimationFrame(step);
}
