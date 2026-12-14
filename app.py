import json
import os
import sqlite3
from urllib.parse import urlparse
from uuid import uuid4

from cachelib.file import FileSystemCache
from flask import Flask, abort, flash, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from functions import (
    BASE_DIR,
    admin_required,
    allowed_file,
    close_db,
    get_db,
    parse_date,
    tr,
    translate,
)
from translations import TRANSLATIONS

app = Flask(__name__)


app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "cachelib"
app.config["SESSION_CACHELIB"] = FileSystemCache(
    cache_dir=os.path.join(BASE_DIR, "sessions"), threshold=500
)
Session(app)


app.config["UPLOAD_FOLDER"] = os.path.join(BASE_DIR, "uploads")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)


app.teardown_appcontext(close_db)


UNLEARNED_CARDS_SQL = """
    SELECT flashcards.id AS id, flashcards.subject_id AS subject_id,
           front, back, example
    FROM flashcards
    LEFT JOIN card_reviews
           ON flashcards.id = card_reviews.card_id AND card_reviews.user_id = ?
    WHERE card_reviews.known IS NOT 1
"""


@app.context_processor
def inject_t():
    """Сделать t() и lang доступными во всех шаблонах."""
    lang = session.get("lang", "ru")
    return {"t": lambda key: translate(key, lang), "lang": lang}


@app.errorhandler(413)
def too_large(error):
    """Файл больше MAX_CONTENT_LENGTH."""
    flash(tr("flash.too_large"))
    return redirect("/admin/upload")


@app.route("/lang/<code>")
def set_lang(code):
    """Запомнить язык интерфейса и вернуть человека на прошлую страницу."""
    if code in TRANSLATIONS:
        session["lang"] = code
    # Возвращаем только на страницы этого же сайта (защита от внешних ссылок)
    referrer = request.referrer or ""
    if urlparse(referrer).netloc == request.host:
        return redirect(referrer)
    return redirect("/")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")
    else:
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        if not username or not password:
            flash(tr("flash.enter_credentials"))
            return redirect("/login")
        db = get_db()
        row = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if row is None or not check_password_hash(row["hash"], password):
            flash(tr("flash.bad_credentials"))
            return redirect("/login")
        lang = session.get("lang")
        session.clear()
        if lang:
            session["lang"] = lang
        session["user_id"] = row["id"]
        session["is_admin"] = bool(row["is_admin"])
        flash(tr("flash.welcome"))
        return redirect("/")


