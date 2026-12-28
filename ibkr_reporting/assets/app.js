// Dynamic ticker dataset pointer for current time slice
let TICKER_DATA = TIME_SLICES[activeTimeSlice] ? TIME_SLICES[activeTimeSlice].tickers : [];

function switchTimeSlice(sliceKey) {
    if (!TIME_SLICES[sliceKey]) return;
    activeTimeSlice = sliceKey;

    // Update segmented button UI
    document.querySelectorAll('.slice-btn').forEach(btn => {
        btn.classList.toggle('active', btn.getAttribute('data-slice') === sliceKey);
    });

    // Switch active dataset
    TICKER_DATA = TIME_SLICES[sliceKey].tickers;

    // Update reporting period badge
    const badge = document.getElementById('reporting-period-badge');
    if (badge) {
        const p = TIME_SLICES[sliceKey].period;
        badge.innerText = p ? p : '';
        badge.style.display = p ? 'inline-block' : 'none';
    }

    refreshDataAndViews();
}

// Application State
let currentMode = 'table';         // 'table' | 'graph'
let currentGraphMeasure = 'net';   // 'net' | 'realized' | 'unrealized' | 'all'
let drilldownTheme = null;         // null (All Themes) | string (Theme Name)
let showAllTickers = false;        // Toggle between grouped themes and all ticker rows
let tickerSearchQuery = '';        // Active search filter for tickers
let pnlThresholdMode = null;       // No comparison until the user selects 'gt' or 'lt'
let pnlThresholdActive = false;    // Activated by choosing either comparison mode
let showActiveOnly = false;        // Toggle active/open positions only
let currentSelection = null;       // Canonical filtered dashboard result
let sortColumn = 'pnl';            // 'pnl' | 'realized' | 'unrealized'
let sortDirection = 'desc';        // 'desc' | 'asc'

function setSort(col) {
    if (sortColumn === col) {
        toggleSortDirection();
        return;
    }
    setSortMetric(col);
}

function setSortMetric(col) {
    if (!['pnl', 'realized', 'unrealized'].includes(col)) return;
    if (sortColumn !== col) {
        sortColumn = col;
        sortDirection = 'desc';
    }
    updateSortControls();
    refreshDataAndViews();
}

function toggleSortDirection() {
    sortDirection = sortDirection === 'desc' ? 'asc' : 'desc';
    updateSortControls();
    refreshDataAndViews();
}

function updateSortControls() {
    ['pnl', 'realized', 'unrealized'].forEach(col => {
        const btn = document.getElementById(`sort-btn-${col}`);
        const icon = document.getElementById(`sort-icon-${col}`);
        const isActive = sortColumn === col;
        if (btn) btn.classList.toggle('active', isActive);
        if (icon) icon.textContent = isActive ? (sortDirection === 'asc' ? '▲' : '▼') : '';
    });
    const mobileSelect = document.getElementById('sort-mobile-select');
    if (mobileSelect) mobileSelect.value = sortColumn;
    const directionButton = document.getElementById('sort-direction-btn');
    if (directionButton) {
        const ascending = sortDirection === 'asc';
        directionButton.textContent = ascending ? '▲' : '▼';
        directionButton.setAttribute('aria-label', `Change sort direction; currently ${ascending ? 'ascending' : 'descending'}`);
        directionButton.title = `Reverse sort direction (currently ${ascending ? 'ascending' : 'descending'})`;
    }
}

function updateGraphMeasureControls() {
    document.querySelectorAll('.graph-measure-btn[data-measure]').forEach(btn => {
        const isActive = btn.dataset.measure === currentGraphMeasure;
        btn.classList.toggle('active', isActive);
        btn.setAttribute('aria-selected', String(isActive));
    });
    const legendItems = document.getElementById('graph-legend-items');
    if (legendItems) {
        legendItems.hidden = currentGraphMeasure !== 'all';
    }
}

function setGraphMeasure(measure) {
    if (!['net', 'realized', 'unrealized', 'all'].includes(measure)) return;
    currentGraphMeasure = measure;
    if (measure !== 'all') {
        const targetSort = measure === 'net' ? 'pnl' : measure;
        if (sortColumn !== targetSort) {
            sortColumn = targetSort;
            sortDirection = 'desc';
            updateSortControls();
        }
    }
    updateGraphMeasureControls();
    if (currentMode === 'graph') {
        renderDashboard();
    }
}

function getSortIndicator(col) {
    if (sortColumn === col) {
        return `<span class="sort-indicator active">${sortDirection === 'asc' ? '▲' : '▼'}</span>`;
    }
    return `<span class="sort-indicator">↕</span>`;
}

function getAriaSort(col) {
    if (sortColumn === col) {
        return sortDirection === 'asc' ? 'ascending' : 'descending';
    }
    return 'none';
}

