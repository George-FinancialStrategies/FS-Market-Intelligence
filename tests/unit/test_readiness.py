import subprocess
import sys
from pathlib import Path

from app.db.connection import connect, migrate
from app.services import readiness as r
from app.services.investments import ImportRow, create_investment, set_provider_mapping

ROOT = Path(__file__).resolve().parents[2]
HEADER = ("| Provider | Date asked | Date answered | Professional/commercial class (Q1) | Central cache (Q4) | "
          "Derived data storable (Q6) | Internal browser display (Q7) | Decision | Written reply link |")
SEP = "|---|---|---|---|---|---|---|---|---|"


def matrix(tmp_path, *rows):
    p = tmp_path / "matrix.md"
    p.write_text("# Rights\n\nintro\n\n" + "\n".join([HEADER, SEP, *rows]) + "\n", encoding="utf-8")
    return p


FULL = "| EODHD | 2026-12-01 | 2026-12-05 | commercial | yes | yes | yes | Approved for 8 advisers | reply-2026-12-05.pdf |"
EMPTY = "| EODHD | | | | | | | | |"


def test_the_shipped_matrix_is_empty_so_no_provider_passes_by_accident():
    c = r.check_rights(ROOT / "docs" / "data-licensing" / "RIGHTS_MATRIX.md", "EODHD")
    assert c.status == r.FAIL and "Q1" in c.detail and "Decision" in c.detail


def test_a_fully_answered_row_passes_and_names_the_decision(tmp_path):
    c = r.check_rights(matrix(tmp_path, FULL), "eodhd")
    assert c.status == r.PASS and "Approved for 8 advisers" in c.detail


def test_every_blank_deciding_cell_is_named(tmp_path):
    row = "| EODHD | 2026-12-01 | 2026-12-05 | commercial | | yes | | Approved | |"
    c = r.check_rights(matrix(tmp_path, row), "EODHD")
    assert c.status == r.FAIL
    assert "Q4 central cache" in c.detail and "Q7 internal browser display" in c.detail and "Written reply link" in c.detail
    assert "Q1" not in c.detail and "Q6" not in c.detail


def test_a_negative_decision_fails_even_when_every_cell_is_filled(tmp_path):
    c = r.check_rights(matrix(tmp_path, FULL.replace("Approved for 8 advisers", "No: personal use only")), "EODHD")
    assert c.status == r.FAIL and "personal use only" in c.detail


def test_missing_row_and_missing_file_fail_clearly(tmp_path):
    assert "no row for 'Tiingo'" in r.check_rights(matrix(tmp_path, FULL), "Tiingo").detail
    assert r.check_rights(tmp_path / "nope.md", "EODHD").status == r.FAIL


def test_licence_class_must_be_stated_and_personal_is_a_warning():
    assert r.check_licence("unconfirmed").status == r.FAIL
    assert r.check_licence("personal").status == r.WARN
    assert r.check_licence("commercial").status == r.PASS


def test_key_and_enabled_checks_never_reveal_the_key():
    assert r.check_key(True, "EODHD_API_KEY").detail == "EODHD_API_KEY found"
    assert r.check_key(False, "EODHD_API_KEY").status == r.FAIL
    assert r.check_enabled(False, "FS_EODHD_ENABLED").status == r.FAIL and r.check_enabled(True, "FS_EODHD_ENABLED").status == r.PASS


def test_mapping_check_lists_unmapped_approved_investments_and_ignores_funds_and_pending():
    conn = connect(":memory:")
    migrate(conn)
    assert r.check_mappings(conn, "eodhd").status == r.WARN                                  # nothing to map yet
    fph = create_investment(conn, ImportRow("Fisher & Paykel", "SHARE", "NZD", "FPH", "XNZE"), approved_status="approved")
    create_investment(conn, ImportRow("Spark", "SHARE", "NZD", "SPK", "XNZE"), approved_status="approved")
    create_investment(conn, ImportRow("Harbour Fund", "FUND", "NZD", "HNZI"), approved_status="approved")       # manager file, not a feed
    create_investment(conn, ImportRow("Pending Co", "SHARE", "NZD", "PEND", "XNZE"))                            # not approved yet
    c = r.check_mappings(conn, "eodhd")
    assert c.status == r.FAIL and c.detail.startswith("2 of 2 approved") and "FPH" in c.detail and "SPK" in c.detail
    assert "HNZI" not in c.detail and "PEND" not in c.detail
    set_provider_mapping(conn, fph, "eodhd", "FPH.NZ", status="review")                      # a mapping awaiting review is not confirmed
    assert r.check_mappings(conn, "eodhd").detail.startswith("2 of 2")
    set_provider_mapping(conn, fph, "eodhd", "FPH.NZ")
    assert r.check_mappings(conn, "eodhd").detail.startswith("1 of 2")
    set_provider_mapping(conn, conn.execute("SELECT id FROM investment WHERE fs_name='Spark'").fetchone()[0], "eodhd", "SPK.NZ")
    assert r.check_mappings(conn, "eodhd").status == r.PASS
    assert r.check_mappings(conn, "tiingo").status == r.FAIL                                 # mappings are per provider


def test_overall_verdict_is_the_worst_status():
    ok, warn, bad = r.Check("a", r.PASS, ""), r.Check("b", r.WARN, ""), r.Check("c", r.FAIL, "")
    assert r.overall([ok]) == r.PASS and r.overall([ok, warn]) == r.WARN and r.overall([ok, warn, bad]) == r.FAIL
    assert "NOT READY" in r.render("eodhd", [ok, bad]) and "READY: all checks passed" in r.render("eodhd", [ok])


def run_cli(tmp_path, *args, env_extra=None):
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("FS_")}
    env.update({"FS_DB_PATH": str(tmp_path / "t.db"), "PYTHONIOENCODING": "utf-8", **(env_extra or {})})
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "go_live_check.py"), *args], check=False, capture_output=True, text=True, env=env,
                          cwd=tmp_path, timeout=120)


def test_cli_fixture_is_not_a_go_live_provider(tmp_path):
    out = run_cli(tmp_path)
    assert out.returncode == 0 and "not market data" in out.stdout


def test_cli_fails_by_default_for_eodhd_and_never_prints_the_key(tmp_path):
    out = run_cli(tmp_path, "--provider", "eodhd", env_extra={"FS_EODHD_API_KEY": "SECRET-KEY-123"})
    assert out.returncode == 1 and "NOT READY" in out.stdout
    assert "SECRET-KEY-123" not in out.stdout + out.stderr
    assert "PASS  key" in out.stdout and "FAIL  rights" in out.stdout and "FAIL  enabled" in out.stdout


def test_cli_passes_when_everything_is_in_place(tmp_path):
    m = matrix(tmp_path, FULL)
    env = {"FS_EODHD_API_KEY": "k", "FS_EODHD_ENABLED": "true", "FS_EODHD_LICENCE_CLASS": "commercial"}
    out = run_cli(tmp_path, "--provider", "eodhd", "--matrix", str(m), env_extra=env)
    assert out.returncode == 0, out.stdout
    assert "READY" in out.stdout and "FAIL" not in out.stdout


def test_cli_rejects_an_unknown_provider(tmp_path):
    out = run_cli(tmp_path, "--provider", "nope")
    assert out.returncode == 2 and "Unknown provider" in out.stderr