@app.route("/logout")
def logout():
    lang = session.get("lang")
    session.clear()
    if lang:
        session["lang"] = lang
    
    return redirect("/")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")
    else:
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirmation = request.form.get("confirmation") or ""
        if not username or not password:
            flash(tr("flash.empty_credentials"))
            return redirect("/register")
        if password != confirmation:
            flash(tr("flash.password_mismatch"))
            return redirect("/register")
        if len(password) < 6:
            flash(tr("flash.password_short"))
            return redirect("/register")
        db = get_db()
        try:
            cursor = db.execute(
                "INSERT INTO users (username, hash) VALUES (?, ?)",
                (username, generate_password_hash(password)),
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash(tr("flash.username_taken"))
            return redirect("/register")
        # Как и при входе: чистим сессию, сохраняя язык
        lang = session.get("lang")
        session.clear()
        if lang:
            session["lang"] = lang
        session["user_id"] = cursor.lastrowid
        session["is_admin"] = False
        flash(tr("flash.registered"))
        return redirect("/")



@app.route("/")
def index():

    db = get_db()
    user_id = session.get("user_id")

    if user_id:
        deadlines = db.execute(
            """
            SELECT homework.id, title, due_date,
                   subjects.name AS subject_name, subjects.color AS subject_color
            FROM homework
            JOIN subjects ON homework.subject_id = subjects.id
            WHERE user_id = ? AND status != 'done'
            ORDER BY due_date
            LIMIT 5;
            """,
            (user_id,),
        ).fetchall()
    else:
        deadlines = []

    if user_id:
        due_cards = db.execute(
            "SELECT COUNT(*) FROM (" + UNLEARNED_CARDS_SQL + ")", (user_id,)
        ).fetchone()[0]
    else:
        due_cards = 0


    recent = db.execute(
        """
        SELECT materials.id, filename, kind, status, uploaded_at,
               subjects.name AS subject_name, subjects.color AS subject_color
        FROM materials
        JOIN subjects ON materials.subject_id = subjects.id
        ORDER BY uploaded_at DESC
        LIMIT 5;
        """
    ).fetchall()

    return render_template("index.html", deadlines=deadlines, due_cards=due_cards, recent=recent)

@app.route("/subjects")
def subjects():
    db = get_db()
    rows = db.execute("SELECT id, name, color FROM subjects ORDER BY name").fetchall()
    
    return render_template("subjects.html", subjects=rows)


@app.route("/subjects/<int:subject_id>")
def subject(subject_id):

    db = get_db()
    user_id = session.get("user_id")
    subject = db.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    if subject is None:
        flash(tr("flash.subject_not_found"))
        return redirect("/subjects")


    if user_id:
        homework = db.execute(
            "SELECT id, title, due_date, status FROM homework "
            "WHERE subject_id = ? AND user_id = ? ORDER BY due_date",
            (subject_id, user_id),
        ).fetchall()
    else:
        homework = []
    notes = db.execute(
        "SELECT id, title FROM notes WHERE subject_id = ?",
        (subject_id,),
    ).fetchall()
    cards = db.execute(
        "SELECT COUNT(*) FROM flashcards WHERE subject_id = ?",
        (subject_id,),
    ).fetchone()[0]
    exercises = db.execute(
        "SELECT id, kind, question FROM exercises WHERE subject_id = ?",
        (subject_id,),
    ).fetchall()


    return render_template("subject.html", subject=subject, homework=homework, notes=notes, cards=cards, exercises=exercises)



@app.route("/homework", methods=["GET", "POST"])
def homework():

    if request.method == "POST" and session.get("user_id") is None:
        flash(tr("flash.login_to_save_homework"))
        return redirect("/login")

    action = request.form.get("action")


    if action == "done":
        user_id = session.get("user_id")
        homework_id = request.form.get("id")
        if not homework_id:
            flash(tr("flash.no_homework_id"))
            return redirect(request.referrer or "/homework")
        db = get_db()
        cursor = db.execute(
            "UPDATE homework SET status = 'done', done_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND user_id = ?",
            (homework_id, user_id),
        )
        db.commit()
        if cursor.rowcount == 0:
            flash(tr("flash.homework_not_found"))
        else:
            flash(tr("flash.homework_done"))
        return redirect(request.referrer or "/homework")

    if action == "add":
        user_id = session.get("user_id")
        subject_id = request.form.get("subject_id")
        title = (request.form.get("title") or "").strip()
        description = (request.form.get("description") or "").strip()
        due_date = request.form.get("due_date")

        if not title or not due_date:
            flash(tr("flash.title_due_required"))
            return redirect(request.referrer or "/homework")

        due_date = parse_date(due_date)
        if due_date is None:
            flash(tr("flash.bad_date"))
            return redirect(request.referrer or "/homework")

        db = get_db()
        subject_exists = db.execute(
            "SELECT 1 FROM subjects WHERE id = ?", (subject_id,)
        ).fetchone()
        if not subject_exists:
            flash(tr("flash.bad_subject"))
            return redirect(request.referrer or "/homework")

        db.execute(
            "INSERT INTO homework (subject_id, user_id, title, description, due_date, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'todo', CURRENT_TIMESTAMP)",
            (subject_id, user_id, title, description, due_date),
        )
        db.commit()
        flash(tr("flash.homework_added"))
        return redirect("/homework")

    if request.method == "POST" and action not in ("done", "add"):
        return redirect("/homework")

    user_id = session.get("user_id")
    db = get_db()
    subjects = db.execute("SELECT id, name FROM subjects ORDER BY name").fetchall()

    selected_subject = None
    selected_status = None
    selected_due = None
    homework = []

    if user_id:

        try:
            selected_subject = int(request.args.get("subject"))
        except (TypeError, ValueError):
            selected_subject = None
        selected_status = request.args.get("status") or None
        selected_due = request.args.get("due") or None

        sql = """
            SELECT homework.id, title, due_date, status,
                   subjects.name AS subject_name, subjects.color AS subject_color
            FROM homework
            JOIN subjects ON homework.subject_id = subjects.id
            WHERE user_id = ?
        """
        params = [user_id]

        if selected_subject:
            sql += " AND subject_id = ?"
            params.append(selected_subject)
        if selected_status:
            sql += " AND status = ?"
            params.append(selected_status)
        if selected_due == "overdue":
            sql += " AND due_date < date('now') AND status != 'done'"
        elif selected_due == "week":
            sql += " AND due_date BETWEEN date('now') AND date('now', '+7 days')"

        sql += " ORDER BY due_date"
        homework = db.execute(sql, params).fetchall()

    return render_template(
        "homework.html",
        homework=homework,
        subjects=subjects,
        selected_subject=selected_subject,
        selected_status=selected_status,
        selected_due=selected_due,
    )



@app.route("/homework/<int:homework_id>")
def homework_detail(homework_id):
    if session.get("user_id") is None:
        flash(tr("flash.login_to_see_homework"))   
        return redirect("/login")
    else:
        user_id = session.get("user_id")
        db = get_db()
        hw = db.execute(
            "SELECT homework.*, subjects.name AS subject_name, subjects.color AS subject_color "
            "FROM homework JOIN subjects ON homework.subject_id = subjects.id "
            "WHERE homework.id = ? AND user_id = ?",
            (homework_id, user_id),
        ).fetchone()
        if hw is None:
            flash(tr("flash.homework_not_found"))
            return redirect("/homework")
        exercises = db.execute(
            "SELECT id, kind, question FROM exercises WHERE homework_id = ?",
            (homework_id,),
        ).fetchall()
        return render_template("homework_detail.html", hw=hw, exercises=exercises)
   

@app.route("/cards")
def cards():

    db = get_db()
    q = request.args.get("q", "").strip()
    selected_subject = request.args.get("subject", type=int)
    if q:
        pattern = "%" + q.casefold() + "%"
        cards = db.execute(
            """
            SELECT front, back, subjects.name AS subject_name, subjects.color AS subject_color
            FROM flashcards
            JOIN subjects ON flashcards.subject_id = subjects.id
            WHERE casefold(front) LIKE ? OR casefold(back) LIKE ?
            """,
            (pattern, pattern),
        ).fetchall()
    else:
        cards = []

    decks = [
        dict(row)
        for row in db.execute(
            """
            SELECT subjects.id, name, color, COUNT(flashcards.id) AS total
            FROM subjects LEFT JOIN flashcards ON flashcards.subject_id = subjects.id
            GROUP BY subjects.id
            ORDER BY name
            """
        ).fetchall()
    ]

    user_id = session.get("user_id")
    if user_id:
        due_by_subject = {
            row["subject_id"]: row["n"]
            for row in db.execute(
                "SELECT subject_id, COUNT(*) AS n FROM (" + UNLEARNED_CARDS_SQL + ") "
                "GROUP BY subject_id",
                (user_id,),
            ).fetchall()
        }
        for d in decks:
            d["due"] = due_by_subject.get(d["id"], 0)
    else:
        for d in decks:
            d["due"] = d["total"]
    for d in decks:
        d["learned"] = d["total"] - d["due"]

    if selected_subject is not None:
        decks = [d for d in decks if d["id"] == selected_subject]

    return render_template(
        "cards.html", decks=decks, q=q, cards=cards, selected_subject=selected_subject
    )


@app.route("/cards/study", methods=["GET", "POST"])
def cards_study():
    # ?subject=<id> — повторять только карточки этого предмета
    subject_id = request.args.get("subject", type=int)
    study_url = "/cards/study"
    if subject_id is not None:
        study_url += f"?subject={subject_id}"

    user_id = session.get("user_id")

    if request.method == "POST":
        if user_id is None:
            flash(tr("flash.login_to_save_progress"))
            return redirect("/login")
        card_id = request.form.get("card_id")
        known = request.form.get("known") == "1"
        db = get_db()
        if db.execute("SELECT 1 FROM flashcards WHERE id = ?", (card_id,)).fetchone() is None:
            flash(tr("flash.card_not_found"))
            return redirect(study_url)

        db.execute(
            "INSERT INTO card_reviews (card_id, user_id, known) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, card_id) DO UPDATE SET "
            "known = excluded.known, reviewed_at = CURRENT_TIMESTAMP",
            (card_id, user_id, int(known)),
        )
        db.commit()
        return redirect(study_url)

    # Вошедшему — только невыученные карточки, гостю — все
    if user_id:
        sql, params = UNLEARNED_CARDS_SQL, [user_id]
    else:
        sql, params = "SELECT * FROM flashcards WHERE 1 = 1", []
    if subject_id is not None:
        sql += " AND flashcards.subject_id = ?"
        params.append(subject_id)

    db = get_db()
    card = db.execute(sql + " ORDER BY RANDOM() LIMIT 1", params).fetchone()
    left = db.execute("SELECT COUNT(*) FROM (" + sql + ")", params).fetchone()[0]

    return render_template("study.html", card=card, left=left, study_url=study_url)


@app.route("/notes")
def notes():
    selected_subject = request.args.get("subject") or None
    q = request.args.get("q", "").strip()
    sql = """
        SELECT notes.id, title, updated_at,
               subjects.name AS subject_name, subjects.color AS subject_color
        FROM notes JOIN subjects ON notes.subject_id = subjects.id
        WHERE 1 = 1
    """
    params = []
    if selected_subject:
        sql += " AND subject_id = ?"
        params.append(selected_subject)
    if q:
        sql += " AND (casefold(title) LIKE ? OR casefold(body) LIKE ?)"
        pattern = "%" + q.casefold() + "%"
        params.extend([pattern, pattern])
    sql += " ORDER BY updated_at DESC"
    db = get_db()
    notes = db.execute(sql, params).fetchall()
    subjects = db.execute("SELECT id, name, color FROM subjects ORDER BY name").fetchall()

    return render_template(
        "notes.html", notes=notes, subjects=subjects, selected_subject=selected_subject, q=q
    )


@app.route("/notes/<int:note_id>")
def note_detail(note_id):

    note = get_db().execute(
        "SELECT notes.*, subjects.name AS subject_name, subjects.color AS subject_color "
        "FROM notes JOIN subjects ON notes.subject_id = subjects.id WHERE notes.id = ?",
        (note_id,),
    ).fetchone()
    if not note:
        abort(404)
    cards = get_db().execute(
        "SELECT front, back FROM flashcards WHERE note_id = ?",
        (note_id,),
    ).fetchall()
    
    return render_template("note_detail.html", note=note, cards=cards)    


@app.route("/exercises")
def exercises():

    db = get_db()


    try:
        selected_subject = int(request.args.get("subject"))
    except (TypeError, ValueError):
        selected_subject = None


    sql = """
        SELECT exercises.id, kind, question,
               subjects.name AS subject_name, subjects.color AS subject_color,
               homework.title AS homework_title
        FROM exercises
        JOIN subjects ON exercises.subject_id = subjects.id
        LEFT JOIN homework ON exercises.homework_id = homework.id
    """
    params = []
    if selected_subject is not None:
        sql += " WHERE exercises.subject_id = ?"
        params.append(selected_subject)
    sql += " ORDER BY exercises.id"

    exercises = db.execute(sql, params).fetchall()
    subjects = db.execute("SELECT id, name FROM subjects ORDER BY name").fetchall()

    return render_template(
        "exercises.html",
        exercises=exercises,
        subjects=subjects,
        selected_subject=selected_subject,
    )


@app.route("/exercises/<int:exercise_id>", methods=["GET", "POST"])
def exercise(exercise_id):

    exercise = get_db().execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    if exercise is None:
        abort(404)

    if exercise["kind"] == "choice" and exercise["options"]:
        options = json.loads(exercise["options"])
    else:
        options = []

    result = None

    if request.method == "POST":
        given = request.form.get("answer", "").strip()
        is_correct = given.lower() == exercise["answer"].strip().lower()
        if session.get("user_id"):
            db = get_db()
            db.execute(
                "INSERT INTO exercise_attempts (exercise_id, user_id, given_answer, is_correct, attempted_at) "
                "VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)",
                (exercise_id, session["user_id"], given, int(is_correct)),
            )
            db.commit()
        else:
            flash(tr("flash.login_to_save_attempts"))
        result = {"given_answer": given, "is_correct": is_correct, "answer": exercise["answer"]}

    return render_template("exercise.html", exercise=exercise, options=options, result=result)



# =============================================================================
# АДМИНКА (только is_admin)
# =============================================================================
@app.route("/admin/upload", methods=["GET", "POST"])
@admin_required
def admin_upload():
    db = get_db()

    if request.method == "POST":
        file = request.files.get("file")
        subject_id = request.form.get("subject_id")
        if not file or file.filename == "":
            flash(tr("flash.choose_file"))
            return redirect("/admin/upload")
        if not allowed_file(file.filename):
            flash(tr("flash.bad_file_type"))
            return redirect("/admin/upload")
        if db.execute("SELECT 1 FROM subjects WHERE id = ?", (subject_id,)).fetchone() is None:
            flash(tr("flash.choose_subject"))
            return redirect("/admin/upload")

        # secure_filename выкидывает кириллицу и хангыль, поэтому расширение берём
        # из исходного имени. Случайный префикс не даёт одноимённым файлам
        # перезаписать друг друга.
        stem, ext = file.filename.rsplit(".", 1)
        ext = ext.lower()
        filename = f"{uuid4().hex[:8]}_{secure_filename(stem)[:100] or 'file'}.{ext}"
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

        kind = "image" if ext in {"png", "jpg", "jpeg"} else ext
        db.execute(
            "INSERT INTO materials (subject_id, filename, kind, status, uploaded_at) "
            "VALUES (?, ?, ?, 'new', CURRENT_TIMESTAMP)",
            (subject_id, filename, kind),
        )
        db.commit()
        flash(tr("flash.file_uploaded"))
        return redirect("/admin/upload")

    subjects = db.execute("SELECT id, name FROM subjects ORDER BY name").fetchall()
    materials = db.execute(
        """
        SELECT materials.id, filename, kind, status, uploaded_at,
               subjects.name AS subject_name, subjects.color AS subject_color
        FROM materials
        JOIN subjects ON materials.subject_id = subjects.id
        ORDER BY uploaded_at DESC
        LIMIT 20
        """
    ).fetchall()
    return render_template("admin_upload.html", subjects=subjects, materials=materials)


# Имя таблицы в SQL подставляется только из этого словаря
ADMIN_TABLES = {
    "subject": "subjects",
    "note": "notes",
    "card": "flashcards",
    "exercise": "exercises",
    "homework": "homework",
}

# Обязательные поля и ключи их названий в translations.py
ADMIN_REQUIRED = {
    "subject": {"name": "field.name"},
    "note": {"subject_id": "field.subject", "title": "field.title"},
    "card": {"subject_id": "field.subject", "front": "field.front", "back": "field.back"},
    "exercise": {
        "subject_id": "field.subject",
        "kind": "field.kind",
        "question": "field.question",
        "answer": "field.answer",
    },
    "homework": {"subject_id": "field.subject", "title": "field.name", "due_date": "field.due_date"},
}


def admin_form_fields(kind):
    """Поля из формы admin_edit.html; ключи совпадают со столбцами таблицы."""

    def text(name):
        return request.form.get(name, "").strip()

    if kind == "subject":
        return {"name": text("name"), "color": request.form.get("color") or None}

    fields = {"subject_id": request.form.get("subject_id")}
    if kind == "note":
        fields["title"] = text("title")
        fields["body"] = text("body")
    elif kind == "card":
        fields["note_id"] = request.form.get("note_id") or None
        fields["front"] = text("front")
        fields["back"] = text("back")
        fields["example"] = text("example")
    elif kind == "exercise":
        fields["homework_id"] = request.form.get("homework_id") or None
        fields["kind"] = request.form.get("exercise_kind")
        fields["question"] = text("question")
        fields["answer"] = text("answer")
        options = [line.strip() for line in text("options").splitlines() if line.strip()]
        is_choice = fields["kind"] == "choice"
        fields["options"] = json.dumps(options, ensure_ascii=False) if is_choice else None
    elif kind == "homework":
        fields["title"] = text("title")
        fields["description"] = text("description")
        fields["due_date"] = request.form.get("due_date")
        fields["status"] = request.form.get("status")
    return fields


def admin_form_error(kind, fields):
    """Текст ошибки или None, если всё заполнено правильно."""
    for name, label in ADMIN_REQUIRED[kind].items():
        if not fields[name]:
            return tr("flash.fill_field").format(field=tr(label))
    if kind == "exercise" and fields["kind"] == "choice":
        options = [option.lower() for option in json.loads(fields["options"])]
        if len(options) < 2 or fields["answer"].lower() not in options:
            return tr("flash.bad_options")
    if kind == "homework" and parse_date(fields["due_date"]) is None:
        return tr("flash.bad_date")
    return None


@app.route("/admin/edit/<kind>", methods=["GET", "POST"])
@app.route("/admin/edit/<kind>/<int:item_id>", methods=["GET", "POST"])
@admin_required
def admin_edit(kind, item_id=None):
    # /admin/edit/note — новый конспект, /admin/edit/note/5 — правка конспекта 5
    if kind not in ADMIN_TABLES:
        abort(404)
    table = ADMIN_TABLES[kind]
    db = get_db()

    item = None
    if item_id is not None:
        item = db.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()
        if item is None:
            abort(404)

    if request.method == "POST":
        fields = admin_form_fields(kind)
        error = admin_form_error(kind, fields)
        if error:
            flash(error)
            return redirect(request.path)

        # Новая домашка принадлежит тому, кто её создал; при правке владелец не меняется
        if kind == "homework" and item is None:
            fields["user_id"] = session["user_id"]

        try:
            if item is None:
                columns = ", ".join(fields)
                marks = ", ".join("?" for _ in fields)
                db.execute(
                    f"INSERT INTO {table} ({columns}) VALUES ({marks})",
                    tuple(fields.values()),
                )
            else:
                changes = ", ".join(f"{column} = ?" for column in fields)
                if kind == "note":
                    changes += ", updated_at = CURRENT_TIMESTAMP"
                db.execute(
                    f"UPDATE {table} SET {changes} WHERE id = ?",
                    (*fields.values(), item_id),
                )
            db.commit()
        except sqlite3.IntegrityError:
            flash(tr("flash.save_failed"))
            return redirect(request.path)

        flash(tr("flash.saved"))
        return redirect("/admin/upload")

    # В базе варианты лежат JSON-строкой, а в форме — по одному в строке
    if kind == "exercise" and item and item["options"]:
        item = dict(item)
        item["options"] = "\n".join(json.loads(item["options"]))

    subjects = db.execute("SELECT id, name FROM subjects ORDER BY name").fetchall()
    notes = []
    homework = []
    if kind == "card":
        notes = db.execute("SELECT id, title FROM notes ORDER BY title").fetchall()
    elif kind == "exercise":
        homework = db.execute("SELECT id, title FROM homework ORDER BY title").fetchall()

    return render_template(
        "admin_edit.html",
        kind=kind,
        item=item,
        subjects=subjects,
        notes=notes,
        homework=homework,
    )
