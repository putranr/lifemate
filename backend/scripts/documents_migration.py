import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, unquote
from uuid import UUID

import pg8000.dbapi


VERSION = "003_documents"
DESCRIPTION = "Document Intelligence metadata and task tables"

DEFAULT_USER_ID = UUID("00000000-0000-4000-8000-000000000001")

ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = ROOT / "migrations" / "003_documents.sql"

REQUIRED_TABLES = {
    "users",
    "conversations",
    "schema_migrations",
    "documents",
    "document_tasks",
}


def verify_tables(cursor):
    cursor.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = ANY(%s)
        """,
        (list(REQUIRED_TABLES),)
    )

    found = {row[0] for row in cursor.fetchall()}
    missing = REQUIRED_TABLES - found

    if missing:
        raise RuntimeError(
            "Tabel belum tersedia: " + ", ".join(sorted(missing))
        )


def main():
    dsn = (
        os.environ.get("LIFEMATE_DATABASE_URL")
        or os.environ.get(
            "CLOUDFLARE_HYPERDRIVE_LOCAL_CONNECTION_STRING_HYPERDRIVE"
        )
    )

    if not dsn:
        print(
            "ERROR: Atur LIFEMATE_DATABASE_URL atau "
            "CLOUDFLARE_HYPERDRIVE_LOCAL_CONNECTION_STRING_HYPERDRIVE."
        )
        sys.exit(1)

    parsed = urlsplit(dsn)

    if parsed.scheme not in ("postgres", "postgresql"):
        raise ValueError("Connection string bukan PostgreSQL.")

    if not parsed.hostname or not parsed.username or not parsed.password:
        raise ValueError("Informasi koneksi database tidak lengkap.")

    if "-pooler" in parsed.hostname:
        raise ValueError("Gunakan Neon Direct Connection.")

    if not SQL_FILE.exists():
        raise FileNotFoundError(str(SQL_FILE))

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
            timeout=30,
        )

        cursor = connection.cursor()

        print("Terhubung ke PostgreSQL Neon.")

        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = ANY(%s)
            """,
            (["users", "conversations", "schema_migrations"],)
        )

        base_tables = {row[0] for row in cursor.fetchall()}

        required_base = {
            "users",
            "conversations",
            "schema_migrations",
        }

        missing = required_base - base_tables

        if missing:
            raise RuntimeError(
                "Schema dasar belum lengkap: " + ", ".join(sorted(missing))
            )

        cursor.execute(
            "SELECT 1 FROM public.users WHERE id = %s",
            (DEFAULT_USER_ID,)
        )

        if cursor.fetchone() is None:
            raise RuntimeError("Default LifeMate user tidak ditemukan.")

        cursor.execute(
            "SELECT 1 FROM public.schema_migrations WHERE version = %s",
            (VERSION,)
        )

        if cursor.fetchone() is not None:
            verify_tables(cursor)
            print("Migration 003_documents sudah pernah diterapkan.")
            connection.commit()
            return

        sql = SQL_FILE.read_text(encoding="utf-8")
        statements = [
            statement.strip()
            for statement in sql.split(";")
            if statement.strip()
        ]

        if not statements:
            raise RuntimeError("File migrasi SQL kosong.")

        for index, statement in enumerate(statements, start=1):
            cursor.execute(statement)
            print(f"Schema operation {index}/{len(statements)}: OK")

        cursor.execute(
            """
            INSERT INTO public.schema_migrations (version, description)
            VALUES (%s, %s)
            ON CONFLICT (version) DO NOTHING
            """,
            (VERSION, DESCRIPTION)
        )

        verify_tables(cursor)
        connection.commit()

        print("\nDOCUMENT INTELLIGENCE MIGRATION BERHASIL!")
        print("Tables: documents, document_tasks")
        print("Migration:", VERSION)

    except Exception:
        if connection is not None:
            connection.rollback()
        raise

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None:
            connection.close()


if __name__ == "__main__":
    main()