function sortItems(items) {
    const mult = sortDirection === 'asc' ? 1 : -1;
    return [...items].sort((a, b) => {
        let valA = 0;
        let valB = 0;
        if (sortColumn === 'realized') {
            valA = a.RealizedPnl || 0;
            valB = b.RealizedPnl || 0;
        } else if (sortColumn === 'unrealized') {
            valA = a.UnrealizedPnl || 0;
            valB = b.UnrealizedPnl || 0;
        } else {
            valA = a.TotalFifoPnl || 0;
            valB = b.TotalFifoPnl || 0;
        }
        return (valA - valB) * mult;
    });
}

function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
        {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]
    ));
}

function roundEuroValue(val) {
    const numericValue = Number(val) || 0;
    return (Math.sign(numericValue) * Math.round(Math.abs(numericValue))) || 0;
}

function formatEuroAmount(val, includeSign = false) {
    const rounded = roundEuroValue(val);
    const amount = Math.abs(rounded).toLocaleString('en-US', { maximumFractionDigits: 0 });
    if (rounded < 0) return `-€${amount}`;
    if (includeSign) return `+€${amount}`;
    return `€${amount}`;
}

function formatCurrency(val) {
    return formatEuroAmount(val, true);
}

/* Win/Loss & Realized/Unrealized Ratio Component */
function renderRatioBar(realized, unrealized, total) {
    const roundedTotal = roundEuroValue(total);
    const isPosTotal = roundedTotal >= 0;
    const posPart = (realized > 0 ? realized : 0) + (unrealized > 0 ? unrealized : 0);
    const negPart = Math.abs((realized < 0 ? realized : 0) + (unrealized < 0 ? unrealized : 0));

    let trackHtml = '';
    let label = '';
    let tooltip = '';

    if (posPart > 0 && negPart > 0) {
        const totalGross = posPart + negPart;
        const winPct = Math.round((posPart / totalGross) * 100);
        const lossPct = 100 - winPct;
        const ratio = (posPart / negPart).toFixed(1);
        tooltip = `Win/Loss Ratio: ${ratio}x • Gains: ${formatEuroAmount(posPart, true)} (${winPct}%) | Drag: ${formatEuroAmount(-negPart, false)} (${lossPct}%)`;
        trackHtml = `
            <div class="ratio-bar-seg" style="width: ${winPct}%; background: var(--color-positive);"></div>
            <div class="ratio-bar-seg" style="width: ${lossPct}%; background: var(--color-negative);"></div>
        `;
        label = `${ratio}x W/L`;
    } else if (posPart > 0) {
        const realPct = Math.round((Math.max(0, realized) / posPart) * 100);
        const unrealPct = 100 - realPct;
        tooltip = `100% Gains • Realized: ${formatEuroAmount(realized, true)} (${realPct}%) | Unrealized: ${formatEuroAmount(unrealized, true)} (${unrealPct}%)`;
        trackHtml = `
            <div class="ratio-bar-seg" style="width: ${realPct}%; background: var(--color-realized-pos);"></div>
            <div class="ratio-bar-seg" style="width: ${unrealPct}%; background: var(--color-unrealized-pos);"></div>
        `;
        label = `${realPct}% locked`;
    } else if (negPart > 0) {
        const realPct = Math.round((Math.abs(Math.min(0, realized)) / negPart) * 100);
        const unrealPct = 100 - realPct;
        tooltip = `100% Loss • Realized: ${formatEuroAmount(-Math.abs(realized), false)} (${realPct}%) | Unrealized: ${formatEuroAmount(-Math.abs(unrealized), false)} (${unrealPct}%)`;
        trackHtml = `
            <div class="ratio-bar-seg" style="width: ${realPct}%; background: var(--color-realized-neg);"></div>
            <div class="ratio-bar-seg" style="width: ${unrealPct}%; background: var(--color-unrealized-neg);"></div>
        `;
        label = `${realPct}% booked`;
    } else {
        tooltip = "No PnL recorded";
        trackHtml = `<div class="ratio-bar-seg" style="width: 100%; background: var(--border-color);"></div>`;
        label = "—";
    }

    return `
        <div class="pnl-cell-content" title="${escapeHtml(tooltip)}">
            <span class="pnl-amount ${isPosTotal ? 'positive' : 'negative'}">${formatEuroAmount(total, false)}</span>
            <div class="ratio-container">
                <div class="ratio-bar-track">
                    ${trackHtml}
                </div>
                <span class="ratio-label">${label}</span>
            </div>
        </div>
    `;
}

