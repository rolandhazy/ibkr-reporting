from pathlib import Path
import pandas as pd
import pytest

from ibkr_reporting.report_generator import generate_html_report

pytestmark = pytest.mark.browser

MOCK_PLOTLY_JS = """
window.__plotlyRenders = [];
window.Plotly = {
  newPlot(el, traces, layout, config) {
    el.classList.add('js-plotly-plot');
    window.__plotlyRenders.push({
      elId: el.id,
      traces: JSON.parse(JSON.stringify(traces)),
      layout: JSON.parse(JSON.stringify(layout))
    });
    el.__handlers = {};
    el.on = (ev, cb) => { el.__handlers[ev] = cb; };
    el.removeAllListeners = () => { el.__handlers = {}; };
    return Promise.resolve(el);
  },
  react(el, traces, layout, config) {
    return window.Plotly.newPlot(el, traces, layout, config);
  },
  purge(el) {
    if (el) {
      el.classList.remove('js-plotly-plot');
      el.innerHTML = '';
    }
  },
  Plots: { resize() {} }
};
"""


def _build_fixture_dataframe() -> pd.DataFrame:
    rows = []
    themes = [
        ("AI Infrastructure & Cloud Photonics", "NVDA", "NVIDIA Corp Very Long Silicon Description", 2400.0, 1100.0, 1300.0),
        ("AI Infrastructure & Cloud Photonics", "AVGO", "Broadcom Inc Networking & Custom Accelerators", -300.0, -450.0, 150.0),
        ("Semiconductors & Lithography Equipment", "ASML", "ASML Holding NV EUV Lithography Systems", 1800.0, 1800.0, 0.0),
        ("Cybersecurity & Identity Platform", "CRWD", "CrowdStrike Holdings Inc Endpoint Protection", 950.0, 200.0, 750.0),
        ("Biotechnology & Oncology Therapeutics", "LLY", "Eli Lilly and Company Metabolic Portfolio", -1200.0, -700.0, -500.0),
        ("Energy Transition & Grid Storage", "ETN", "Eaton Corporation plc Power Management", 650.0, 150.0, 500.0),
        ("Aerospace & Defense Systems", "RTX", "RTX Corporation Missiles and Avionics", 420.0, 420.0, 0.0),
        ("Industrial Automation & Robotics", "ISRG", "Intuitive Surgical Inc Robotic Systems", 510.0, 10.0, 500.0),
        ("Financial Infrastructure & Payments", "BRK.B", "Berkshire Hathaway Inc Class B", 310.0, 110.0, 200.0),
        ("Consumer Platforms & E-Commerce", "AMZN", "Amazon.com Inc Retail and Cloud", 890.0, 390.0, 500.0),
        ("Healthcare Diagnostics & Devices", "TMO", "Thermo Fisher Scientific Inc", -140.0, 60.0, -200.0),
        ("Software & Enterprise Cloud", "MSFT", "Microsoft Corporation Cloud Services", 1450.0, 450.0, 1000.0),
        ("Metals & Critical Materials", "FCX", "Freeport-McMoRan Inc Copper Mining", 220.0, 220.0, 0.0),
        ("European Luxury & Apparel", "MC.PA", "LVMH Moet Hennessy Louis Vuitton", -410.0, -110.0, -300.0),
        ("FX & Cash", "USD.HUF", "US Dollar / Hungarian Forint FX Position", 175.0, 90.0, 40.0),
    ]
    for theme, sym, desc, net, realized, unrealized in themes:
        rows.append(
            {
                "Theme": theme,
                "Symbol": sym,
                "UnderlyingSymbol": sym,
                "Description": desc,
                "TotalFifoPnl": net,
                "TotalRealizedPnl": realized,
                "TotalUnrealizedPnl": unrealized,
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture
def report_url(tmp_path: Path) -> str:
    df_ytd = _build_fixture_dataframe()
    df_7d = df_ytd.iloc[:4].copy()
    output = tmp_path / "browser_report.html"
    generate_html_report(
        {
            "7d": {"label": "7D", "title": "Last 7 Days", "period": "7D", "df": df_7d},
            "ytd": {"label": "YTD", "title": "Year-to-Date", "period": "YTD", "df": df_ytd},
        },
        output_path=str(output),
        default_slice="ytd",
    )
    return output.as_uri()


@pytest.fixture(scope="module")
def browser_instance():
    playwright_sync = pytest.importorskip("playwright.sync_api")
    with playwright_sync.sync_playwright() as p:
        exe = Path(p.chromium.executable_path)
        if not exe.exists():
            pytest.skip(f"Playwright Chromium binary not found at {exe}")
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


def _open_offline_page(browser, report_url: str, width: int, height: int):
    context = browser.new_context(viewport={"width": width, "height": height})
    page = context.new_page()

    def handle_route(route):
        url = route.request.url
        if url.startswith("file://") or url.startswith("about:"):
            route.continue_()
        elif "cdn.plot.ly" in url:
            route.fulfill(status=200, content_type="application/javascript", body=MOCK_PLOTLY_JS)
        else:
            route.abort()

    page.route("**/*", handle_route)
    page.goto(report_url, wait_until="domcontentloaded")
    page.wait_for_selector("#main-table tbody tr")
    return context, page


def test_browser_kpis_tooltips_and_drilldown_flow(browser_instance, report_url):
    context, page = _open_offline_page(browser_instance, report_url, 1280, 800)
    try:
        assert page.locator("#kpi-net-pnl").inner_text() == "+€7,725"
        assert page.locator("#kpi-realized-pnl").inner_text() == "+€3,740"
        assert page.locator("#kpi-unrealized-pnl").inner_text() == "+€3,940"
        assert page.locator("#kpi-holdings-count").inner_text() == "15"

        first_theme = page.locator(".theme-name-cell").first
        assert first_theme.get_attribute("title") == "AI Infrastructure & Cloud Photonics"
        overflow_style = page.evaluate(
            "getComputedStyle(document.querySelector('.theme-label-text')).textOverflow"
        )
        assert overflow_style == "ellipsis"

        # Drill into AI Infrastructure theme and confirm live DOM KPI update.
        page.locator('tr.interactive-row[data-drill-theme="AI Infrastructure & Cloud Photonics"]').click()
        assert page.locator("#btn-back-to-themes").is_visible()
        assert page.locator("#current-view-title").inner_text().strip() == "AI Infrastructure & Cloud Photonics"
        assert page.locator("#kpi-net-pnl").inner_text() == "+€2,100"
        assert page.locator("#kpi-realized-pnl").inner_text() == "+€650"
        assert page.locator("#kpi-unrealized-pnl").inner_text() == "+€1,450"
        assert page.locator("#kpi-holdings-count").inner_text() == "2"

        ticker_pill = page.locator(".ticker-pill").first
        assert ticker_pill.get_attribute("title") == "NVDA — NVIDIA Corp Very Long Silicon Description"

        # Switch to All tickers, test search + Active + |Net| > 1000 filter KPI updates.
        page.locator("#show-all-tickers-btn").click()
        assert page.locator("#current-view-title").inner_text().strip() == "All tickers"
        assert page.locator("#kpi-holdings-count").inner_text() == "15"
        assert page.locator(".theme-pill-tag").first.get_attribute("title")

        page.locator("#pnl-threshold-mode-gt").click()
        assert page.locator("#kpi-holdings-count").inner_text() == "4"
        assert page.locator("#kpi-net-pnl").inner_text() == "+€4,450"

        page.locator("#ticker-search").fill("-LLY")
        assert page.locator("#kpi-holdings-count").inner_text() == "3"
        assert page.locator("#kpi-net-pnl").inner_text() == "+€5,650"

        # Return to Themes overview via back button and clear filters.
        page.locator("#pnl-threshold-mode-gt").click()
        page.locator("#search-clear-btn").click()
        page.locator("#btn-back-to-themes").click()
        assert page.locator("#current-view-title").inner_text().strip() == "Themes"
        assert page.locator("#kpi-holdings-count").inner_text() == "15"
    finally:
        context.close()


def test_browser_graph_view_and_metric_split_control(browser_instance, report_url):
    context, page = _open_offline_page(browser_instance, report_url, 1280, 800)
    try:
        page.locator("#view-btn-graph").click()
        assert page.locator("#graph-view-container").is_visible()
        assert page.locator("#graph-measure-group").count() == 0
        assert page.locator("#sort-btn-pnl").evaluate("el => el.classList.contains('active')")
        assert page.locator("#graph-split-btn").get_attribute("aria-pressed") == "false"
        assert page.locator("#graph-legend-items").is_hidden()
        assert page.locator("#graph-sort-note").is_hidden()

        renders = page.evaluate("window.__plotlyRenders")
        assert len(renders) == 1
        assert [t["name"] for t in renders[-1]["traces"] if t.get("name")] == ["Net PnL"]

        page.locator("#sort-btn-realized").click()
        assert page.locator("#sort-btn-realized").evaluate("el => el.classList.contains('active')")
        renders = page.evaluate("window.__plotlyRenders")
        assert [t["name"] for t in renders[-1]["traces"] if t.get("name")] == ["Realized PnL"]

        page.locator("#sort-btn-unrealized").click()
        renders = page.evaluate("window.__plotlyRenders")
        assert [t["name"] for t in renders[-1]["traces"] if t.get("name")] == ["Unrealized PnL"]

        page.locator("#graph-split-btn").click()
        assert page.locator("#graph-split-btn").get_attribute("aria-pressed") == "true"
        assert page.locator("#graph-legend-items").is_visible()
        assert page.locator("#graph-sort-note").inner_text() == "Ordered by Unrealized ▼"
        renders = page.evaluate("window.__plotlyRenders")
        trace_names = [t["name"] for t in renders[-1]["traces"] if t.get("name")]
        assert trace_names == ["Realized PnL", "Unrealized PnL", "Net PnL"]

        # Reversing direction updates the Split sort-order indicator in place.
        page.locator("#sort-btn-unrealized").click()
        assert page.locator("#graph-sort-note").inner_text() == "Ordered by Unrealized ▲"

        # Verify turning Split off returns to unified Metric bars across All tickers scope.
        page.locator("#graph-split-btn").click()
        page.locator("#sort-btn-pnl").click()
        page.locator("#show-all-tickers-btn").click()
        renders = page.evaluate("window.__plotlyRenders")
        assert [t["name"] for t in renders[-1]["traces"] if t.get("name")] == ["Net PnL"]
        y_values = renders[-1]["traces"][0]["y"]
        assert "NVDA" in y_values
        assert "USD.HUF" in y_values
    finally:
        context.close()


@pytest.mark.parametrize(
    "label,width,height",
    [
        ("wide", 1440, 900),
        ("desktop", 1280, 800),
        ("tablet", 768, 1024),
        ("phone", 390, 844),
    ],
)
def test_browser_cross_device_layout_and_header_kpis(browser_instance, report_url, label, width, height):
    context, page = _open_offline_page(browser_instance, report_url, width, height)
    try:
        # 1. No horizontal overflow; KPI strip lives in the header, above the card.
        #    Desktop: KPIs share the top line with header controls. Phone: KPIs wrap to their own row.
        metrics = page.evaluate(
            """() => {
                const kpiEl = document.getElementById('kpi-strip');
                const kpi = kpiEl.getBoundingClientRect();
                const controls = document.querySelector('.header-controls').getBoundingClientRect();
                const card = document.getElementById('dashboard-card').getBoundingClientRect();
                const items = [...kpiEl.querySelectorAll('.kpi-item')].map(el => el.getBoundingClientRect());
                const tableWrap = document.getElementById('table-view-container');
                return {
                    scrollWidth: document.documentElement.scrollWidth,
                    innerWidth: window.innerWidth,
                    scrollHeight: document.documentElement.scrollHeight,
                    innerHeight: window.innerHeight,
                    inHeader: !!kpiEl.closest('header'),
                    kpiTop: kpi.top,
                    kpiBottom: kpi.bottom,
                    kpiLeft: kpi.left,
                    kpiRight: kpi.right,
                    controlsTop: controls.top,
                    controlsBottom: controls.bottom,
                    itemTops: items.map(r => Math.round(r.top)),
                    cardTop: card.top,
                    tableOverflowY: getComputedStyle(tableWrap).overflowY
                };
            }"""
        )
        assert metrics["scrollWidth"] <= metrics["innerWidth"], f"Horizontal overflow on {label}"
        assert metrics["inHeader"], "KPI strip must live inside the header"
        assert metrics["kpiBottom"] <= metrics["cardTop"] + 1
        assert metrics["tableOverflowY"] == "visible"
        assert metrics["kpiLeft"] >= 0 and metrics["kpiRight"] <= metrics["innerWidth"]
        # All 4 KPI tiles stay on one row at every viewport (no ragged 3+1 wrap).
        assert len(set(metrics["itemTops"])) == 1, f"KPI tiles wrapped on {label}: {metrics['itemTops']}"
        if width > 960:
            # Same top line as the header controls (vertical overlap).
            assert metrics["kpiTop"] < metrics["controlsBottom"] and metrics["kpiBottom"] > metrics["controlsTop"]
        else:
            # Clean break: KPI row sits fully below the controls row.
            assert metrics["kpiTop"] >= metrics["controlsBottom"] - 1

        # 2. Switch to Graph view at the same viewport and verify Split toggle + legend fit cleanly.
        page.evaluate("window.scrollTo(0, 0)")
        page.locator("#view-btn-graph").click()
        page.locator("#graph-split-btn").click()
        graph_bounds = page.evaluate(
            """() => {
                const splitBtn = document.getElementById('graph-split-btn').getBoundingClientRect();
                const legend = document.getElementById('graph-legend-items').getBoundingClientRect();
                return {
                    scrollWidth: document.documentElement.scrollWidth,
                    innerWidth: window.innerWidth,
                    splitLeft: splitBtn.left,
                    splitRight: splitBtn.right,
                    legendLeft: legend.left,
                    legendRight: legend.right
                };
            }"""
        )
        assert graph_bounds["scrollWidth"] <= graph_bounds["innerWidth"], f"Graph overflow on {label}"
        assert graph_bounds["splitLeft"] >= 0 and graph_bounds["splitRight"] <= graph_bounds["innerWidth"]
        assert graph_bounds["legendLeft"] >= 0 and graph_bounds["legendRight"] <= graph_bounds["innerWidth"]
    finally:
        context.close()
