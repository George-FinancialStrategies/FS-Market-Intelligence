import pytest
from app.services import watchlist_io as wio
from app.services import watchlists as wl
from app.services.audit import get_or_create_user
from app.services.investments import ImportRow, create_investment
from app.services.tabular import TableError, read_table


@pytest.fixture
def env(conn):
    """A small master: NZ, AU, US, a dual-listed name, an FX pair, a pending stock and an inactive one."""
    ids = {}

    def add(key, name, typ, ccy, ticker, mic, isin=None, status="approved"):
        ids[key] = create_investment(conn, ImportRow(name, typ, ccy, ticker, mic, isin), approved_status=status)

    add("FPH", "Fisher & Paykel Healthcare", "SHARE", "NZD", "FPH", "XNZE", "NZFAPE0001S2")
    add("AIA", "Auckland Airport", "SHARE", "NZD", "AIA", "XNZE")
    add("CBA", "Commonwealth Bank", "SHARE", "AUD", "CBA", "XASX", "AU000000CBA7")
    add("MSFT", "Microsoft", "SHARE", "USD", "MSFT", "XNAS", "US5949181045")
    add("VOO", "Vanguard S&P 500 ETF", "ETF", "USD", "VOO", "ARCX", "US9229083632")
    add("DUAL_NZ", "Dual Co (NZX)", "SHARE", "NZD", "DUAL", "XNZE")
    add("DUAL_AU", "Dual Co (ASX)", "SHARE", "AUD", "DUAL", "XASX")
    add("NZDUSD", "NZD/USD", "FX", "USD", "NZDUSD", None)
    add("MEL", "Meridian Energy", "SHARE", "NZD", "MEL", "XNZE", status="pending")
    add("OLD", "Old Co", "SHARE", "NZD", "OLD", "XNZE")
    conn.execute("UPDATE investment SET active=0 WHERE id=?", (ids["OLD"],))
    alice, bob = get_or_create_user(conn, "alice"), get_or_create_user(conn, "bob")
    return conn, ids, alice, bob


def run(env, text, *, name="w.csv", user="alice", editor=True, **kw):
    conn, _ids, alice, bob = env
    uid = {"alice": alice, "bob": bob}[user]
    return wio.import_watchlist(conn, name, text.encode() if isinstance(text, str) else text, user_id=uid, can_edit_groups=editor, **kw)


def items(conn, list_id):
    return [r[0] for r in conn.execute("SELECT i.fs_name FROM watchlist_item w JOIN investment i ON i.id=w.investment_id "
                                       "WHERE w.watchlist_id=? ORDER BY w.position", (list_id,))]


def statuses(report):
    return [(r.input, r.status) for r in report.rows]


class TestTradingViewParsing:
    def test_sections_commas_and_newlines_both_work(self):
        t = wio.parse_tradingview("###Core,NZX:FPH,ASX:CBA\n###US,NASDAQ:MSFT\nNYSE:VOO")
        assert [(x.section, x.ticker) for x in t] == [("Core", "FPH"), ("Core", "CBA"), ("US", "MSFT"), ("US", "VOO")]

    def test_us_and_euronext_venues_match_as_groups_and_other_markets_do_not_cross(self):
        t = {x.ticker: x for x in wio.parse_tradingview("NASDAQ:A,NYSE:B,AMEX:C,EURONEXT:D,NZX:E,FX_IDC:NZDUSD")}
        assert t["A"].mics == t["B"].mics == t["C"].mics == {"XNAS", "XNYS", "ARCX"}
        assert "XAMS" in t["D"].mics and "XPAR" in t["D"].mics
        assert t["E"].mics == {"XNZE"} and t["NZDUSD"].fx and t["NZDUSD"].mics is None

    def test_unknown_exchanges_are_flagged_not_guessed(self):
        (t,) = wio.parse_tradingview("BINANCE:BTCUSDT")
        assert t.problem and "not one we map" in t.problem

    def test_bom_blank_parts_and_a_bare_symbol(self):
        t = wio.parse_tradingview("﻿,, FPH ,,\n\n")
        assert [(x.ticker, x.mics) for x in t] == [("FPH", None)]