function updateKpis(selection) {
    const kpis = selection.kpis;
    const totalPnl = kpis.netFifoPnl;
    const totalRealized = kpis.realizedPnl;
    const totalUnrealized = kpis.unrealizedPnl;
    const totalHoldings = kpis.holdings;

    const pnlEl = document.getElementById('kpi-net-pnl');
    pnlEl.innerText = formatCurrency(totalPnl);
    pnlEl.className = "kpi-val " + (totalPnl >= 0 ? "positive" : "negative");

    const realEl = document.getElementById('kpi-realized-pnl');
    realEl.innerText = formatCurrency(totalRealized);
    realEl.className = "kpi-val " + (totalRealized >= 0 ? "positive" : "negative");

    const unrealEl = document.getElementById('kpi-unrealized-pnl');
    unrealEl.innerText = formatCurrency(totalUnrealized);
    unrealEl.className = "kpi-val " + (totalUnrealized >= 0 ? "positive" : "negative");

    const countEl = document.getElementById('kpi-holdings-count');
    countEl.innerText = `${totalHoldings}`;
}

/* View Switching (Table ⇄ Graph) */
function switchView(mode) {
    if (currentMode === mode) return;
    currentMode = mode;
    const btnTable = document.getElementById('view-btn-table');
    const btnGraph = document.getElementById('view-btn-graph');
    const tableContainer = document.getElementById('table-view-container');
    const graphContainer = document.getElementById('graph-view-container');

    if (mode === 'table') {
        btnTable.classList.add('active');
        btnGraph.classList.remove('active');
        tableContainer.style.display = 'block';
        graphContainer.style.display = 'none';
    } else {
        btnGraph.classList.add('active');
        btnTable.classList.remove('active');
        tableContainer.style.display = 'none';
        graphContainer.style.display = 'flex';
    }

    // Re-render current level (theme or ticker drilldown) synchronously in new view
    renderDashboard();

    // Graph sizing is handled after each Plotly render completes.
}

/* Drill-down Navigation Functions */
function drillDownToTheme(themeName) {
    drilldownTheme = themeName;
    renderDashboard();
}

function toggleShowAllTickers() {
    showAllTickers = !showAllTickers;
    drilldownTheme = null;
    renderDashboard();
}

function drillUpToThemes() {
    showAllTickers = false;
    drilldownTheme = null;
    renderDashboard();
}

/* Ticker Search Handling */
function handleTickerSearch(val) {
    tickerSearchQuery = val.trim();
    const clearBtn = document.getElementById('search-clear-btn');
    if (clearBtn) {
        clearBtn.style.display = tickerSearchQuery.length > 0 ? 'inline-block' : 'none';
    }
    renderDashboard();
}

function syncPnlThresholdModeButtons() {
    ['gt', 'lt'].forEach(mode => {
        const button = document.getElementById(`pnl-threshold-mode-${mode}`);
        if (!button) return;
        const selected = pnlThresholdActive && pnlThresholdMode === mode;
        button.classList.toggle('active', selected);
        button.setAttribute('aria-pressed', String(selected));
    });
    const control = document.querySelector('.pnl-threshold-control');
    if (control) control.classList.toggle('enabled', pnlThresholdActive);
}

function setPnlThresholdMode(mode) {
    if (mode !== 'lt' && mode !== 'gt') return;
    if (pnlThresholdActive && pnlThresholdMode === mode) {
        pnlThresholdMode = null;
        pnlThresholdActive = false;
    } else {
        pnlThresholdMode = mode;
        pnlThresholdActive = true;
    }
    syncPnlThresholdModeButtons();
    renderDashboard();
}

function handlePnlThresholdChange() {
    const amountInput = document.getElementById('pnl-threshold-amount');
    if (amountInput) {
        const valueIsEmpty = amountInput.value.trim() === '';
        amountInput.setAttribute('aria-invalid', String(
            !valueIsEmpty && (!amountInput.validity.valid
                || normalizePnlThreshold(pnlThresholdMode, amountInput.value) === null)
        ));
    }
    renderDashboard();
}

function getPnlThreshold() {
    const amountInput = document.getElementById('pnl-threshold-amount');
    if (!pnlThresholdActive || !pnlThresholdMode || !amountInput) return null;
    return normalizePnlThreshold(
        pnlThresholdMode,
        amountInput.value,
        amountInput.value.trim() === '' || amountInput.validity.valid
    );
}

function clearTickerSearch() {
    tickerSearchQuery = '';
    const input = document.getElementById('ticker-search');
    if (input) input.value = '';
    const clearBtn = document.getElementById('search-clear-btn');
    if (clearBtn) clearBtn.style.display = 'none';
    renderDashboard();
}

function toggleActiveFilter(isActive) {
    showActiveOnly = isActive;
    refreshDataAndViews();
}

