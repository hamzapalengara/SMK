// SMK Screener Web App Logic

const API_URL = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php?type=signals&format=json';

let globalData = [];
let currentView = 'dashboard';
let sortCol = 'score';
let sortAsc = false;

// DOM Elements
const ui = {
    apiStatus: document.getElementById('api-status'),
    statusDot: document.querySelector('.status-dot'),
    lastUpdated: document.getElementById('last-updated'),
    btnRefresh: document.getElementById('refresh-btn'),

    // KPIs
    kpiTotal: document.getElementById('kpi-total'),
    kpiActive: document.getElementById('kpi-active'),
    kpiNear: document.getElementById('kpi-near'),
    kpiVol: document.getElementById('kpi-vol'),

    // Tables
    dashboardBody: document.getElementById('dashboard-table-body'),
    detailedBody: document.getElementById('detailed-table-body'),
    searchInput: document.getElementById('table-search'),

    // Title
    pageTitle: document.getElementById('page-title')
};

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    initNavigation();
    initSorting();

    ui.btnRefresh.addEventListener('click', () => {
        ui.btnRefresh.querySelector('i').classList.add('ri-settings-4-line', 'ri-spin');
        fetchData();
    });

    ui.searchInput.addEventListener('input', renderDetailedTable);

    // Initial fetch
    fetchData();
});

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

        if (view === 'signals') ui.pageTitle.textContent = "Active Signals";
        if (view === 'near-miss') ui.pageTitle.textContent = "Near Threshold Watchlist";
        if (view === 'all-stocks') ui.pageTitle.textContent = "All Tracked Stocks";

        renderDetailedTable();
    }
}

// Data Fetching
async function fetchData() {
    try {
        ui.apiStatus.textContent = 'Fetching...';
        ui.statusDot.className = 'status-dot';

        const response = await fetch(API_URL);
        if (!response.ok) throw new Error('API Response not OK');

        const json = await response.json();

        if (json && json.data) {
            processData(json.data, json.meta);

            ui.statusDot.className = 'status-dot online';
            ui.apiStatus.textContent = 'API Connected';
        }
    } catch (err) {
        console.error("Fetch error:", err);
        ui.statusDot.className = 'status-dot offline';
        ui.apiStatus.textContent = 'Connection Failed';

        // Show error in tables
        ui.dashboardBody.innerHTML = `<tr><td colspan="5" class="text-center loading-text" style="color:var(--accent-red)">Error loading data. Using dummy data for demo purposes.</td></tr>`;

        // Fallback dummy data for visual testing if API fails (e.g. CORS block during dev)
        loadDummyData();
    } finally {
        setTimeout(() => {
            ui.btnRefresh.querySelector('i').classList.remove('ri-settings-4-line', 'ri-spin');
        }, 500);
    }
}

