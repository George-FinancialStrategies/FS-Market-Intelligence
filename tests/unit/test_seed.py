from app.services.seed import APPROVED_GROUP, seed_universe


def test_seed_creates_approved_investments_mappings_and_group(conn):
    assert seed_universe(conn) == 19
    assert conn.execute("SELECT COUNT(*) FROM investment WHERE approved_status='approved'").fetchone()[0] == 19
    assert conn.execute("SELECT COUNT(*) FROM provider_mapping WHERE provider='fixture'").fetchone()[0] == 19
    g = conn.execute("SELECT id, owner_user_id FROM watchlist WHERE kind='approved_group'").fetchone()
    assert g["owner_user_id"] is None
    n = conn.execute("SELECT COUNT(*) FROM watchlist_item WHERE watchlist_id=?", (g["id"],)).fetchone()[0]
    assert n == 17                         # the 17 listed instruments; FX pairs are rates, not investments
    assert conn.execute("SELECT name FROM watchlist WHERE id=?", (g["id"],)).fetchone()[0] == APPROVED_GROUP


def test_seed_is_idempotent(conn):
    seed_universe(conn)
    assert seed_universe(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM watchlist WHERE kind='approved_group'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM watchlist_item").fetchone()[0] == 17