/* Performer Highlights */
function renderPerformerHighlights(selection) {
    const highlights = selection.highlights;
    const container = document.getElementById('performer-highlights');
    if (!highlights || (!highlights.best && !highlights.worst)) {
        container.innerHTML = '';
        return;
    }

    let html = '';
    const labelFor = row => highlights.isTheme ? row.Theme : row.UnderlyingSymbol;
    if (highlights.best) {
        const best = highlights.best;
        html += `
            <div class="performer-badge best" title="${escapeHtml(best.Description || best.Theme || '')}">
                <span class="performer-label">Best:</span>
                <strong>${escapeHtml(labelFor(best))}</strong>
                <span class="performer-value">(${formatCurrency(best.TotalFifoPnl)})</span>
            </div>
        `;
    }

    if (highlights.worst) {
        const worst = highlights.worst;
        html += `
            <div class="performer-badge worst" title="${escapeHtml(worst.Description || worst.Theme || '')}">
                <span class="performer-label">Worst:</span>
                <strong>${escapeHtml(labelFor(worst))}</strong>
                <span class="performer-value">(${formatCurrency(worst.TotalFifoPnl)})</span>
            </div>
        `;
    }

    container.innerHTML = html;
}

/* Master Render Controller */
function renderDashboard() {
    const tableContainer = document.getElementById('table-view-container');
    if (tableContainer) tableContainer.scrollTop = 0;
    const scope = showAllTickers
        ? { type: 'portfolio' }
        : drilldownTheme
            ? { type: 'theme', theme: drilldownTheme }
            : { type: 'overview' };
    currentSelection = selectDashboardData({
        tickers: TICKER_DATA,
        activeOnly: showActiveOnly,
        scope,
        searchQuery: tickerSearchQuery,
        pnlThreshold: getPnlThreshold()
    });
    const selection = currentSelection;
    updateKpis(selection);
    renderPerformerHighlights(selection);

    const backBtn = document.getElementById('btn-back-to-themes');
    const titleEl = document.getElementById('current-view-title');
    const clickHint = document.getElementById('chart-click-hint');

    const showAllButton = document.getElementById('show-all-tickers-btn');
    if (scope.type === 'overview') {
        backBtn.style.display = 'none';
        if (showAllButton) showAllButton.style.display = 'inline-flex';
        titleEl.innerHTML = `<span>Themes</span>`;
        clickHint.style.display = 'inline-flex';

        if (currentMode === 'table') renderThemesTable(selection);
        else renderThemesGraph(selection);
        return;
    }

    backBtn.style.display = 'inline-flex';
    if (showAllButton) showAllButton.style.display = scope.type === 'portfolio' ? 'none' : 'inline-flex';
    clickHint.style.display = 'none';
    if (scope.type === 'portfolio') {
        titleEl.innerHTML = `<span>All tickers</span>`;
        if (currentMode === 'table') renderTickersTable(selection, true);
        else renderTickersGraph(selection);
    } else {
        titleEl.innerHTML = `<span>${escapeHtml(drilldownTheme)}</span>`;
        if (currentMode === 'table') renderTickersTable(selection, false);
        else renderTickersGraph(selection);
    }
}

/* Table Rendering: Themes Overview */
function renderThemesTable(selection) {
    const themeRows = sortItems(selection.visibleRows);
    const thead = document.getElementById('table-head');
    const tbody = document.getElementById('table-body');

    thead.innerHTML = `
        <tr>
            <th class="col-theme">Theme</th>
            <th class="col-assets" style="text-align:center;">Assets</th>
            <th class="num col-hide-mobile col-realized sortable-th" data-sort="realized" aria-sort="${getAriaSort('realized')}" title="Sort by Realized PnL">Realized ${getSortIndicator('realized')}</th>
            <th class="num col-hide-mobile col-unrealized sortable-th" data-sort="unrealized" aria-sort="${getAriaSort('unrealized')}" title="Sort by Unrealized PnL">Unrealized ${getSortIndicator('unrealized')}</th>
            <th class="num col-pnl sortable-th" data-sort="pnl" aria-sort="${getAriaSort('pnl')}" title="Sort by Net FIFO PnL">Net PnL ${getSortIndicator('pnl')}</th>
        </tr>
    `;

    if (!themeRows || themeRows.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted); padding:28px 10px;">No themes found.</td></tr>`;
        return;
    }

    let rowsHtml = '';
    themeRows.forEach(row => {
        const pnl = row.TotalFifoPnl;
        const indicatorColor = pnl >= 0 ? "var(--color-positive)" : "var(--color-negative)";
        const ratioHtml = renderRatioBar(row.RealizedPnl, row.UnrealizedPnl, pnl);

        const themeLabel = escapeHtml(row.Theme);

        rowsHtml += `
            <tr class="interactive-row" data-drill-theme="${themeLabel}">
                <td class="col-theme">
                    <div class="theme-name-cell" title="${themeLabel}">
                        <span class="theme-indicator" style="background: ${indicatorColor};"></span>
                        <span class="theme-label-text">${themeLabel}</span>
                        <span class="drilldown-hint">View Tickers →</span>
                    </div>
                </td>
                <td class="col-assets" style="text-align:center;"><span class="badge neutral" title="${row.WinningAssets} winning / ${row.LosingAssets} losing assets">${row.AssetCount}</span></td>
                <td class="num col-hide-mobile col-realized">${formatEuroAmount(row.RealizedPnl)}</td>
                <td class="num col-hide-mobile col-unrealized">${formatEuroAmount(row.UnrealizedPnl)}</td>
                <td class="num col-pnl">${ratioHtml}</td>
            </tr>
        `;
    });
    tbody.innerHTML = rowsHtml;
}

