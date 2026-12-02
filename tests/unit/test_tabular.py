import io

import pytest
from app.services.identifiers import valid_isin
from app.services.tabular import (
    MAX_BYTES,
    MAX_ROWS,
    TableError,
    read_table,
    safe_cell,
    unsafe_strip,
    write_csv,
)
from openpyxl import Workbook


class TestReading:
    def test_comma_semicolon_and_tab_delimiters_are_detected(self):
        for sep in (",", ";", "\t"):
            data = f"Ticker{sep}Venue_MIC\nFPH{sep}XNZE\n".encode()
            headers, rows = read_table("x.csv", data)
            assert headers == ["ticker", "venue_mic"] and rows == [(2, {"ticker": "FPH", "venue_mic": "XNZE"})]

    def test_bom_blank_rows_short_rows_and_whitespace(self):
        data = "﻿Ticker,Name,Currency\r\n FPH , Fisher & Paykel ,NZD\r\n\r\n,,\r\nAIA\r\n".encode()
        headers, rows = read_table("x.csv", data)
        assert headers == ["ticker", "name", "currency"]
        assert rows == [(2, {"ticker": "FPH", "name": "Fisher & Paykel", "currency": "NZD"}),
                        (5, {"ticker": "AIA", "name": "", "currency": ""})]

    def test_windows_1252_files_from_excel_are_read(self):
        _headers, rows = read_table("x.csv", "name,ticker\nCafé Corp,CAF\n".encode("cp1252"))
        assert rows[0][1]["name"] == "Café Corp"

    def test_header_aliases_are_applied(self):
        headers, _rows = read_table("x.csv", b"Symbol,Exchange\nFPH,XNZE\n", {"symbol": "ticker", "exchange": "venue_mic"})
        assert headers == ["ticker", "venue_mic"]

    def test_xlsx_files_are_read_including_numbers_and_dates(self):
        from datetime import date
        wb = Workbook()
        ws = wb.active
        ws.append(["Ticker", "Qty", "When"])
        ws.append(["FPH", 5.0, date(2026, 11, 27)])
        buf = io.BytesIO()
        wb.save(buf)
        _, rows = read_table("x.xlsx", buf.getvalue())
        assert rows == [(2, {"ticker": "FPH", "qty": "5", "when": "2026-11-27"})]

    @pytest.mark.parametrize("name,data,msg", [
        ("x.csv", b"", "empty"), ("x.csv", b"   \n", "empty"), ("x.doc", b"a,b\n1,2", "unsupported"),
        ("x.csv", b",,\n1,2,3\n", "header"), ("x.xlsx", b"not a spreadsheet", "spreadsheet"),
    ])
    def test_unreadable_files_are_rejected_clearly(self, name, data, msg):
        with pytest.raises(TableError, match=msg):
            read_table(name, data)

    def test_size_and_row_limits(self):
        with pytest.raises(TableError) as e:
            read_table("x.csv", b"a\n" + b"x" * (MAX_BYTES + 1))
        assert e.value.status == 413
        many = "a\n" + "\n".join(["1"] * (MAX_ROWS + 1))
        with pytest.raises(TableError, match="more than"):
            read_table("x.csv", many.encode())


class TestFormulaInjection:
    @pytest.mark.parametrize("v", ["=SUM(A1)", "+1+1", "-2", "@cmd", "\t=x"])
    def test_dangerous_cells_are_neutralised_on_export(self, v):
        assert safe_cell(v) == "'" + v

    def test_normal_cells_are_untouched(self):
        assert [safe_cell(x) for x in ("FPH", "Fisher & Paykel", "", None, 12.5)] == ["FPH", "Fisher & Paykel", "", "", "12.5"]

    def test_round_trip_restores_the_original(self):
        for v in ("=HYPERLINK(\"http://x\")", "+61 sales", "-abc", "@home", "plain"):
            assert unsafe_strip(safe_cell(v)) == v

    def test_only_our_own_apostrophe_is_stripped(self):
        assert unsafe_strip("'tis the season") == "'tis the season"          # not followed by a formula character
        assert unsafe_strip("'") == "'"

    def test_written_csv_is_utf8_with_bom_and_crlf_and_reads_back(self):
        out = write_csv(["a", "b"], [{"a": "=bad", "b": "ok, with comma"}])
        assert out.startswith("﻿".encode()) and b"\r\n" in out
        _, rows = read_table("x.csv", out)
        assert rows == [(2, {"a": "=bad", "b": "ok, with comma"})]


class TestIsin:
    @pytest.mark.parametrize("isin", ["US0378331005", "US5949181045", "NZFAPE0001S2", "AU000000CBA7", "AU000000BHP4", "US9229083632"])
    def test_real_isins_pass(self, isin):
        assert valid_isin(isin)

    @pytest.mark.parametrize("isin", ["US0378331006", "NZFAPE0001S3", "XX0001", "", "us037833100", "US037833100500", "0S0378331005"])
    def test_typos_and_malformed_values_fail(self, isin):
        assert not valid_isin(isin)

    def test_case_and_surrounding_space_are_tolerated(self):
        assert valid_isin(" us0378331005 ")