class TestMatching:
    def test_csv_by_ticker_and_venue_by_isin_and_case_insensitive(self, env):
        _conn, ids, *_ = env
        r, _ = run(env, "ticker,venue_mic\nfph,xnze\nCBA,XASX\n", new_name="L")
        assert [x.status for x in r.rows] == ["added", "added"] and r.rows[0].investment_id == ids["FPH"]
        r2, _ = run(env, "isin\nUS5949181045\n", new_name="L2")
        assert r2.rows[0].status == "added" and r2.rows[0].investment_id == ids["MSFT"]

    def test_missing_symbols_are_unmatched_and_never_created(self, env):
        conn, *_ = env
        before = conn.execute("SELECT COUNT(*) FROM investment").fetchone()[0]
        r, _ = run(env, "ticker\nZZZZ\nFPH\n", new_name="L")
        assert statuses(r) == [("ZZZZ", "unmatched"), ("FPH", "added")]
        assert "not in the investment master" in r.rows[0].reason
        assert conn.execute("SELECT COUNT(*) FROM investment").fetchone()[0] == before

    def test_a_ticker_on_a_different_venue_is_not_matched_to_the_wrong_market(self, env):
        r, _ = run(env, "ticker,venue_mic\nFPH,XASX\n", new_name="L")
        assert r.rows[0].status == "unmatched" and "XNZE" in r.rows[0].reason and "not on the venue" in r.rows[0].reason

    def test_a_ticker_on_several_venues_is_ambiguous_until_a_venue_is_given(self, env):
        r, _ = run(env, "ticker\nDUAL\n", new_name="L")
        assert r.rows[0].status == "ambiguous" and "venue_mic" in r.rows[0].reason
        r2, _ = run(env, "ticker,venue_mic\nDUAL,XASX\n", new_name="L2")
        assert r2.rows[0].status == "added" and r2.rows[0].name == "Dual Co (ASX)"

    def test_inactive_investments_are_never_matched(self, env):
        assert run(env, "ticker\nOLD\n", new_name="L")[0].rows[0].status == "unmatched"

    def test_tradingview_text_end_to_end(self, env):
        _conn, _ids, *_ = env
        txt = "###Core,NZX:FPH,ASX:CBA,NYSE:VOO,NASDAQ:MSFT,FX_IDC:NZDUSD,NASDAQ:FPH,BINANCE:BTCUSDT,NZX:NOPE"
        r, _ = run(env, txt, name="list.txt", new_name="TV")
        got = dict(statuses(r))
        assert got["NZX:FPH"] == got["ASX:CBA"] == got["NYSE:VOO"] == got["NASDAQ:MSFT"] == got["FX_IDC:NZDUSD"] == "added"
        assert got["NASDAQ:FPH"] == "unmatched"                  # FPH is NZX-listed: a US venue must not match it
        assert got["BINANCE:BTCUSDT"] == "unmatched" and got["NZX:NOPE"] == "unmatched"
        assert r.format == "tradingview" and r.as_dict()["added"] == 5

    def test_table_files_need_an_identifying_column(self, env):
        with pytest.raises(TableError, match="ticker"):
            run(env, "name,currency\nFisher,NZD\n", new_name="L")

    def test_empty_tradingview_file_is_rejected(self, env):
        with pytest.raises(TableError):
            run(env, "###OnlyASection", name="a.txt", new_name="L")


class TestTargets:
    def test_appends_to_an_existing_list_skipping_duplicates(self, env):
        conn, ids, alice, _ = env
        lid = wl.create_watchlist(conn, alice, "Mine")
        wl.add_item(conn, lid, alice, ids["FPH"], True)
        r, new = run(env, "ticker,venue_mic\nFPH,XNZE\nAIA,XNZE\nAIA,XNZE\n", watchlist_id=lid)
        assert statuses(r) == [("FPH", "duplicate"), ("AIA", "added"), ("AIA", "duplicate")]
        assert items(conn, lid) == ["Fisher & Paykel Healthcare", "Auckland Airport"] and new == [ids["AIA"]]

    def test_replace_mode_swaps_the_contents(self, env):
        conn, ids, alice, _ = env
        lid = wl.create_watchlist(conn, alice, "Mine")
        wl.add_item(conn, lid, alice, ids["FPH"], True)
        run(env, "ticker,venue_mic\nCBA,XASX\n", watchlist_id=lid, mode="replace")
        assert items(conn, lid) == ["Commonwealth Bank"]

    def test_new_name_creates_a_personal_list_and_an_existing_name_is_appended_to(self, env):
        conn, _ids, _alice, _ = env
        r, _ = run(env, "ticker,venue_mic\nFPH,XNZE\n", new_name="Fresh")
        assert r.lists[0].created and r.lists[0].added == 1
        r2, _ = run(env, "ticker,venue_mic\nAIA,XNZE\n", new_name="Fresh")
        assert not r2.lists[0].created and len(items(conn, r2.lists[0].id)) == 2
        assert conn.execute("SELECT COUNT(*) FROM watchlist WHERE name='Fresh'").fetchone()[0] == 1

    def test_no_target_is_an_error(self, env):
        with pytest.raises(wl.WatchlistError, match="choose an existing list"):
            run(env, "ticker\nFPH\n")

    def test_split_sections_make_one_list_per_section(self, env):
        conn, *_ = env
        r, _ = run(env, "###NZ,NZX:FPH,NZX:AIA\n###AU,ASX:CBA", name="t.txt", split_sections=True)
        assert [(x.name, x.added, x.created) for x in r.lists] == [("NZ", 2, True), ("AU", 1, True)]
        assert items(conn, r.lists[1].id) == ["Commonwealth Bank"]

    def test_the_500_item_cap_is_enforced_per_row(self, env, monkeypatch):
        monkeypatch.setattr(wio, "MAX_ITEMS", 2)
        r, _ = run(env, "ticker,venue_mic\nFPH,XNZE\nAIA,XNZE\nCBA,XASX\n", new_name="L")
        assert [x.status for x in r.rows] == ["added", "added", "rejected"] and "at most 2" in r.rows[2].reason


