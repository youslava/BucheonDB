import os
import sqlite3
from datetime import date
from functools import wraps

from flask import g, redirect, session

from translations import TRANSLATIONS

# Путь к базе считаем от папки проекта, чтобы запуск не зависел от текущей папки
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "database.db")

# Какие расширения можно загружать в админке
ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "png", "jpg", "jpeg"}


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        # LIKE в SQLite не различает регистр только у латиницы, поэтому для поиска
        # приводим текст сами
        g.db.create_function("casefold", 1, lambda s: (s or "").casefold())
    return g.db


def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def translate(key, lang):
    return TRANSLATIONS.get(lang, TRANSLATIONS["ru"]).get(key, key)


def tr(key):
    """Перевод на язык текущего посетителя (для сообщений из app.py)."""
    return translate(key, session.get("lang", "ru"))



def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function



def admin_required(f):
    """Пускает дальше только администратора (в сессии is_admin)."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function


def allowed_file(filename):
    """True, если у файла есть расширение и оно в ALLOWED_EXTENSIONS."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def parse_date(text):
    """Дата в виде "ГГГГ-ММ-ДД"; для всего остального — None."""
    try:
        return date.fromisoformat(text or "").isoformat()
    except ValueError:
        return None
