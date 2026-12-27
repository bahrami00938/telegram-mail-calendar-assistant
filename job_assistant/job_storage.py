import sqlite3
from pathlib import Path


# فایل دیتابیس کنار همین فایل ساخته می‌شود.
DB_PATH = Path(__file__).resolve().parent / "jobs.db"


def connect_db():
    """بازکردن اتصال به دیتابیس."""
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    """ساخت جدول آگهی‌ها؛ فقط اگر قبلاً ساخته نشده باشد."""
    with connect_db() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                company TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def save_job(
    source: str,
    url: str,
    title: str,
    company: str = "",
    description: str = "",
) -> bool:
    """
    ذخیره آگهی جدید.
    خروجی True: آگهی اضافه شد.
    خروجی False: همین آدرس قبلاً ذخیره شده است.
    """
    source = source.strip()
    url = url.strip()
    title = title.strip()

    if not source or not url or not title:
        raise ValueError("منبع، آدرس و عنوان آگهی نباید خالی باشند.")

    with connect_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO jobs (
                source, url, title, company, description
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(url) DO NOTHING
            """,
            (
                source,
                url,
                title,
                company.strip(),
                description.strip(),
            ),
        )

        return cursor.rowcount == 1


def list_jobs() -> list[dict]:
    """دریافت آگهی‌های ذخیره‌شده، از جدیدترین به قدیمی‌ترین."""
    with connect_db() as connection:
        rows = connection.execute("""
            SELECT *
            FROM jobs
            ORDER BY id DESC
        """).fetchall()

    return [dict(row) for row in rows]


if __name__ == "__main__":
    initialize_database()

    print("Database is ready.")
    print("Database path:", DB_PATH)
    print("Stored jobs:", len(list_jobs()))