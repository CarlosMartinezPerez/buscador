import datetime
import re
import sqlite3
import unicodedata
from config import Config


def get_connection():
    return sqlite3.connect(Config.DB_PATH)


def normalize_canonical_key(institution: str, program_name: str, edital_code: str, year: str) -> str:
    """Gera uma chave única normalizada (ex: cepedi|embarcatech|03-2024|2024)."""
    raw = f"{institution}|{program_name}|{edital_code}|{year}".lower()
    raw = unicodedata.normalize("NFKD", raw).encode("ASCII", "ignore").decode("ASCII")
    raw = re.sub(r"[^a-z0-9|]+", "-", raw)
    raw = re.sub(r"-+", "-", raw).strip("-")
    return raw


def init_db():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS editais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE NOT NULL,
                canonical_key TEXT,
                title TEXT,
                topics TEXT,
                stipend TEXT,
                deadline TEXT,
                summary TEXT,
                status TEXT DEFAULT 'APPROVED',
                found_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Migração segura caso a tabela antiga já exista no editais.db
        cursor.execute("PRAGMA table_info(editais)")
        existing_cols = {row[1] for row in cursor.fetchall()}
        if "canonical_key" not in existing_cols:
            cursor.execute("ALTER TABLE editais ADD COLUMN canonical_key TEXT")
        if "status" not in existing_cols:
            cursor.execute("ALTER TABLE editais ADD COLUMN status TEXT DEFAULT 'APPROVED'")

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_canonical_key ON editais(canonical_key)")
        conn.commit()


def is_url_seen(url: str) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM editais WHERE url = ?", (url,))
        return cursor.fetchone() is not None


def is_edital_seen(canonical_key: str) -> bool:
    if not canonical_key:
        return False
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM editais WHERE canonical_key = ? AND status = 'APPROVED'",
            (canonical_key,),
        )
        return cursor.fetchone() is not None


def save_edital(
    url: str,
    canonical_key: str,
    title: str,
    topics: str,
    stipend: str,
    deadline: str,
    summary: str,
    status: str = "APPROVED",
):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT OR IGNORE INTO editais
            (url, canonical_key, title, topics, stipend, deadline, summary, status, found_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            url,
            canonical_key,
            title,
            topics,
            stipend,
            deadline,
            summary,
            status,
            datetime.datetime.now().isoformat(),
        ))
        conn.commit()


def get_all_saved_urls():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT url FROM editais")
        return {row[0] for row in cursor.fetchall()}