/* Table Rendering: Ticker Drilldown */
function renderTickersTable(selection, showThemeColumn = false) {
    const tickers = sortItems(selection.visibleRows);
    const thead = document.getElementById('table-head');
    const tbody = document.getElementById('table-body');

    thead.innerHTML = `
        <tr>
            <th class="col-ticker">Ticker</th>
            <th class="col-desc">Description</th>
            ${showThemeColumn ? '<th class="col-theme-tag">Theme</th>' : ''}
            <th class="num col-hide-mobile col-realized sortable-th" data-sort="realized" aria-sort="${getAriaSort('realized')}" title="Sort by Realized PnL">Realized ${getSortIndicator('realized')}</th>
            <th class="num col-hide-mobile col-unrealized sortable-th" data-sort="unrealized" aria-sort="${getAriaSort('unrealized')}" title="Sort by Unrealized PnL">Unrealized ${getSortIndicator('unrealized')}</th>
            <th class="num col-pnl sortable-th" data-sort="pnl" aria-sort="${getAriaSort('pnl')}" title="Sort by Net FIFO PnL">Net PnL ${getSortIndicator('pnl')}</th>
        </tr>
    `;

    if (!tickers || tickers.length === 0) {
        const colSpan = showThemeColumn ? 6 : 5;
        tbody.innerHTML = `<tr><td colspan="${colSpan}" style="text-align:center; color:var(--text-muted); padding:28px 10px;">No tickers match the criteria.</td></tr>`;
        return;
    }

    let rowsHtml = '';
    tickers.forEach(t => {
        const pnl = t.TotalFifoPnl;
        const ticker = escapeHtml(t.UnderlyingSymbol);
        const desc = escapeHtml(t.Description);
        const activeDot = t.IsActive ? `<span class="active-dot" title="Active open position"></span>` : '';
        const ratioHtml = renderRatioBar(t.RealizedPnl, t.UnrealizedPnl, pnl);
        const tickerTooltip = desc ? `${ticker} — ${desc}` : ticker;
        const themeName = escapeHtml(t.Theme);
        const themeTag = showThemeColumn && t.Theme
            ? `<td class="col-theme-tag"><span class="theme-pill-tag" data-drill-theme="${themeName}" title="${themeName}">${themeName}</span></td>`
            : '';

        rowsHtml += `
            <tr>
                <td class="col-ticker">
                    <div class="ticker-cell-content">
                        ${activeDot}
                        <span class="ticker-pill" title="${tickerTooltip}">${ticker}</span>
                    </div>
                </td>
                <td class="col-desc"><div class="subtable-desc" title="${desc}">${desc}</div></td>
                ${themeTag}
                <td class="num col-hide-mobile col-realized">${formatEuroAmount(t.RealizedPnl)}</td>
                <td class="num col-hide-mobile col-unrealized">${formatEuroAmount(t.UnrealizedPnl)}</td>
                <td class="num col-pnl">${ratioHtml}</td>
            </tr>
        `;
    });

    tbody.innerHTML = rowsHtml;
}

function renderPlotlyChart(container, traces, layout, config) {
    const renderPromise = container.classList.contains('js-plotly-plot')
        ? Plotly.react(container, traces, layout, config)
        : Plotly.newPlot(container, traces, layout, config);
    return renderPromise.then(() => {
        if (container.isConnected && container.classList.contains('js-plotly-plot')) {
            Plotly.Plots.resize(container);
        }
    });
}

