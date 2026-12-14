-- Пользователи. is_admin = 1 у владельца сайта
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL COLLATE NOCASE,
    hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1))
);

-- Предметы
CREATE TABLE subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    color TEXT
);

-- Загруженные файлы
CREATE TABLE materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    filename TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'processed')),
    uploaded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Конспекты
CREATE TABLE notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    material_id INTEGER REFERENCES materials(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Карточки
CREATE TABLE flashcards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    example TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Прогресс по карточкам: у каждого пользователя своя отметка на каждую карточку.
-- known = 1 — карточка пройдена, 0 — ещё нет. Новая отметка заменяет старую.
CREATE TABLE card_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    card_id INTEGER NOT NULL REFERENCES flashcards(id) ON DELETE CASCADE,
    reviewed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    known INTEGER NOT NULL CHECK (known IN (0, 1)),
    UNIQUE (user_id, card_id)
);

-- Домашки: у каждого пользователя свои
CREATE TABLE homework (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    title TEXT NOT NULL,
    description TEXT,
    due_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'in_progress', 'done')),
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    done_at DATETIME
);

-- Упражнения
CREATE TABLE exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id),
    homework_id INTEGER REFERENCES homework(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('choice', 'fill_in', 'translation')),
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    options TEXT  -- JSON-список вариантов, только для kind = 'choice'
);

-- Попытки выполнения: у каждого пользователя свои
CREATE TABLE exercise_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    given_answer TEXT NOT NULL,
    is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
    attempted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