function processData(rawData, meta) {
    // Transform and calculate score
    globalData = rawData.map(row => {
        const del = parseFloat(row.del_ratio) || 0;
        const vol = parseFloat(row.vol_ratio) || 0;
        const active = parseInt(row.signal_active) === 1;

        // Categorize
        let category = 'neutral';
        if (active) category = 'active';
        else if (del >= 1.5 && vol >= 1.3) category = 'near';
        else if (del < 1.5 && vol >= 1.5) category = 'vol';

        return {
            symbol: row.symbol || 'UNKNOWN',
            del: del,
            vol: vol,
            score: (del * vol),
            active: active,
            category: category,
            days: parseInt(row.days_available) || 0
        };
    });

    // Sort globally by score descending
    globalData.sort((a, b) => b.score - a.score);

    if (meta && meta.trade_date) {
        ui.lastUpdated.textContent = `Market Data Date: ${meta.trade_date} | Tracked: ${globalData.length} NSE 500 Stocks`;
    }

    updateKPIs();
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

// Rendering
function renderDashboard() {
    const activeTop = globalData.filter(d => d.category === 'active').sort((a, b) => b.score - a.score).slice(0, 5);
    const nearTop = globalData.filter(d => d.category === 'near').sort((a, b) => b.score - a.score).slice(0, 3);

    // Combine for dashboard view if active < 5
    let dashData = activeTop;
    if (dashData.length < 8) {
        dashData = [...dashData, ...nearTop];
    }

    if (dashData.length === 0) {
        ui.dashboardBody.innerHTML = `<tr><td colspan="5" class="text-center loading-text">No active signals currently detected.</td></tr>`;
        return;
    }

    ui.dashboardBody.innerHTML = '';
    dashData.forEach(row => {
        ui.dashboardBody.appendChild(createRowHTML(row, false));
    });
}

function renderDetailedTable() {
    let filteredData = [...globalData];

    // Tab filter
    if (currentView === 'signals') {
        filteredData = filteredData.filter(d => d.category === 'active');
    } else if (currentView === 'near-miss') {
        filteredData = filteredData.filter(d => d.category === 'near');
    }

    // Search filter
    const term = ui.searchInput.value.toUpperCase();
    if (term) {
        filteredData = filteredData.filter(d => d.symbol.includes(term));
    }

    // Sort
    filteredData.sort((a, b) => {
        let valA = a[sortCol];
        let valB = b[sortCol];

        if (typeof valA === 'string') {
            return sortAsc ? valA.localeCompare(valB) : valB.localeCompare(valA);
        }
        return sortAsc ? valA - valB : valB - valA;
    });

    ui.detailedBody.innerHTML = '';

    if (filteredData.length === 0) {
        ui.detailedBody.innerHTML = `<tr><td colspan="6" class="text-center loading-text">No stocks match your criteria.</td></tr>`;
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

    let badge = `<span class="badge badge-neutral">NEUTRAL</span>`;
    if (row.category === 'active') badge = `<span class="badge badge-active">ACTIVE SIGNAL</span>`;
    else if (row.category === 'near') badge = `<span class="badge badge-near">NEAR MISS</span>`;
    else if (row.category === 'vol') badge = `<span class="badge badge-vol">VOL STRONG</span>`;

    let html = '';
    if (isDetailed) {
        html += `<td>${index}</td>`;
    }

    html += `
        <td class="symbol-cell">${row.symbol}</td>
        <td style="font-weight:600">${row.score.toFixed(3)}</td>
        <td class="${delClass}">${row.del.toFixed(2)}x</td>
        <td class="${volClass}">${row.vol.toFixed(2)}x</td>
        <td>${badge}</td>
    `;

    tr.innerHTML = html;
    return tr;
}

// Sorting logic
function initSorting() {
    document.querySelectorAll('th.sortable').forEach(th => {
        th.addEventListener('click', () => {
            const col = th.getAttribute('data-sort');
            if (sortCol === col) {
                sortAsc = !sortAsc;
            } else {
                sortCol = col;
                sortAsc = (col === 'symbol') ? true : false;
            }

            // Update icons
            document.querySelectorAll('th.sortable i').forEach(i => i.className = 'ri-arrow-up-down-line');
            th.querySelector('i').className = sortAsc ? 'ri-arrow-up-line' : 'ri-arrow-down-line';

            renderDetailedTable();
        });
    });
}

// Utility: Number animation
function animateValue(obj, start, end, duration) {
    let startTimestamp = null;
    const step = (timestamp) => {
        if (!startTimestamp) startTimestamp = timestamp;
        const progress = Math.min((timestamp - startTimestamp) / duration, 1);
        obj.innerHTML = Math.floor(progress * (end - start) + start);
        if (progress < 1) {
            window.requestAnimationFrame(step);
        }
    };
    window.requestAnimationFrame(step);
}

// Dummy data for testing if API unreachable initially
function loadDummyData() {
    const rawData = [
        { symbol: "RELIANCE", del_ratio: "2.5", vol_ratio: "2.1", signal_active: 1, days_available: 30 },
        { symbol: "TCS", del_ratio: "3.1", vol_ratio: "1.8", signal_active: 1, days_available: 30 },
        { symbol: "HDFCBANK", del_ratio: "1.9", vol_ratio: "1.4", signal_active: 0, days_available: 30 },
        { symbol: "INFY", del_ratio: "1.2", vol_ratio: "2.5", signal_active: 0, days_available: 30 },
        { symbol: "ITC", del_ratio: "2.1", vol_ratio: "1.6", signal_active: 1, days_available: 30 },
        { symbol: "SBIN", del_ratio: "0.8", vol_ratio: "0.9", signal_active: 0, days_available: 30 },
    ];
    processData(rawData, { trade_date: "Demo Mode" });
}