/* Shared Plotly Horizontal PnL Bar + Net Diamond Chart */
function renderPnlBarChart(container, rows, options) {
    const {
        emptyMessage,
        isThemeOverview,
        getYName,
        desktopLeftMargin,
        mobileLeftMargin,
        includeDescription,
        onRendered
    } = options;

    if (!rows || rows.length === 0) {
        container.classList.remove('is-theme-overview');
        if (window.Plotly) Plotly.purge(container);
        container.innerHTML = `<div style="color: var(--text-muted); padding: 40px; text-align: center; font-size: 13px;">${emptyMessage}</div>`;
        return;
    }

    container.classList.toggle('is-theme-overview', Boolean(isThemeOverview));

    // Reverse for top-down descending visual hierarchy
    const dataToChart = [...rows].reverse();
    const yNames = dataToChart.map(getYName);
    const realized = dataToChart.map(t => roundEuroValue(t.RealizedPnl));
    const unrealized = dataToChart.map(t => roundEuroValue(t.UnrealizedPnl));
    const net = dataToChart.map(t => roundEuroValue(t.TotalFifoPnl));
    const descriptions = includeDescription ? dataToChart.map(t => t.Description || '') : yNames;
    const isLight = document.documentElement.getAttribute('data-theme') === 'light';
    const textColor = isLight ? '#0f172a' : '#f8fafc';
    const gridColor = isLight ? '#e2e8f0' : '#1e293b';
    const isMobile = window.innerWidth <= 640;
    const leftMargin = isMobile ? mobileLeftMargin : desktopLeftMargin;
    const rightMargin = isMobile ? 12 : 25;

    const showBottomAxis = dataToChart.length >= 10;
    let traces = [];
    let barmode = 'relative';

    if (currentGraphMeasure === 'all') {
        const hoverPrefix = includeDescription ? '<b>%{y}</b> (%{customdata})' : '%{y}';
        const traceRealized = {
            x: realized,
            y: yNames,
            name: 'Realized PnL',
            type: 'bar',
            orientation: 'h',
            marker: {
                color: realized.map(v => v >= 0 ? '#16a34a' : '#dc2626'),
                opacity: 0.85
            },
            ...(includeDescription ? { customdata: descriptions } : {}),
            hovertemplate: `${hoverPrefix}<br>Realized: €%{x:,.0f}<extra></extra>`
        };

        const traceUnrealized = {
            x: unrealized,
            y: yNames,
            name: 'Unrealized PnL',
            type: 'bar',
            orientation: 'h',
            marker: {
                color: unrealized.map(v => v >= 0 ? '#4ade80' : '#f87171'),
                opacity: 0.75
            },
            ...(includeDescription ? { customdata: descriptions } : {}),
            hovertemplate: `${hoverPrefix}<br>Unrealized: €%{x:,.0f}<extra></extra>`
        };

        const traceNet = {
            x: net,
            y: yNames,
            name: 'Net PnL',
            type: 'scatter',
            mode: 'markers',
            marker: {
                symbol: 'diamond',
                size: 8,
                color: net.map(v => v >= 0 ? '#10b981' : '#f43f5e'),
                line: { color: isLight ? '#ffffff' : '#0b1120', width: 1 }
            },
            ...(includeDescription ? { customdata: descriptions } : {}),
            hovertemplate: `${hoverPrefix}<br><b>Net PnL: €%{x:,.0f}</b><extra></extra>`
        };
        traces = [traceRealized, traceUnrealized, traceNet];
    } else {
        barmode = 'group';
        const measureConfig = {
            net: { label: 'Net PnL', values: net, pos: '#10b981', neg: '#f43f5e' },
            realized: { label: 'Realized PnL', values: realized, pos: '#16a34a', neg: '#dc2626' },
            unrealized: { label: 'Unrealized PnL', values: unrealized, pos: '#4ade80', neg: '#f87171' }
        }[currentGraphMeasure];
        const totalAbs = measureConfig.values.reduce((acc, v) => acc + Math.abs(v), 0);
        const singleCustomdata = measureConfig.values.map((val, idx) => {
            const share = totalAbs > 0 ? `${((Math.abs(val) / totalAbs) * 100).toFixed(1)}%` : '0.0%';
            return [descriptions[idx], share];
        });
        const hoverPrefix = includeDescription ? '<b>%{y}</b> (%{customdata[0]})' : '%{y}';
        traces = [{
            x: measureConfig.values,
            y: yNames,
            name: measureConfig.label,
            type: 'bar',
            orientation: 'h',
            marker: {
                color: measureConfig.values.map(v => v >= 0 ? measureConfig.pos : measureConfig.neg),
                opacity: 0.9
            },
            customdata: singleCustomdata,
            hovertemplate: `${hoverPrefix}<br><b>${measureConfig.label}: €%{x:,.0f}</b> (%{customdata[1]} of gross attribution)<extra></extra>`
        }];
    }

    // Always show top x-axis; keep bottom x-axis only for >= 10 rows
    if (showBottomAxis) {
        traces.push({
            x: [0],
            y: [yNames[0]],
            xaxis: 'x2',
            type: 'scatter',
            mode: 'markers',
            marker: { opacity: 0, size: 0 },
            hoverinfo: 'skip',
            showlegend: false
        });
    }

    const xAxisBase = {
        gridcolor: gridColor,
        zerolinecolor: isLight ? '#94a3b8' : '#475569',
        zerolinewidth: 1.5,
        tickfont: { color: textColor, family: 'JetBrains Mono', size: isMobile ? 9 : 10 },
        tickprefix: '€',
        tickformat: ',.0f'
    };

    const layout = {
        barmode,
        autosize: true,
        height: Math.max(isMobile ? 440 : 480, dataToChart.length * (isMobile ? 26 : 30) + (showBottomAxis ? 90 : 70)),
        margin: { l: leftMargin, r: rightMargin, t: 32, b: showBottomAxis ? 30 : 14 },
        paper_bgcolor: 'transparent',
        plot_bgcolor: 'transparent',
        font: { family: 'Inter', color: textColor, size: 11 },
        showlegend: false,
        xaxis: showBottomAxis ? xAxisBase : { ...xAxisBase, side: 'top' },
        ...(showBottomAxis ? {
            xaxis2: {
                ...xAxisBase,
                overlaying: 'x',
                side: 'top',
                matches: 'x',
                showgrid: false,
                zeroline: false
            }
        } : {}),
        yaxis: {
            tickfont: { color: textColor, family: 'JetBrains Mono', size: isMobile ? 10 : 11, weight: 600 },
            automargin: true,
            autorange: false,
            range: [-0.6, dataToChart.length - 0.4],
            fixedrange: true
        },
        hoverlabel: {
            bgcolor: isLight ? '#ffffff' : '#1e293b',
            bordercolor: isLight ? '#cbd5e1' : '#334155',
            font: { color: textColor, family: 'JetBrains Mono', size: 11 }
        }
    };

    const config = {
        responsive: true,
        displayModeBar: false
    };

    renderPlotlyChart(container, traces, layout, config).then(() => {
        if (onRendered) onRendered(container);
    });
}

