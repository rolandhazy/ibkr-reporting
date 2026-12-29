function parseSearchQuery(query) {
    const tokens = String(query || '').split(/[\s,]+/).filter(Boolean);
    const include = [];
    const exclude = [];

    tokens.forEach(token => {
        if (token === '-') return;
        if (token.startsWith('-')) {
            const term = token.slice(1).toLocaleLowerCase();
            if (term) exclude.push(term);
        } else {
            include.push(token.toLocaleLowerCase());
        }
    });
    return { include, exclude };
}

function matchesSearch(record, terms) {
    const fields = [record.UnderlyingSymbol, record.Description, record.Theme]
        .map(value => String(value || '').toLocaleLowerCase());
    const matchesTerm = term => fields.some(field => field.includes(term));
    if (terms.exclude.some(matchesTerm)) return false;
    return terms.include.length === 0 || terms.include.some(matchesTerm);
}

function aggregateThemes(tickers) {
    const map = new Map();
    tickers.forEach(t => {
        if (!map.has(t.Theme)) {
            map.set(t.Theme, {
                Theme: t.Theme,
                TotalFifoPnl: 0,
                RealizedPnl: 0,
                UnrealizedPnl: 0,
                AssetCount: 0,
                WinningAssets: 0,
                LosingAssets: 0,
                Tickers: []
            });
        }
        const item = map.get(t.Theme);
        item.TotalFifoPnl += Number(t.TotalFifoPnl) || 0;
        item.RealizedPnl += Number(t.RealizedPnl) || 0;
        item.UnrealizedPnl += Number(t.UnrealizedPnl) || 0;
        item.AssetCount += 1;
        item.Tickers.push(t);
        if (t.TotalFifoPnl > 0) item.WinningAssets += 1;
        else if (t.TotalFifoPnl < 0) item.LosingAssets += 1;
    });

    return Array.from(map.values()).map(item => ({
        ...item,
        TotalFifoPnl: Math.round(item.TotalFifoPnl * 100) / 100,
        RealizedPnl: Math.round(item.RealizedPnl * 100) / 100,
        UnrealizedPnl: Math.round(item.UnrealizedPnl * 100) / 100
    }));
}

// Invalid, incomplete, or negative amounts disable the threshold instead of
// leaving stale filter state active. Zero is a valid threshold.
function normalizePnlThreshold(mode, amountValue, inputValid = true) {
    if (!inputValid || amountValue === null || amountValue === undefined
        || String(amountValue).trim() === '') return null;
    const amountEUR = Number(amountValue);
    if (!Number.isFinite(amountEUR) || amountEUR < 0) return null;
    return { mode: mode === 'lt' ? 'lt' : 'gt', amountEUR };
}

// Pure selection/aggregation step: no DOM access and no input mutation.
function selectDashboardData({ tickers, activeOnly, scope, searchQuery, pnlThreshold = null }) {
    if (pnlThreshold) {
        pnlThreshold = normalizePnlThreshold(
            pnlThreshold.mode, pnlThreshold.amountEUR, pnlThreshold.inputValid !== false
        );
    }
    const terms = parseSearchQuery(searchQuery);
    let eligibleTickers = [...(tickers || [])];

    // 1. Active-only filter.
    if (activeOnly) eligibleTickers = eligibleTickers.filter(t => Boolean(t.IsActive));

    // 2. View scope.
    if (scope.type === 'theme') {
        eligibleTickers = eligibleTickers.filter(t => t.Theme === scope.theme);
    }

    // 3. Search ticker, description, and theme.
    eligibleTickers = eligibleTickers.filter(t => matchesSearch(t, terms));

    // 4. Aggregate only in overview; detail views keep ticker rows.
    const displayRows = scope.type === 'overview'
        ? aggregateThemes(eligibleTickers)
        : [...eligibleTickers];

    // 5. Optional strict absolute-Net-PnL threshold on displayed rows.
    const visibleRows = pnlThreshold
        ? displayRows.filter(row => {
            const amount = Math.abs(Number(row.TotalFifoPnl) || 0);
            return pnlThreshold.mode === 'gt'
                ? amount > Number(pnlThreshold.amountEUR)
                : amount < Number(pnlThreshold.amountEUR);
        })
        : displayRows;

    // Overview rows represent all eligible ticker summaries in each retained theme.
    const representedTickers = scope.type === 'overview'
        ? visibleRows.flatMap(row => row.Tickers)
        : visibleRows;
    const sum = field => Math.round(representedTickers.reduce(
        (total, ticker) => total + (Number(ticker[field]) || 0), 0
    ) * 100) / 100;

    // Highlights describe visible display rows: themes in overview, tickers in detail.
    const sortedHighlightRows = [...visibleRows].sort(
        (a, b) => (Number(b.TotalFifoPnl) || 0) - (Number(a.TotalFifoPnl) || 0)
    );
    const bestCandidate = sortedHighlightRows[0] || null;
    const worstCandidate = sortedHighlightRows[sortedHighlightRows.length - 1] || null;
    const highlights = {
        isTheme: scope.type === 'overview',
        best: bestCandidate && Number(bestCandidate.TotalFifoPnl) > 0 ? bestCandidate : null,
        worst: worstCandidate && Number(worstCandidate.TotalFifoPnl) < 0
            && worstCandidate !== bestCandidate
            ? worstCandidate
            : null
    };
    const graphData = visibleRows.map(row => ({
        Theme: row.Theme || null,
        UnderlyingSymbol: row.UnderlyingSymbol || null,
        Description: row.Description || '',
        TotalFifoPnl: Number(row.TotalFifoPnl) || 0,
        RealizedPnl: Number(row.RealizedPnl) || 0,
        UnrealizedPnl: Number(row.UnrealizedPnl) || 0
    }));

    return {
        eligibleTickers,
        displayRows,
        visibleRows,
        representedTickers,
        kpis: {
            netFifoPnl: sum('TotalFifoPnl'),
            realizedPnl: sum('RealizedPnl'),
            unrealizedPnl: sum('UnrealizedPnl'),
            holdings: new Set(representedTickers.map(t => t.UnderlyingSymbol)).size
        },
        highlights,
        graphData
    };
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        parseSearchQuery,
        matchesSearch,
        aggregateThemes,
        normalizePnlThreshold,
        selectDashboardData
    };
}