class TestPermissions:
    def test_approved_groups_take_only_approved_investments_and_only_from_editors(self, env):
        conn, _ids, alice, _ = env
        gid = wl.create_watchlist(conn, alice, "FS approved", "approved_group")
        r, _ = run(env, "ticker,venue_mic\nFPH,XNZE\nMEL,XNZE\n", watchlist_id=gid)
        assert statuses(r) == [("FPH", "added"), ("MEL", "rejected")] and "not approved" in r.rows[1].reason
        with pytest.raises(wl.WatchlistForbidden):
            run(env, "ticker\nAIA\n", watchlist_id=gid, editor=False)

    def test_someone_elses_personal_list_is_invisible(self, env):
        conn, _ids, alice, bob = env
        lid = wl.create_watchlist(conn, alice, "Private")
        with pytest.raises(wl.WatchlistNotFound):
            run(env, "ticker\nFPH\n", watchlist_id=lid, user="bob")
        with pytest.raises(wl.WatchlistNotFound):
            wio.export_watchlist(conn, lid, bob)


class TestDryRun:
    def test_preview_matches_the_real_import_and_writes_nothing(self, env):
        conn, *_ = env
        text = "ticker,venue_mic\nFPH,XNZE\nDUAL,\nZZZ,\nAIA,XNZE\n"
        before = [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("watchlist", "watchlist_item", "audit_log")]
        dry, ids = run(env, text, new_name="Preview", dry_run=True)
        assert [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("watchlist", "watchlist_item", "audit_log")] == before
        assert ids == [] and dry.dry_run
        real, _ = run(env, text, new_name="Preview")
        assert [(r.status, r.reason, r.investment_id) for r in dry.rows] == [(r.status, r.reason, r.investment_id) for r in real.rows]
        assert dry.lists[0].created and dry.lists[0].added == 2

    def test_a_crash_midway_leaves_nothing_behind(self, env, monkeypatch):
        conn, *_ = env
        real, n = wio.resolve, {"i": 0}

        def boom(c, t):
            n["i"] += 1
            if n["i"] == 2:
                raise RuntimeError("boom")
            return real(c, t)

        monkeypatch.setattr(wio, "resolve", boom)
        with pytest.raises(RuntimeError):
            run(env, "ticker,venue_mic\nFPH,XNZE\nAIA,XNZE\n", new_name="L")
        assert conn.execute("SELECT COUNT(*) FROM watchlist WHERE name='L'").fetchone()[0] == 0 and not conn.in_transaction


class TestExport:
    def test_export_keeps_order_and_identifies_each_instrument(self, env):
        conn, ids, alice, _ = env
        lid = wl.create_watchlist(conn, alice, "Mine")
        for k in ("CBA", "FPH", "VOO"):
            wl.add_item(conn, lid, alice, ids[k], True)
        name, data = wio.export_watchlist(conn, lid, alice)
        headers, rows = read_table("e.csv", data)
        assert name == "Mine" and headers == wio.EXPORT_COLUMNS
        assert [r["ticker"] for _, r in rows] == ["CBA", "FPH", "VOO"] and [r["position"] for _, r in rows] == ["1", "2", "3"]
        assert rows[1][1]["isin"] == "NZFAPE0001S2" and rows[2][1]["venue_mic"] == "ARCX"

    def test_exported_watchlist_imports_back_into_a_new_list_unchanged(self, env):
        conn, ids, alice, _ = env
        lid = wl.create_watchlist(conn, alice, "Mine")
        for k in ("CBA", "FPH", "VOO", "MSFT"):
            wl.add_item(conn, lid, alice, ids[k], True)
        _, data = wio.export_watchlist(conn, lid, alice)
        r, _ = run(env, data, new_name="Copy")
        assert all(x.status == "added" for x in r.rows)
        assert items(conn, r.lists[0].id) == items(conn, lid)
