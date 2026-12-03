import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from app.db.connection import open_db
from app.services.backup import BackupError, backup, restore_check
from app.services.investments import ImportRow, create_investment

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "live.db"
    conn = open_db(path)
    for i in range(5):
        create_investment(conn, ImportRow(f"Company {i}", "SHARE", "NZD", f"C{i}", "XNZE"))
    yield path, conn
    conn.close()


def test_backup_is_a_verified_copy_and_leaves_the_original_alone(db, tmp_path):
    path, conn = db
    dest = backup(path, tmp_path / "out")
    assert dest.name.startswith("fsmi-") and dest.suffix == ".db" and dest.parent == tmp_path / "out"
    assert restore_check(dest)["investment"] == 5
    assert conn.execute("SELECT COUNT(*) FROM investment").fetchone()[0] == 5
    assert not list((tmp_path / "out").glob("*.partial"))


def test_backup_is_consistent_while_the_server_keeps_writing(db, tmp_path):
    path, conn = db
    stop = threading.Event()

    def writer():
        i = 100
        while not stop.is_set():
            conn.execute("INSERT INTO audit_log(action, entity) VALUES ('w', ?)", (str(i),))
            i += 1

    t = threading.Thread(target=writer)
    t.start()
    try:
        dest = backup(path, tmp_path / "out")
    finally:
        stop.set()
        t.join()
    assert restore_check(dest)["investment"] == 5                         # opens cleanly, passes integrity_check


def test_old_backups_are_pruned_to_the_newest_n(db, tmp_path):
    path, _ = db
    t0 = datetime(2026, 12, 1, 9, 0, 0)
    made = [backup(path, tmp_path / "out", keep=3, now=t0 + timedelta(minutes=i)) for i in range(5)]
    left = sorted(p.name for p in (tmp_path / "out").glob("fsmi-*.db"))
    assert left == sorted(p.name for p in made[-3:])


def test_pruning_never_touches_other_files(db, tmp_path):
    path, _ = db
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "notes.txt").write_text("keep me")
    for i in range(3):
        backup(path, tmp_path / "out", keep=1, now=datetime(2026, 12, 1, 9, 0, i))
    assert (tmp_path / "out" / "notes.txt").exists() and len(list((tmp_path / "out").glob("fsmi-*.db"))) == 1


def test_errors_are_clear_and_leave_nothing_behind(db, tmp_path):
    path, _ = db
    with pytest.raises(BackupError, match="not found"):
        backup(tmp_path / "missing.db", tmp_path / "out")
    with pytest.raises(BackupError, match="keep"):
        backup(path, tmp_path / "out", keep=0)
    now = datetime(2026, 12, 1, 9, 0, 0)
    backup(path, tmp_path / "out", now=now)
    with pytest.raises(BackupError, match="already exists"):
        backup(path, tmp_path / "out", now=now)
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is not a database" * 50)
    with pytest.raises(BackupError):
        backup(junk, tmp_path / "out2")
    assert not list((tmp_path / "out2").glob("*")) if (tmp_path / "out2").exists() else True


def test_restore_check_rejects_a_wrecked_header_a_truncated_file_and_a_non_database(db, tmp_path):
    path, _ = db
    good = backup(path, tmp_path / "out").read_bytes()
    cases = {"header": b"X" * 16 + good[16:], "truncated": good[:3000], "text": b"hello, I am not a database" * 100}
    for name, data in cases.items():
        p = tmp_path / f"{name}.db"
        p.write_bytes(data)
        with pytest.raises(BackupError):
            restore_check(p)


def test_restore_check_accepts_the_real_backup_and_reports_counts(db, tmp_path):
    path, _ = db
    counts = restore_check(backup(path, tmp_path / "out"))
    assert counts["investment"] == 5 and counts["alert_rule"] == 0


def test_command_line_backup_and_verify(db, tmp_path):
    path, _ = db
    env = {**os.environ, "FS_DB_PATH": str(path)}
    out = tmp_path / "cli"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "backup_db.py"), "--out", str(out)], capture_output=True, text=True,
                       env=env, check=False)
    assert r.returncode == 0 and "Backup written and verified" in r.stdout
    (backup_file,) = out.glob("fsmi-*.db")
    v = subprocess.run([sys.executable, str(ROOT / "scripts" / "backup_db.py"), "--verify", str(backup_file)], capture_output=True,
                       text=True, env=env, check=False)
    assert v.returncode == 0 and "integrity ok" in v.stdout and "investment" in v.stdout
    bad = subprocess.run([sys.executable, str(ROOT / "scripts" / "backup_db.py"), "--db", str(tmp_path / "nope.db"), "--out", str(out)],
                         capture_output=True, text=True, env=env, check=False)
    assert bad.returncode == 1 and "Backup failed" in bad.stderr
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database" * 100)
    v2 = subprocess.run([sys.executable, str(ROOT / "scripts" / "backup_db.py"), "--verify", str(broken)], capture_output=True, text=True,
                        env=env, check=False)
    assert v2.returncode == 1 and "Verification failed" in v2.stderr