/* Graph Rendering: Themes Overview */
function renderThemesGraph(selection) {
    if (currentMode !== 'graph') return;
    const graphData = sortItems(selection.graphData);
    const container = document.getElementById('main-chart');

    renderPnlBarChart(container, graphData, {
        emptyMessage: 'No themes data to display.',
        isThemeOverview: true,
        getYName: t => t.Theme,
        desktopLeftMargin: 85,
        mobileLeftMargin: 70,
        includeDescription: false,
        onRendered: (el) => {
            // Make theme labels (y-axis tick texts) direct click & touch drilldown triggers
            const yTicks = el.querySelectorAll('.ytick text');
            yTicks.forEach(tick => {
                tick.style.cursor = 'pointer';
                tick.style.pointerEvents = 'all';

                const handleThemeClick = (e) => {
                    e.stopPropagation();
                    e.preventDefault();
                    const themeName = tick.textContent.trim();
                    if (themeName) {
                        drillDownToTheme(themeName);
                    }
                };

                tick.onclick = handleThemeClick;
                tick.ontouchend = handleThemeClick;
            });

            // Also support clicking the bars as secondary trigger
            if (el.removeAllListeners) {
                el.removeAllListeners('plotly_click');
            }
            el.on('plotly_click', (data) => {
                if (!data || !data.points || data.points.length === 0) return;
                const clickedTheme = data.points[0].y;
                if (clickedTheme) {
                    drillDownToTheme(clickedTheme);
                }
            });
        }
    });
}

/* Graph Rendering: Ticker Drilldown */
function renderTickersGraph(selection) {
    if (currentMode !== 'graph') return;
    const tickers = sortItems(selection.graphData);
    const container = document.getElementById('main-chart');

    renderPnlBarChart(container, tickers, {
        emptyMessage: 'No tickers data to display.',
        isThemeOverview: false,
        getYName: t => t.UnderlyingSymbol,
        desktopLeftMargin: 68,
        mobileLeftMargin: 50,
        includeDescription: true,
        onRendered: (el) => {
            if (el.removeAllListeners) {
                el.removeAllListeners('plotly_click');
            }
        }
    });
}

/* Light / Dark Mode Handling */
function initThemeMode() {
    const saved = localStorage.getItem('ibkr_theme_mode');
    if (saved) {
        applyThemeMode(saved);
    } else if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
        applyThemeMode('light');
    } else {
        applyThemeMode('dark');
    }

    if (window.matchMedia) {
        window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', e => {
            if (!localStorage.getItem('ibkr_theme_mode')) {
                applyThemeMode(e.matches ? 'light' : 'dark');
            }
        });
    }
}

function toggleThemeMode() {
    const current = document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
    const target = current === 'dark' ? 'light' : 'dark';
    applyThemeMode(target);
    localStorage.setItem('ibkr_theme_mode', target);
}

function applyThemeMode(mode) {
    const icon = document.getElementById('theme-toggle-icon');
    const label = document.getElementById('theme-toggle-label');

    if (mode === 'light') {
        document.documentElement.setAttribute('data-theme', 'light');
        if (icon) icon.innerText = '🌙';
        if (label) label.innerText = 'Dark';
    } else {
        document.documentElement.removeAttribute('data-theme');
        if (icon) icon.innerText = '☀️';
        if (label) label.innerText = 'Light';
    }

    if (currentMode === 'graph') {
        renderDashboard();
    }
}

/* Master Refresh Function */
function refreshDataAndViews() {
    const activeCountTag = document.getElementById('active-count-tag');
    if (activeCountTag) {
        activeCountTag.innerText = TICKER_DATA.filter(t => t.IsActive).length;
    }
    renderDashboard();
}

