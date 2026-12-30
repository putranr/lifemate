import os
import sys
from urllib.parse import urlsplit, unquote
from uuid import UUID

import pg8000.dbapi


DEFAULT_USER_ID = UUID("00000000-0000-4000-8000-000000000001")

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id UUID PRIMARY KEY,
        display_name TEXT NOT NULL DEFAULT 'Owner',
        email TEXT UNIQUE,
        is_default BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS users_single_default_idx
    ON users (is_default)
    WHERE is_default = TRUE
    """,
    """
    CREATE TABLE IF NOT EXISTS conversations (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title VARCHAR(160) NOT NULL DEFAULT 'Percakapan baru',
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        archived_at TIMESTAMPTZ
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS conversations_user_updated_idx
    ON conversations (user_id, updated_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS messages (
        id UUID PRIMARY KEY,
        conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        role VARCHAR(20) NOT NULL CHECK (
            role IN ('user', 'assistant', 'system')
        ),
        content TEXT NOT NULL,
        model TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS messages_conversation_created_idx
    ON messages (conversation_id, created_at ASC)
    """,
    """
    CREATE INDEX IF NOT EXISTS messages_user_created_idx
    ON messages (user_id, created_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS memories (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        category TEXT NOT NULL CHECK (
            category IN (
                'profile',
                'preference',
                'project',
                'goal',
                'fact',
                'other'
            )
        ),
        content TEXT NOT NULL,
        source_message_id UUID REFERENCES messages(id) ON DELETE SET NULL,
        confidence NUMERIC(4,3) NOT NULL DEFAULT 1.0 CHECK (
            confidence >= 0 AND confidence <= 1
        ),
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        deleted_at TIMESTAMPTZ
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS memories_user_category_idx
    ON memories (user_id, category)
    WHERE deleted_at IS NULL
    """,
]


def main():
    dsn = os.environ.get("LIFEMATE_DATABASE_URL")

    if not dsn:
        print("ERROR: LIFEMATE_DATABASE_URL belum diatur.")
        sys.exit(1)

    parsed = urlsplit(dsn)

    if parsed.scheme not in ("postgres", "postgresql"):
        print("ERROR: Connection string bukan PostgreSQL.")
        sys.exit(1)

    if not parsed.hostname or not parsed.username or not parsed.password:
        print("ERROR: Informasi koneksi database tidak lengkap.")
        sys.exit(1)

    if "-pooler" in parsed.hostname:
        print("ERROR: Gunakan Neon Direct Connection.")
        sys.exit(1)

    connection = None
    cursor = None

    try:
        connection = pg8000.dbapi.connect(
            user=unquote(parsed.username),
            password=unquote(parsed.password),
            host=parsed.hostname,
            port=parsed.port or 5432,
            database=unquote(parsed.path.lstrip("/")),
            ssl_context=True,
            timeout=20,
        )

        cursor = connection.cursor()

        print("Terhubung ke PostgreSQL Neon.")

        for index, statement in enumerate(SCHEMA, start=1):
            cursor.execute(statement)
            print(f"Schema operation {index}/{len(SCHEMA)}: OK")

        cursor.execute(
            """
            INSERT INTO users (id, display_name, is_default)
            VALUES (%s, %s, TRUE)
            ON CONFLICT (id) DO NOTHING
            """,
            (DEFAULT_USER_ID, "Owner"),
        )

        cursor.execute(
            """
            INSERT INTO schema_migrations (version, description)
            VALUES (%s, %s)
            ON CONFLICT (version) DO NOTHING
            """,
            ("001_initial_schema", "Initial LifeMate schema"),
        )

        connection.commit()

        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name IN (
                  'users',
                  'conversations',
                  'messages',
                  'memories',
                  'schema_migrations'
              )
            ORDER BY table_name
            """
        )

        tables = [row[0] for row in cursor.fetchall()]

        expected = {
            "users",
            "conversations",
            "messages",
            "memories",
            "schema_migrations",
        }

        missing = expected - set(tables)

        if missing:
            raise RuntimeError(
                "Tabel belum lengkap: " + ", ".join(sorted(missing))
            )

        print("\nLIFEMATE DATABASE INITIALIZED!")
        print("Database :", parsed.path.lstrip("/"))
        print("Tables   :", ", ".join(tables))
        print("Default owner: tersedia")

    except Exception:
        if connection:
            connection.rollback()
        raise

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()


if __name__ == "__main__":
    main()