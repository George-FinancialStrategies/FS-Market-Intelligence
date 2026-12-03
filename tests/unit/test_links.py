import pytest
from app.services.links import tradingview_url


@pytest.mark.parametrize("ticker,mic,type_,expected", [
    ("FPH", "XNZE", "SHARE", "https://www.tradingview.com/chart/?symbol=NZX%3AFPH"),
    ("CBA", "XASX", "SHARE", "https://www.tradingview.com/chart/?symbol=ASX%3ACBA"),
    ("MSFT", "XNAS", "SHARE", "https://www.tradingview.com/chart/?symbol=NASDAQ%3AMSFT"),
    ("VOO", "ARCX", "ETF", "https://www.tradingview.com/chart/?symbol=AMEX%3AVOO"),
    ("ASML", "XAMS", "SHARE", "https://www.tradingview.com/chart/?symbol=EURONEXT%3AASML"),
    ("NZDUSD", None, "FX", "https://www.tradingview.com/chart/?symbol=FX%3ANZDUSD"),
])
def test_known_venues(ticker, mic, type_, expected):
    assert tradingview_url(ticker, mic, type_) == expected


@pytest.mark.parametrize("ticker,mic,type_", [
    ("HNZI", None, "FUND"),            # managed funds are not on TradingView
    ("NZ50", "XNZE", "INDEX"),         # no reliable prefix for indices
    ("XYZ", "XUNKNOWN", "SHARE"),      # unmapped venue: better no link than a wrong one
    (None, "XNZE", "SHARE"),
    ("", "XNZE", "SHARE"),
])
def test_no_link_when_tradingview_cannot_show_it(ticker, mic, type_):
    assert tradingview_url(ticker, mic, type_) is None


def test_ticker_is_url_encoded_and_carries_nothing_else():
    url = tradingview_url("BRK.B", "XNYS", "SHARE")
    assert url == "https://www.tradingview.com/chart/?symbol=NYSE%3ABRK.B"
    assert "&" not in url and "?" in url and url.count("=") == 1     # only the public symbol, no other params
    assert "&" not in tradingview_url("A&B", "XNYS", "SHARE").split("symbol=")[1]
