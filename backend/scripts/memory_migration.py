import os
import sys
from urllib.parse import urlsplit, unquote
import pg8000.dbapi

dsn = os.environ.get("LIFEMATE_DATABASE_URL")

if not dsn:
    print("ERROR: LIFEMATE_DATABASE_URL belum tersedia.")
    sys.exit(1)

uri = urlsplit(dsn)

if uri.scheme not in ("postgres", "postgresql"):
    raise ValueError("URL PostgreSQL tidak valid.")

connection = None
cursor = None

try:
    connection = pg8000.dbapi.connect(
        host=uri.hostname,
        port=uri.port or 5432,
        database=unquote(uri.path.lstrip("/")),
        user=unquote(uri.username),
        password=unquote(uri.password),
        ssl_context=True,
        timeout=30
    )

    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            action VARCHAR(50) NOT NULL,
            entity_type VARCHAR(50) NOT NULL,
            entity_id UUID NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS audit_logs_user_created_idx
        ON audit_logs (user_id, created_at DESC)
    """)

    cursor.execute("""
        INSERT INTO schema_migrations (version, description)
        VALUES (%s, %s)
        ON CONFLICT (version) DO NOTHING
    """, ("002_memory_audit", "Memory management audit log"))

    connection.commit()

    cursor.execute("""
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = 'audit_logs'
    """)

    if cursor.fetchone() is None:
        raise RuntimeError("Tabel audit_logs tidak ditemukan.")

    print("MEMORY AUDIT MIGRATION BERHASIL!")
    print("Table: audit_logs")

except Exception:
    if connection:
        connection.rollback()
    raise

finally:
    if cursor:
        cursor.close()
    if connection:
        connection.close()