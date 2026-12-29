"""Theme mappings and categorizations for portfolio assets."""

THEME_MAP = {
    'Big Tech': ['AAPL', 'AMZN', 'BABA', 'GOOG', 'GOOGL', 'META', 'MSFT', 'NVDA', 'TSLA'],
    'Software': ['ADBE', 'BUG', 'COUR', 'CRM', 'CRWD', 'CTSH', 'DOCU', 'DT', 'DUOL', 'GDDY', 'IBM', 'IGV', 'INFY', 'NOW', 'SAP', 'TDC', 'TEAM', 'TTWO', 'WDAY', 'ZS', 'HACK', 'CIBR', 'NEM', 'BSP'],
    'AI & Chips': ['AMD', 'ANT', 'ARM', 'AVGO', 'CRWV', 'DRAM', 'INTC', 'MU', 'QCOM', 'SNDK', 'SOXX', 'SFT', 'NBIS', 'ORCL', 'SNOW', 'CSCO', 'PLTR', 'LOGN', 'SOUN'],
    'Transport': ['AAL', 'AF', 'FDX', 'HTZ', 'LHA', 'PNL', 'QAN', 'RYAAY', 'WI2', 'WIZZ', 'UPS', 'XPO', 'NCLH', 'AMS', 'DHT'],
    'Space & DF': ['ASTS', 'GE', 'AIR', 'BA', 'RTX', 'LDOS', 'DFEU', 'ITA', '7011', 'SHLD', 'UMAC', 'DRNZ', 'RKLB', 'SPCX', 'SPCE', 'ETL', 'RDW', 'AADX'],
    'Health': ['AZN', 'BNTX', 'BMY', 'NVO', 'PFE', 'ROG', 'SNY', 'ATAI', 'GHRS', 'MLTX', 'MRNA', 'XBI', 'DHR', 'HIMS', 'MDT', 'TMO', 'UNH', 'XLV', 'TEM', 'NOVN', 'ROP'],
    'Energy': ['CVX', 'EQNR', 'DNQ', 'USO', 'BNO', 'XLE', 'XOM', 'MPC', 'NEE', 'D2G', 'ENGI', 'PCG', 'XE', 'XLU', 'SXEP', 'SHELL', 'SHEL', 'VLTSA', 'VG'],
    'Financials': ['EBS', 'SCHW', 'MA', 'IBKR', 'HOOD', 'BBVA', 'OTP', 'UCG', 'SAN', 'SPGI', 'EXX1', 'XLF', 'CRCL', 'RKT', 'KLAR', 'PYPL', 'V', 'BRK B', 'RELY'],
    'Cons Disc': ['ADS', 'AEO', 'BIRK', 'CVNA', 'EBAY', 'GAP', 'GME', 'LULU', 'MAT', 'NKE', 'SONO', 'STUB', 'TSCO', 'XLY'],
    'Staples': ['BYND', 'BYND1', 'CALM', 'CASY', 'DLTR', 'GIS', 'HEIA', 'HEN', 'HEN3', 'NESN', 'WMT', 'XLP'],
    'Restos': ['CMG', 'JACK', 'MCD', 'PLAY', 'QSR', 'SBUX', 'SG', 'WEN', 'YUM'],
    'Comms': ['NFLX', 'SPOT', 'WBD', 'PSKY', 'T', 'VZ', 'ORA', 'VSNT', 'UBI', 'SONY', 'RDDT'],
    'Materials': ['BAS', 'LXS', 'ALB', 'LIN', 'SIKA', 'SOLB', 'MP', 'REB', 'USAR', 'LYI', 'ILZ', 'RNF', 'SJ60', 'N14', 'NCH2'],
    'Industrials': ['ACS', 'KGX', 'DHI', 'LEN', 'WY', 'ALO', 'LIGHT', 'LCID', 'CON', 'STLA', '7203', 'COLO', 'GM', 'F'],
    'Hedges': ['SPY', 'QQQ', 'QQQM', 'XSP', 'VIX', 'IWM', 'ESTX50', 'SPX', 'DJ600', 'MEME'],
    'Broad Market': ['RSP', 'FEZ', 'EWJ', 'EEM', 'ILF', 'LTAM', 'XCS4', 'IBZL', 'XDJP', 'SXRZ', 'IKRA', 'MEUD', 'CS1', 'LYXIB', 'VGK', 'EXS1', 'XND'],
    'Commodities': ['GLD', 'SLV', 'IBIT', 'DBA', 'YCA', 'U3O8', 'CCJ'],
    'FX & FI': ['USD.HUF', 'AUD', 'CHF', 'GBP', 'HUF', 'NOK', 'JPY', 'USD', 'TLT', 'FXE']
}

FX_CASH_THEME = "FX & Cash"

SYMBOL_TO_THEME = {sym: t for t, symbols in THEME_MAP.items() for sym in symbols}


def get_theme_for_symbol(
    symbol: str, *, is_fx_or_cash: bool = False
) -> str:
    """Return the mapped theme for symbol, separating unmapped FX/cash rows from Other."""
    if symbol in SYMBOL_TO_THEME:
        return SYMBOL_TO_THEME[symbol]
    if is_fx_or_cash:
        return FX_CASH_THEME
    return "Other"
