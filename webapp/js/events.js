(function () {
    'use strict';

    const API_BASE = 'https://lightcoral-horse-765668.hostingersite.com/api/nse.php';
    const ENDPOINTS = {
        signals: `${API_BASE}?type=event_signals&limit=100`,
        radar: `${API_BASE}?type=event_radar&limit=150`
    };

    const state = {
        signals: [],
        radar: [],
        meta: {},
        view: 'radar',
        filters: {
            search: '',
            status: 'all',
            direction: 'all',
            source: 'all'
        }
    };

    const els = {};

    document.addEventListener('DOMContentLoaded', () => {
        cacheElements();
        bindEvents();
        loadData();
    });

    function cacheElements() {
        els.refreshBtn = document.getElementById('refresh-btn');
        els.lastUpdated = document.getElementById('last-updated');
        els.apiStatus = document.getElementById('api-status');
        els.apiStatusMobile = document.getElementById('api-status-mobile');
        els.statusDotDesktop = document.getElementById('status-dot-desktop');
        els.statusDotMobile = document.getElementById('status-dot-mobile');
        els.searchInput = document.getElementById('search-input');
        els.statusFilter = document.getElementById('status-filter');
        els.directionFilter = document.getElementById('direction-filter');
        els.sourceFilter = document.getElementById('source-filter');
        els.tabs = Array.from(document.querySelectorAll('.event-tab'));
        els.signalsSection = document.getElementById('signals-section');
        els.radarSection = document.getElementById('radar-section');
        els.signalsList = document.getElementById('signals-list');
        els.radarFeed = document.getElementById('radar-feed');
        els.signalsCount = document.getElementById('signals-count');
        els.radarCount = document.getElementById('radar-count');
    }

    function bindEvents() {
        els.refreshBtn.addEventListener('click', loadData);
        els.searchInput.addEventListener('input', debounce((event) => {
            state.filters.search = event.target.value.trim().toLowerCase();
            render();
        }, 120));
        els.statusFilter.addEventListener('change', (event) => {
            setStatusFilter(event.target.value);
        });
        els.directionFilter.addEventListener('change', (event) => {
            state.filters.direction = event.target.value;
            render();
        });
        els.sourceFilter.addEventListener('change', (event) => {
            state.filters.source = event.target.value;
            render();
        });
        els.tabs.forEach((tab) => {
            tab.addEventListener('click', () => setView(tab.dataset.view));
        });
    }

    async function loadData() {
        setLoading(true);
        setStatus('loading', 'Refreshing...');
        try {
            const [signalsPayload, radarPayload] = await Promise.all([
                fetchJson(ENDPOINTS.signals),
                fetchJson(ENDPOINTS.radar)
            ]);

            state.signals = Array.isArray(signalsPayload.data) ? signalsPayload.data : [];
            state.radar = Array.isArray(radarPayload.data) ? radarPayload.data : [];
            state.meta = {
                signals: signalsPayload.meta || {},
                radar: radarPayload.meta || {}
            };

            populateSources();
            render();
            setStatus('online', 'Live');
            els.lastUpdated.textContent = `Updated ${formatDateTime(state.meta.radar.generated || state.meta.signals.generated)}`;
        } catch (error) {
            renderError(error);
            setStatus('offline', 'API unavailable');
            els.lastUpdated.textContent = 'Unable to refresh event data';
        } finally {
            setLoading(false);
        }
    }

    async function fetchJson(url) {
        const response = await fetch(url, { cache: 'no-store' });
        if (!response.ok) {
            throw new Error(`API returned ${response.status}`);
        }
        return response.json();
    }

    function setLoading(isLoading) {
        els.refreshBtn.disabled = isLoading;
        const icon = els.refreshBtn.querySelector('i');
        if (icon) {
            icon.classList.toggle('ri-loader-4-line', isLoading);
            icon.classList.toggle('ri-refresh-line', !isLoading);
        }
    }

    function setStatus(mode, label) {
        [els.apiStatus, els.apiStatusMobile].forEach((el) => {
            if (el) el.textContent = label;
        });
        [els.statusDotDesktop, els.statusDotMobile].forEach((dot) => {
            if (!dot) return;
            dot.classList.remove('online', 'offline');
            if (mode === 'online' || mode === 'offline') dot.classList.add(mode);
        });
    }

    function setStatusFilter(status) {
        state.filters.status = status;
        els.statusFilter.value = status;
        render();
    }

    function setView(view) {
        state.view = view;
        els.tabs.forEach((tab) => tab.classList.toggle('active', tab.dataset.view === view));
        els.signalsSection.classList.toggle('is-hidden', view !== 'signals');
        els.radarSection.classList.toggle('is-hidden', view !== 'radar');
    }

    function populateSources() {
        const current = els.sourceFilter.value || 'all';
        const sources = new Set();
        state.radar.forEach((row) => {
            const source = cleanText(row.source_name);
            if (source) sources.add(source);
        });
        state.signals.forEach((row) => {
            const evidence = normalizeEvidence(row.evidence);
            const source = cleanText(evidence.source_name || evidence.source);
            if (source) sources.add(source);
        });

        const options = ['<option value="all">All sources</option>']
            .concat(Array.from(sources).sort().map((source) => {
                const value = escapeHtml(source);
                return `<option value="${value}">${value}</option>`;
            }));
        els.sourceFilter.innerHTML = options.join('');
        els.sourceFilter.value = Array.from(sources).includes(current) ? current : 'all';
        state.filters.source = els.sourceFilter.value;
    }

    function render() {
        const signals = getFilteredSignals();
        const radar = getFilteredRadar();
        renderSignals(signals);
        renderRadar(radar);
        els.signalsCount.textContent = `${signals.length} matching candidate${signals.length === 1 ? '' : 's'}`;
        els.radarCount.textContent = `${radar.length} matching event${radar.length === 1 ? '' : 's'}`;
    }



    function getFilteredSignals() {
        return state.signals.filter((row) => {
            const evidence = normalizeEvidence(row.evidence);
            const text = [
                row.symbol,
                row.strategy_name,
                row.direction,
                row.signal_status,
                row.summary,
                row.why_now,
                evidence.headline,
                evidence.source_name
            ].map(cleanText).join(' ').toLowerCase();
            const status = cleanText(row.signal_status);
            const direction = cleanText(row.direction);
            const source = cleanText(evidence.source_name || evidence.source);

            return matchesText(text)
                && matchesOption(status, state.filters.status)
                && matchesOption(direction, state.filters.direction)
                && matchesOption(source, state.filters.source);
        });
    }

    function getFilteredRadar() {
        return state.radar.filter((row) => {
            const text = [
                row.symbol,
                row.event_type,
                row.direction,
                row.confirmation_status,
                row.sentiment,
                row.source_name,
                row.headline
            ].map(cleanText).join(' ').toLowerCase();
            const status = cleanText(row.confirmation_status);
            const direction = cleanText(row.direction);
            const source = cleanText(row.source_name);

            return matchesText(text)
                && matchesOption(status, state.filters.status)
                && matchesOption(direction, state.filters.direction)
                && matchesOption(source, state.filters.source);
        });
    }

    function matchesText(text) {
        return !state.filters.search || text.includes(state.filters.search);
    }

    function matchesOption(value, selected) {
        return selected === 'all' || value === selected;
    }

    function renderSignals(rows) {
        if (!rows.length) {
            els.signalsList.innerHTML = emptyState('ri-radar-line', 'No event signal candidates match the current filters.');
            return;
        }

        els.signalsList.innerHTML = rows.map((row) => {
            const evidence = normalizeEvidence(row.evidence);
            const direction = cleanText(row.direction) || 'neutral';
            const status = cleanText(row.signal_status) || 'watch';
            const headline = evidence.headline || row.summary || 'Event candidate';
            const source = evidence.source_name || evidence.source || 'Source pending';
            const sourceUrl = evidence.source_url || evidence.url || '';
            const signalTime = row.signal_dt || evidence.event_dt || evidence.published_at;

            return `
                <article class="event-card">
                    <div class="event-card-head">
                        <div class="min-w-0">
                            <div class="event-symbol-row">
                                <span class="event-symbol">${escapeHtml(row.symbol || '--')}</span>
                                ${badge(direction, direction)}
                                ${badge(status, status)}
                            </div>
                            <div class="event-strategy">${escapeHtml(titleCase(row.strategy_name || row.timeframe || 'event strategy'))}</div>
                        </div>
                        <div class="event-score">
                            <strong>${formatScore(row.context_adjusted_score || row.confidence_score)}</strong>
                            <span>Context</span>
                        </div>
                    </div>

                    <h3 class="event-title">${escapeHtml(headline)}</h3>
                    <p class="event-summary">${escapeHtml(row.summary || 'Signal candidate is waiting for price, volume, delivery, or context confirmation.')}</p>

                    <div class="event-metrics">
                        ${metric('Confidence', row.confidence_score)}
                        ${metric('Event', row.event_score)}
                        ${metric('Technical', row.technical_score)}
                        ${metric('Risk', row.risk_penalty)}
                    </div>

                    <div class="event-reason">
                        ${reasonRow('Why now', row.why_now)}
                        ${reasonRow('Fail if', row.failure_condition)}
                    </div>

                    <div class="event-card-foot">
                        <div class="event-source">
                            <div><strong>${escapeHtml(source)}</strong></div>
                            <div>${escapeHtml(formatDateTime(signalTime))}</div>
                        </div>
                        ${sourceLink(sourceUrl)}
                    </div>
                </article>
            `;
        }).join('');
    }

    function getSentimentBadge(sentiment, direction) {
        const value = cleanText(sentiment) || cleanText(direction);
        if (value === 'positive' || value === 'bullish') {
            return '<span style="background: #dcfce7; color: #166534; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600; display: inline-flex; align-items: center; gap: 4px;"><i class="ri-arrow-up-circle-fill"></i> Positive</span>';
        }
        if (value === 'negative' || value === 'bearish') {
            return '<span style="background: #fee2e2; color: #991b1b; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600; display: inline-flex; align-items: center; gap: 4px;"><i class="ri-arrow-down-circle-fill"></i> Negative</span>';
        }
        return '<span style="background: #f3f4f6; color: #4b5563; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600; display: inline-flex; align-items: center; gap: 4px;"><i class="ri-subtract-line"></i> Neutral</span>';
    }

    function renderRadar(rows) {
        if (!rows.length) {
            els.radarFeed.innerHTML = emptyState('ri-list-check-3', 'No event radar rows match the current filters.');
            return;
        }

        const dedupedRows = [];
        const seen = new Map();

        for (const row of rows) {
            const dateStr = (row.event_dt || row.feature_dt || '').split(' ')[0];
            const key = `${row.symbol}_${row.event_type}_${dateStr}`;
            
            if (!seen.has(key)) {
                seen.set(key, row);
                dedupedRows.push(row);
            } else {
                const existing = seen.get(key);
                const existingSummary = existing.summary_detailed || existing.summary || '';
                const newSummary = row.summary_detailed || row.summary || '';
                if (newSummary.length > existingSummary.length) {
                    const idx = dedupedRows.indexOf(existing);
                    if (idx > -1) {
                        dedupedRows[idx] = row;
                        seen.set(key, row);
                    }
                }
            }
        }

        const html = dedupedRows.map((row) => {
            const direction = cleanText(row.direction) || 'neutral';
            const status = cleanText(row.confirmation_status) || 'watch';
            const sourceUrl = row.source_url || '';
            const sentimentBadge = getSentimentBadge(row.sentiment, row.direction);
            const symbolText = escapeHtml(row.symbol || 'N/A');
            
            // Use daily_pct_change if available, do not fallback to price_reaction_30m to avoid confusion
            const pctVal = row.daily_pct_change !== undefined && row.daily_pct_change !== null ? row.daily_pct_change : null;
            const pctText = pctVal !== null ? formatSignedPct(pctVal) : '';
            const isPositive = pctText.includes('+');
            const isNegative = pctText.includes('-');
            const pctClass = isPositive ? 'pct-green' : (isNegative ? 'pct-red' : 'pct-neutral');

            let topPriceHtml = '';
            if (row.latest_price !== null && row.latest_price !== undefined) {
                topPriceHtml += `<span style="color: #374151; font-weight: 500; font-size: 13px;">₹${parseFloat(row.latest_price).toFixed(2)}</span>`;
                if (pctVal !== null) {
                    const arrowIcon = isPositive ? '<i class="ri-arrow-up-fill"></i>' : (isNegative ? '<i class="ri-arrow-down-fill"></i>' : '');
                    topPriceHtml += `<span class="feed-pct ${pctClass}" style="margin-left: 6px; font-size: 13px;">${pctText} ${arrowIcon}</span>`;
                }
            } else if (pctVal !== null) {
                const arrowIcon = isPositive ? '<i class="ri-arrow-up-fill"></i>' : (isNegative ? '<i class="ri-arrow-down-fill"></i>' : '');
                topPriceHtml += `<span class="feed-pct ${pctClass}" style="font-size: 13px;">${pctText} ${arrowIcon}</span>`;
            }

            return `
                <div class="feed-item" style="display:block;">
                    <div class="feed-card" style="margin-left:0; width:100%;">
                        <div class="feed-company-header" style="display:flex; align-items:center; gap:8px; margin-bottom:8px;">
                            <span style="font-size: 12px; font-weight: 700; color: var(--smk-text); background: var(--smk-bg); padding: 3px 8px; border-radius: 4px; font-family: var(--font-head); border: 1px solid var(--smk-border);">${symbolText}</span>
                            ${topPriceHtml}
                        </div>
                        <div class="feed-sentiment">${sentimentBadge}</div>
                        <div class="feed-card-header">
                            <h3 class="feed-headline">${escapeHtml(row.headline || 'Market event')}</h3>
                        </div>
                        <div class="feed-meta">
                            ${escapeHtml(formatDateTime(row.feature_dt || row.event_dt))}
                        </div>
                        <div class="feed-body">
                            <div class="feed-body-text line-clamp-2">${escapeHtml(row.summary_detailed || row.summary || row.event_type || 'Market update')}</div>
                            <button class="feed-more-btn" type="button" onclick="this.previousElementSibling.classList.toggle('line-clamp-2'); this.textContent = this.previousElementSibling.classList.contains('line-clamp-2') ? 'Read more' : 'Show less';">Read more</button>
                        </div>
                        <div class="feed-footer" style="border-top: 1px solid var(--smk-border); padding-top: 12px; margin-top: 12px;">
                            <div class="feed-actions" style="display: flex; gap: 12px; align-items: center; width: 100%; justify-content: space-between;">
                                <div class="feed-impact" title="AI Impact Score (0-10): The AI's confidence in how significantly this event will affect the stock price." style="font-size: 11px; font-weight: 600; color: var(--smk-text-2); background: var(--smk-surface-2); padding: 4px 8px; border-radius: 4px; border: 1px solid var(--smk-border); display: inline-flex; align-items: center; gap: 6px; cursor: help;">
                                    <i class="ri-flashlight-fill" style="color:var(--smk-orange); font-size: 12px;"></i> Impact: ${(row.event_signal_score * 10).toFixed(1)}
                                    <i class="ri-information-line" style="color: var(--smk-text-3); font-size: 12px;"></i>
                                </div>
                                ${sourceLink(sourceUrl)}
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }).join('');
        els.radarFeed.innerHTML = html;
    }

    function renderError(error) {
        const message = escapeHtml(error && error.message ? error.message : 'Unknown API error');
        const html = `
            <div class="event-error">
                <i class="ri-error-warning-line"></i>
                Event data could not be loaded. ${message}
            </div>
        `;
        els.signalsList.innerHTML = html;
        els.radarFeed.innerHTML = html;
        els.signalsCount.textContent = '0 matching candidates';
        els.radarCount.textContent = '0 matching events';
    }

    function metric(label, value) {
        return `
            <div class="event-metric">
                <span>${escapeHtml(label)}</span>
                <strong>${formatScore(value)}</strong>
            </div>
        `;
    }

    function reasonRow(label, value) {
        if (!value) return '';
        return `
            <div class="event-reason-row">
                <span>${escapeHtml(label)}</span>
                <p>${escapeHtml(value)}</p>
            </div>
        `;
    }

    function badge(label, tone) {
        const cleanTone = cleanText(tone) || 'neutral';
        return `<span class="event-badge ${escapeHtml(cleanTone)}">${escapeHtml(titleCase(label))}</span>`;
    }

    function sourceLink(url) {
        if (!url) {
            return '<span class="event-link" aria-hidden="true"><i class="ri-link-unlink"></i></span>';
        }
        return `
            <a class="event-link" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" aria-label="Open source">
                <i class="ri-external-link-line"></i>
            </a>
        `;
    }

    function emptyState(icon, text) {
        return `
            <div class="event-empty">
                <i class="${escapeHtml(icon)}"></i>
                ${escapeHtml(text)}
            </div>
        `;
    }

    function normalizeEvidence(evidence) {
        if (!evidence) return {};
        if (typeof evidence === 'string') {
            try {
                return JSON.parse(evidence) || {};
            } catch (error) {
                return {};
            }
        }
        return evidence;
    }

    function cleanText(value) {
        return String(value || '').trim();
    }

    function formatScore(value) {
        const number = Number(value);
        if (!Number.isFinite(number)) return '--';
        return number >= 10 ? number.toFixed(0) : number.toFixed(1);
    }

    function formatScaledScore(value) {
        const number = Number(value);
        if (!Number.isFinite(number)) return '--';
        const scaled = Math.abs(number) <= 1 ? number * 100 : number;
        return scaled >= 10 ? scaled.toFixed(0) : scaled.toFixed(1);
    }

    function formatSignedPct(value) {
        const number = Number(value);
        if (!Number.isFinite(number)) return '--';
        const sign = number > 0 ? '+' : '';
        return `${sign}${number.toFixed(2)}%`;
    }

    function formatRatio(value) {
        const number = Number(value);
        if (!Number.isFinite(number)) return '--';
        return `${number.toFixed(2)}x`;
    }

    function formatDateTime(value) {
        const text = cleanText(value);
        if (!text) return '--';
        const match = text.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/);
        if (!match) return text;
        const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
        const month = months[Number(match[2]) - 1] || match[2];
        return `${match[3]} ${month} ${match[4]}:${match[5]}`;
    }

    function titleCase(value) {
        return cleanText(value)
            .replace(/[_-]+/g, ' ')
            .replace(/\s+/g, ' ')
            .trim()
            .replace(/\w\S*/g, (word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase());
    }

    function escapeHtml(value) {
        return cleanText(value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function debounce(callback, wait) {
        let timeoutId;
        return (...args) => {
            clearTimeout(timeoutId);
            timeoutId = setTimeout(() => callback(...args), wait);
        };
    }
}());
