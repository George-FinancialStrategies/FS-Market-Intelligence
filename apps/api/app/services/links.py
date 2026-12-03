"""Outbound links. TradingView is an external reference tool only: we build a public chart URL from a
ticker and open it in the user's own browser. No TradingView data, API or scraping is involved, and
nothing about clients or holdings is ever put in a link."""
from __future__ import annotations

from urllib.parse import quote

# ISO 10383 MIC -> TradingView exchange prefix. Best effort: TradingView is not a contract we control,
# so a wrong prefix just opens a "symbol not found" page. Verify new venues by clicking the link.
TRADINGVIEW_EXCHANGE: dict[str, str] = {
    "XNZE": "NZX",
    "XASX": "ASX",
    "XNAS": "NASDAQ",
    "XNYS": "NYSE",
    "ARCX": "AMEX",        # NYSE Arca-listed ETFs (VOO, VT, SPY...) are filed under AMEX on TradingView
    "XAMS": "EURONEXT",
    "XLON": "LSE",
}
BASE = "https://www.tradingview.com/chart/?symbol="


def tradingview_url(ticker: str | None, venue_mic: str | None, type_: str) -> str | None:
    """Public TradingView chart URL, or None where TradingView cannot show the instrument.

    Managed funds are not on TradingView; indices have no reliable venue prefix.
    """
    if not ticker or type_ in ("FUND", "INDEX"):
        return None
    if type_ == "FX":
        return f"{BASE}{quote(f'FX:{ticker}', safe='')}"
    prefix = TRADINGVIEW_EXCHANGE.get(venue_mic or "")
    if prefix is None:
        return None
    return f"{BASE}{quote(f'{prefix}:{ticker}', safe='')}"
