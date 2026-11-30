import psycopg2
from contextlib import contextmanager
from core.config import DB

@contextmanager
def get_conn():
    conn = psycopg2.connect(**DB)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()