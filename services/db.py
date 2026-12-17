import sqlite3
from contextlib import contextmanager
from flask import current_app, g


def _mysql():
    return current_app.config["DATABASE_URL"] == "mysql"


def get_db():
    if "db" not in g:
        if _mysql():
            import mysql.connector
            g.db = mysql.connector.connect(
                host=current_app.config["MYSQL_HOST"], port=current_app.config["MYSQL_PORT"],
                user=current_app.config["MYSQL_USER"], password=current_app.config["MYSQL_PASSWORD"],
                database=current_app.config["MYSQL_DATABASE"], autocommit=False,
            )
        else:
            path = current_app.config["DATABASE_URL"].removeprefix("sqlite:///")
            g.db = sqlite3.connect(path)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, params=(), one=False):
    db = get_db()
    if not _mysql():
        sql = sql.replace("%s", "?")
    cur = db.cursor(dictionary=True) if _mysql() else db.cursor()
    cur.execute(sql, params)
    if cur.description:
        result = cur.fetchone() if one else cur.fetchall()
    else:
        db.commit()
        result = cur.lastrowid
    cur.close()
    return result


def initialize():
    if _mysql():
        return  # Use database.sql to initialize MySQL.
    db = get_db()
    schema = """
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT DEFAULT 'admin', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT, company TEXT, service_required TEXT, message TEXT, priority TEXT DEFAULT 'Warm', status TEXT DEFAULT 'New', assigned_to TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, follow_up_date TEXT, source TEXT DEFAULT 'Manual');
    CREATE TABLE IF NOT EXISTS enquiries(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER, name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT, company TEXT, service_required TEXT, message TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE SET NULL);
    CREATE TABLE IF NOT EXISTS ai_analysis(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER NOT NULL, summary TEXT, requirements TEXT, priority TEXT, reasoning TEXT, suggested_actions TEXT, generated_email TEXT, followup_message TEXT, analyzed_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS followups(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER NOT NULL, due_date TEXT NOT NULL, notes TEXT, status TEXT DEFAULT 'Upcoming', completed_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS email_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER, recipient TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT DEFAULT 'Draft', provider_id TEXT, sent_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE SET NULL);
    CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER, type TEXT NOT NULL, description TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(lead_id) REFERENCES leads(id) ON DELETE SET NULL);
    CREATE INDEX IF NOT EXISTS idx_leads_priority ON leads(priority); CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status); CREATE INDEX IF NOT EXISTS idx_followups_due ON followups(due_date,status);
    """
    db.executescript(schema)
    db.commit()