function bindDashboardEvents() {
    const sliceSwitcher = document.getElementById('time-slice-switcher');
    if (sliceSwitcher) {
        sliceSwitcher.addEventListener('click', (e) => {
            const btn = e.target.closest('.slice-btn[data-slice]');
            if (btn) switchTimeSlice(btn.dataset.slice);
        });
    }

    const activeFilter = document.getElementById('active-filter-checkbox');
    if (activeFilter) {
        activeFilter.addEventListener('change', () => toggleActiveFilter(activeFilter.checked));
    }

    const themeToggle = document.getElementById('theme-toggle-btn');
    if (themeToggle) {
        themeToggle.addEventListener('click', toggleThemeMode);
    }

    const viewSwitcher = document.querySelector('.view-switcher');
    if (viewSwitcher) {
        viewSwitcher.addEventListener('click', (e) => {
            const btn = e.target.closest('.view-btn[data-view]');
            if (btn) switchView(btn.dataset.view);
        });
    }

    const backBtn = document.getElementById('btn-back-to-themes');
    if (backBtn) {
        backBtn.addEventListener('click', drillUpToThemes);
    }

    const showAllBtn = document.getElementById('show-all-tickers-btn');
    if (showAllBtn) {
        showAllBtn.addEventListener('click', toggleShowAllTickers);
    }

    const searchInput = document.getElementById('ticker-search');
    if (searchInput) {
        searchInput.addEventListener('input', () => handleTickerSearch(searchInput.value));
    }

    const clearBtn = document.getElementById('search-clear-btn');
    if (clearBtn) {
        clearBtn.addEventListener('click', clearTickerSearch);
    }

    const thresholdGroup = document.querySelector('.threshold-mode-group');
    if (thresholdGroup) {
        thresholdGroup.addEventListener('click', (e) => {
            const btn = e.target.closest('.threshold-mode-btn[data-threshold-mode]');
            if (btn) setPnlThresholdMode(btn.dataset.thresholdMode);
        });
    }

    const thresholdAmount = document.getElementById('pnl-threshold-amount');
    if (thresholdAmount) {
        thresholdAmount.addEventListener('input', handlePnlThresholdChange);
    }

    const sortGroup = document.querySelector('.sort-btn-group');
    if (sortGroup) {
        sortGroup.addEventListener('click', (e) => {
            const btn = e.target.closest('.sort-pill-btn[data-sort]');
            if (btn) setSort(btn.dataset.sort);
        });
    }

    const sortMobileSelect = document.getElementById('sort-mobile-select');
    if (sortMobileSelect) {
        sortMobileSelect.addEventListener('change', () => setSortMetric(sortMobileSelect.value));
    }

    const sortDirBtn = document.getElementById('sort-direction-btn');
    if (sortDirBtn) {
        sortDirBtn.addEventListener('click', toggleSortDirection);
    }

    const graphMeasureGroup = document.getElementById('graph-measure-group');
    if (graphMeasureGroup) {
        graphMeasureGroup.addEventListener('click', (e) => {
            const btn = e.target.closest('.graph-measure-btn[data-measure]');
            if (btn) setGraphMeasure(btn.dataset.measure);
        });
    }

    const mainTable = document.getElementById('main-table');
    if (mainTable) {
        mainTable.addEventListener('click', (e) => {
            const sortTh = e.target.closest('th.sortable-th[data-sort]');
            if (sortTh) {
                setSort(sortTh.dataset.sort);
                return;
            }
            const pillTag = e.target.closest('.theme-pill-tag[data-drill-theme]');
            if (pillTag) {
                e.stopPropagation();
                drillDownToTheme(pillTag.dataset.drillTheme);
                return;
            }
            const rowEl = e.target.closest('tr.interactive-row[data-drill-theme]');
            if (rowEl) {
                drillDownToTheme(rowEl.dataset.drillTheme);
            }
        });
    }
}

// Handle responsive chart resize via ResizeObserver with debounced window resize fallback
let resizeTimer;
window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
        if (currentMode === 'graph' && window.Plotly) {
            requestAnimationFrame(() => {
                Plotly.Plots.resize('main-chart');
            });
        }
    }, 120);
});

if (window.ResizeObserver) {
    const chartWrapper = document.querySelector('.chart-wrapper');
    if (chartWrapper) {
        const observer = new ResizeObserver(() => {
            if (currentMode === 'graph' && window.Plotly) {
                requestAnimationFrame(() => {
                    Plotly.Plots.resize('main-chart');
                });
            }
        });
        observer.observe(chartWrapper);
    }
}

// Initialization
window.addEventListener('DOMContentLoaded', () => {
    try {
        bindDashboardEvents();
        updateGraphMeasureControls();
        initThemeMode();
        refreshDataAndViews();
    } catch (error) {
        console.error('Report initialization failed:', error);
        const errorEl = document.getElementById('kpi-error');
        if (errorEl) errorEl.hidden = false;
    }
});
