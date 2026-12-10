from __future__ import annotations

import base64
import hashlib
import hmac
import html
import logging
import math
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Sequence

import streamlit as st



APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "quiz_arena.db"
LOG_PATH = APP_DIR / "quiz_arena.log"

MAX_QUESTION_LENGTH = 500
MAX_OPTION_LENGTH = 120
MAX_QUIZ_TITLE_LENGTH = 80
MAX_DESCRIPTION_LENGTH = 400
MAX_PLAYER_NAME_LENGTH = 24
MIN_TIME_LIMIT = 5
MAX_TIME_LIMIT = 120
BASE_POINTS = 1000
SPEED_BONUS = 500
ATTEMPT_TTL_SECONDS = 24 * 60 * 60
SQLITE_BUSY_TIMEOUT_MS = 15_000

MAX_TOTAL_QUESTIONS = 2000
MAX_TOTAL_QUIZZES = 300
MAX_QUESTIONS_PER_QUIZ = 50
MAX_ACTIVE_ATTEMPTS = 200
ATTEMPT_START_COOLDOWN_SECONDS = 5
CLEANUP_INTERVAL_SECONDS = 10 * 60

ADMIN_HASH_ENV = "QUIZARENA_ADMIN_HASH"
ADMIN_SESSION_TTL_SECONDS = 30 * 60
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
MAX_PASSWORD_INPUT_LENGTH = 256
MIN_ADMIN_PASSWORD_LENGTH = 12
PBKDF2_ITERATIONS = 600_000
PBKDF2_MIN_ITERATIONS = 100_000
PBKDF2_MAX_ITERATIONS = 5_000_000

PAGE_HOME = "Início"
PAGE_PLAY = "Jogar"
PAGE_RANKING = "Ranking"
PAGE_QUESTIONS = "Banco de perguntas"
PAGE_BUILDER = "Montar quizzes"
PAGE_ADMIN = "Administração"
PUBLIC_PAGES = (PAGE_HOME, PAGE_PLAY, PAGE_RANKING)
ADMIN_PAGES = (PAGE_QUESTIONS, PAGE_BUILDER)

PLAYER_NAME_PATTERN = re.compile(r"\w[\w .\-]*")
ADMIN_HASH_PATTERN = re.compile(r"pbkdf2_sha256\$\d{6,7}\$[A-Za-z0-9+/=]{16,64}\$[A-Za-z0-9+/=]{40,64}")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")
_MARKDOWN_SPECIALS = re.compile(r"([\\`*_{}\[\]()#+\-.!|~<>$:])")



logger = logging.getLogger("quiz_arena")
logger.setLevel(logging.INFO)
if not logger.handlers:
    try:
        file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        logger.addHandler(file_handler)
    except OSError:
        logging.basicConfig(level=logging.INFO)


def _restrict_file_permissions() -> None:
    if os.name != "posix":
        return
    for path in (
        DB_PATH,
        DB_PATH.with_name(DB_PATH.name + "-wal"),
        DB_PATH.with_name(DB_PATH.name + "-shm"),
        LOG_PATH,
    ):
        try:
            if path.exists():
                os.chmod(path, 0o600)
        except OSError:
            logger.warning("Não foi possível restringir as permissões de %s", path.name)


CUSTOM_CSS = """
<style>
:root {
    --qa-bg: #090b12;
    --qa-panel: #121622;
    --qa-panel-2: #191f2d;
    --qa-text: #f2f4fa;
    --qa-muted: #9aa4b7;
    --qa-red: #ff4655;
    --qa-yellow: #ffc857;
    --qa-blue: #4ea1ff;
    --qa-purple: #a78bfa;
}
.stApp {
    background: radial-gradient(circle at 85% 0%, #1b1730 0%, var(--qa-bg) 42%);
    color: var(--qa-text);
}
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #111522 0%, #0b0e16 100%);
    border-right: 1px solid #252b3b;
}
[data-testid="stHeader"] { background: rgba(9, 11, 18, 0.86); }
h1, h2, h3 { letter-spacing: -0.035em; }
h1 { color: #ffffff; }
.qa-muted { color: var(--qa-muted); }
.qa-kicker {
    color: var(--qa-yellow); font-size: .78rem; font-weight: 800;
    letter-spacing: .16em; text-transform: uppercase;
}
.qa-logo {
    font-weight: 900; letter-spacing: -.055em; font-size: 1.55rem;
    color: #fff; padding: .35rem 0 .8rem 0;
}
.qa-logo span { color: var(--qa-red); }
div[data-testid="stMetric"] {
    background: linear-gradient(145deg, #191f2d, #111622);
    border: 1px solid #2b3244; padding: 14px 16px; border-radius: 15px;
}
div[data-testid="stMetricLabel"] { color: #aab3c4; }
div[data-testid="stMetricValue"] { color: #ffffff; }
.stButton > button, .stFormSubmitButton > button {
    border: 1px solid #3a4358; border-radius: 10px;
    background: linear-gradient(110deg, #ff4655, #a78bfa);
    color: white; font-weight: 750; min-height: 2.7rem;
}
.stButton > button:hover, .stFormSubmitButton > button:hover {
    border-color: #ffffff; color: white; filter: brightness(1.08);
}
.stTextInput input, .stTextArea textarea, .stNumberInput input,
[data-baseweb="select"] > div, [data-baseweb="input"] > div {
    background-color: #111622 !important; color: #f2f4fa !important;
    border-color: #343d52 !important; border-radius: 9px !important;
}
.stRadio label, .stCheckbox label { color: #e7eaf2 !important; }
hr { border-color: #2b3244; }
[data-testid="stDataFrame"] { border: 1px solid #2b3244; border-radius: 12px; }
[data-testid="stAlert"] { border-radius: 12px; }
</style>
"""



@contextmanager
def db_connection() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(
        DB_PATH,
        timeout=SQLITE_BUSY_TIMEOUT_MS / 1000,
        isolation_level="DEFERRED",
    )
    connection.row_factory = sqlite3.Row
    try:
        connection.execute(f"PRAGMA busy_timeout = {int(SQLITE_BUSY_TIMEOUT_MS)}")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA trusted_schema = OFF")
        yield connection
        if connection.in_transaction:
            connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


@contextmanager
def write_transaction(connection: sqlite3.Connection) -> Iterator[None]:
    nested = connection.in_transaction
    if nested:
        connection.execute("SAVEPOINT quiz_arena_write")
    else:
        connection.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        if nested:
            connection.execute("ROLLBACK TO SAVEPOINT quiz_arena_write")
            connection.execute("RELEASE SAVEPOINT quiz_arena_write")
        else:
            connection.rollback()
        raise
    else:
        if nested:
            connection.execute("RELEASE SAVEPOINT quiz_arena_write")
        else:
            connection.commit()


_KNOWN_TABLES = frozenset({"questions", "options", "quizzes", "quiz_questions", "attempts", "answers", "auth_failures"})


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    if table not in _KNOWN_TABLES:
        raise ValueError("Tabela desconhecida.")
    return {str(row["name"]) for row in connection.execute(f'PRAGMA table_info("{table}")')}


def _migrate_quiz_description_check(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'quizzes'"
    ).fetchone()
    schema_sql = str(row["sql"] or "") if row else ""
    compact_schema = re.sub(r"\s+", "", schema_sql.lower())
    if "check(length(description)<=400)" in compact_schema:
        return

    foreign_keys_enabled = bool(connection.execute("PRAGMA foreign_keys").fetchone()[0])
    if connection.in_transaction:
        raise sqlite3.OperationalError("Migração solicitada durante uma transação ativa.")

    try:
        if foreign_keys_enabled:
            connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            CREATE TABLE quizzes_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 80),
                description TEXT NOT NULL DEFAULT '' CHECK(length(description) <= 400),
                created_at REAL NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO quizzes_new(id, title, description, created_at)
            SELECT id, title, substr(COALESCE(description, ''), 1, 400), created_at
            FROM quizzes
            """
        )
        connection.execute("DROP TABLE quizzes")
        connection.execute("ALTER TABLE quizzes_new RENAME TO quizzes")
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        if foreign_keys_enabled:
            connection.execute("PRAGMA foreign_keys = ON")

    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.IntegrityError("A migração detectou referências inconsistentes no banco.")


def cleanup_abandoned_attempts(connection: sqlite3.Connection, now: float | None = None) -> int:
    current_time = time.time() if now is None else float(now)
    cutoff = current_time - ATTEMPT_TTL_SECONDS
    with write_transaction(connection):
        cursor = connection.execute(
            "DELETE FROM attempts WHERE finished_at IS NULL AND started_at < ?",
            (cutoff,),
        )
    return max(0, int(cursor.rowcount))


def purge_old_login_failures(connection: sqlite3.Connection, now: float | None = None) -> None:
    current_time = time.time() if now is None else float(now)
    with write_transaction(connection):
        connection.execute(
            "DELETE FROM auth_failures WHERE failed_at < ?",
            (current_time - LOGIN_WINDOW_SECONDS,),
        )


def init_db(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prompt TEXT NOT NULL CHECK(length(trim(prompt)) BETWEEN 1 AND 500),
            time_limit INTEGER NOT NULL CHECK(time_limit BETWEEN 5 AND 120),
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS options (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
            option_text TEXT NOT NULL CHECK(length(trim(option_text)) BETWEEN 1 AND 120),
            is_correct INTEGER NOT NULL CHECK(is_correct IN (0, 1)),
            position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 4),
            UNIQUE(question_id, position)
        );

        CREATE TABLE IF NOT EXISTS quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 80),
            description TEXT NOT NULL DEFAULT '' CHECK(length(description) <= 400),
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS quiz_questions (
            quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
            question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE RESTRICT,
            position INTEGER NOT NULL CHECK(position >= 1),
            PRIMARY KEY(quiz_id, question_id),
            UNIQUE(quiz_id, position)
        );

        CREATE TABLE IF NOT EXISTS attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE RESTRICT,
            player_name TEXT NOT NULL CHECK(length(trim(player_name)) BETWEEN 1 AND 24),
            score INTEGER NOT NULL DEFAULT 0 CHECK(score >= 0),
            correct_count INTEGER NOT NULL DEFAULT 0 CHECK(correct_count >= 0),
            total_questions INTEGER NOT NULL CHECK(total_questions >= 1),
            started_at REAL NOT NULL,
            finished_at REAL,
            elapsed_ms INTEGER CHECK(elapsed_ms IS NULL OR elapsed_ms >= 0),
            question_started_at REAL,
            resume_token_hash TEXT
        );

        CREATE TABLE IF NOT EXISTS answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
            question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE RESTRICT,
            selected_option_id INTEGER NOT NULL REFERENCES options(id) ON DELETE RESTRICT,
            is_correct INTEGER NOT NULL CHECK(is_correct IN (0, 1)),
            elapsed_ms INTEGER NOT NULL CHECK(elapsed_ms >= 0),
            points_awarded INTEGER NOT NULL CHECK(points_awarded >= 0),
            timed_out INTEGER NOT NULL DEFAULT 0 CHECK(timed_out IN (0, 1)),
            UNIQUE(attempt_id, question_id)
        );

        CREATE TABLE IF NOT EXISTS auth_failures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            failed_at REAL NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_quiz_questions_quiz ON quiz_questions(quiz_id, position);
        CREATE INDEX IF NOT EXISTS idx_attempts_leaderboard
            ON attempts(quiz_id, finished_at, score DESC, elapsed_ms ASC);
        CREATE INDEX IF NOT EXISTS idx_answers_attempt ON answers(attempt_id);
        CREATE INDEX IF NOT EXISTS idx_auth_failures_time ON auth_failures(failed_at);
        """
    )

    attempt_columns = _table_columns(connection, "attempts")
    if "question_started_at" not in attempt_columns:
        connection.execute("ALTER TABLE attempts ADD COLUMN question_started_at REAL")
        connection.commit()
    if "resume_token_hash" not in attempt_columns:
        connection.execute("ALTER TABLE attempts ADD COLUMN resume_token_hash TEXT")
        connection.commit()

    if "timed_out" not in _table_columns(connection, "answers"):
        connection.execute(
            "ALTER TABLE answers ADD COLUMN timed_out INTEGER NOT NULL DEFAULT 0 CHECK(timed_out IN (0, 1))"
        )
        connection.commit()

    _migrate_quiz_description_check(connection)

    connection.execute(
        """UPDATE attempts SET question_started_at = started_at
           WHERE finished_at IS NULL AND question_started_at IS NULL"""
    )
    connection.commit()
    cleanup_abandoned_attempts(connection)
    purge_old_login_failures(connection)


@st.cache_resource(show_spinner=False)
def _runtime_state() -> dict[str, object]:
    return {"lock": threading.Lock(), "initialized": False, "last_cleanup": 0.0}


def ensure_database_ready(connection: sqlite3.Connection) -> None:

    state = _runtime_state()
    lock: threading.Lock = state["lock"] 
    with lock:
        schema_present = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'auth_failures'"
        ).fetchone() is not None
        if not state["initialized"] or not schema_present:
            init_db(connection)
            _restrict_file_permissions()
            state["initialized"] = True
            state["last_cleanup"] = time.time()
            return
        now = time.time()
        if now - float(state["last_cleanup"]) >= CLEANUP_INTERVAL_SECONDS:  # type: ignore[arg-type]
            cleanup_abandoned_attempts(connection, now)
            purge_old_login_failures(connection, now)
            state["last_cleanup"] = now



def clean_text(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("O texto informado precisa ser uma string.")
    normalized = unicodedata.normalize("NFKC", value)
    printable = "".join(ch for ch in normalized if ch.isprintable() or ch.isspace())
    return " ".join(printable.split()).strip()


def _validated_text(value: str, field_name: str, max_length: int, allow_empty: bool = False) -> str:
    result = clean_text(value)
    if not result and not allow_empty:
        raise ValueError(f"{field_name} não pode ficar vazio.")
    if len(result) > max_length:
        raise ValueError(f"{field_name} deve ter no máximo {max_length} caracteres.")
    return result


def validate_player_name(value: str) -> str:
    name = _validated_text(value, "O nome do jogador", MAX_PLAYER_NAME_LENGTH)
    if not PLAYER_NAME_PATTERN.fullmatch(name):
        raise ValueError(
            "O nome deve começar com letra ou número e usar apenas letras, números, "
            "espaço, ponto, hífen ou sublinhado."
        )
    return name


def _strict_int(value: object, field_name: str, minimum: int, maximum: int | None = None) -> int:
    if type(value) is not int:
        raise ValueError(f"{field_name} precisa ser um número inteiro.")
    if value < minimum or (maximum is not None and value > maximum):
        if maximum is None:
            raise ValueError(f"{field_name} deve ser no mínimo {minimum}.")
        raise ValueError(f"{field_name} deve estar entre {minimum} e {maximum}.")
    return value


def safe_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def escape_markdown(value: object) -> str:
    return _MARKDOWN_SPECIALS.sub(r"\\\1", str(value))


def calculate_points(is_correct: bool, elapsed_seconds: float, time_limit: int) -> int:
    try:
        safe_limit = max(1, int(time_limit))
    except (TypeError, ValueError, OverflowError):
        safe_limit = 1
    try:
        elapsed = float(elapsed_seconds)
    except (TypeError, ValueError, OverflowError):
        elapsed = float(safe_limit)
    if not math.isfinite(elapsed):
        elapsed = float(safe_limit)
    elapsed = max(0.0, elapsed)
    if not is_correct or elapsed > safe_limit:
        return 0
    remaining_ratio = max(0.0, min(1.0, 1.0 - (elapsed / safe_limit)))
    return BASE_POINTS + int(SPEED_BONUS * remaining_ratio)



def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${_b64(salt)}${_b64(derived)}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    if len(password) > MAX_PASSWORD_INPUT_LENGTH:
        return False
    try:
        algorithm, iterations_text, salt_b64, hash_b64 = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        if not (PBKDF2_MIN_ITERATIONS <= iterations <= PBKDF2_MAX_ITERATIONS):
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(hash_b64, validate=True)
    except ValueError:  
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def _secrets_file_exists() -> bool:
    candidates = (
        Path.cwd() / ".streamlit" / "secrets.toml",
        APP_DIR / ".streamlit" / "secrets.toml",
        Path.home() / ".streamlit" / "secrets.toml",
    )
    return any(path.is_file() for path in candidates)


def get_admin_password_hash() -> str | None:
    value: object = os.environ.get(ADMIN_HASH_ENV)
    if not value and _secrets_file_exists():
        try:
            value = st.secrets.get("admin_password_hash")
        except Exception:  
            logger.warning("Não foi possível ler admin_password_hash de secrets.toml.")
            value = None
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if not ADMIN_HASH_PATTERN.fullmatch(value):
        logger.warning("admin_password_hash está em formato inválido; área administrativa desativada.")
        return None
    return value


def login_lock_remaining(connection: sqlite3.Connection, now: float) -> float:
    row = connection.execute(
        """SELECT failed_at FROM auth_failures WHERE failed_at >= ?
           ORDER BY failed_at DESC LIMIT 1 OFFSET ?""",
        (now - LOGIN_WINDOW_SECONDS, LOGIN_MAX_FAILURES - 1),
    ).fetchone()
    if row is None:
        return 0.0
    return max(0.0, float(row["failed_at"]) + LOGIN_WINDOW_SECONDS - now)


def attempt_admin_login(connection: sqlite3.Connection, password: str) -> tuple[bool, str]:
    stored_hash = get_admin_password_hash()
    if stored_hash is None:
        return False, "A área administrativa não está configurada."
    now = time.time()
    remaining = login_lock_remaining(connection, now)
    if remaining > 0:
        minutes = max(1, math.ceil(remaining / 60))
        return False, f"Muitas tentativas incorretas. Tente novamente em {minutes} minuto(s)."
    if verify_password(password, stored_hash):
        with write_transaction(connection):
            connection.execute("DELETE FROM auth_failures")
        logger.info("Login administrativo bem-sucedido.")
        return True, ""
    with write_transaction(connection):
        connection.execute("INSERT INTO auth_failures(failed_at) VALUES (?)", (now,))
    logger.warning("Falha de login administrativo.")
    return False, "Senha incorreta."


def is_admin_session() -> bool:
    last_seen = st.session_state.get("admin_last_seen")
    if not isinstance(last_seen, float):
        return False
    now = time.time()
    if now - last_seen > ADMIN_SESSION_TTL_SECONDS or now < last_seen:
        logout_admin()
        return False
    st.session_state["admin_last_seen"] = now
    return True


def logout_admin() -> None:
    st.session_state.pop("admin_last_seen", None)



def get_quizzes(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT q.id, q.title, q.description, q.created_at,
               COUNT(qq.question_id) AS question_count,
               (SELECT COUNT(*) FROM attempts a
                 WHERE a.quiz_id = q.id AND a.finished_at IS NOT NULL) AS plays,
               (SELECT COUNT(*) FROM attempts a WHERE a.quiz_id = q.id) AS attempt_count
        FROM quizzes q
        LEFT JOIN quiz_questions qq ON qq.quiz_id = q.id
        GROUP BY q.id
        ORDER BY q.created_at DESC, q.id DESC
        """
    ).fetchall()


def get_questions(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT q.id, q.prompt, q.time_limit, q.created_at,
               COUNT(o.id) AS option_count,
               COALESCE(SUM(o.is_correct), 0) AS correct_count,
               (SELECT COUNT(*) FROM quiz_questions qq
                 WHERE qq.question_id = q.id) AS quiz_usage
        FROM questions q
        LEFT JOIN options o ON o.question_id = q.id
        GROUP BY q.id
        ORDER BY q.created_at DESC, q.id DESC
        """
    ).fetchall()


def get_quiz_question_ids(connection: sqlite3.Connection, quiz_id: int) -> list[int]:
    rows = connection.execute(
        "SELECT question_id FROM quiz_questions WHERE quiz_id = ? ORDER BY position",
        (quiz_id,),
    ).fetchall()
    return [int(row[0]) for row in rows]


def get_question(connection: sqlite3.Connection, question_id: int) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT id, prompt, time_limit FROM questions WHERE id = ?",
        (question_id,),
    ).fetchone()


def get_public_options(connection: sqlite3.Connection, question_id: int) -> list[sqlite3.Row]:
    return connection.execute(
        "SELECT id, option_text FROM options WHERE question_id = ? ORDER BY position",
        (question_id,),
    ).fetchall()


def question_is_well_formed(connection: sqlite3.Connection, question_id: int) -> bool:
    row = connection.execute(
        """SELECT COUNT(*) AS option_count, COALESCE(SUM(is_correct), 0) AS correct_count
           FROM options WHERE question_id = ?""",
        (question_id,),
    ).fetchone()
    return int(row["option_count"]) == 4 and int(row["correct_count"]) == 1



def create_question(
    connection: sqlite3.Connection,
    prompt: str,
    option_texts: Sequence[str],
    correct_position: int,
    time_limit: int,
) -> int:
    clean_prompt = _validated_text(prompt, "O enunciado", MAX_QUESTION_LENGTH)
    if isinstance(option_texts, (str, bytes)) or not isinstance(option_texts, Sequence):
        raise ValueError("As alternativas precisam ser uma sequência com quatro textos.")
    if len(option_texts) != 4:
        raise ValueError("A pergunta precisa conter exatamente quatro alternativas.")
    clean_options = [
        _validated_text(option, f"A alternativa {position}", MAX_OPTION_LENGTH)
        for position, option in enumerate(option_texts, start=1)
    ]
    if len({option.casefold() for option in clean_options}) != 4:
        raise ValueError("As quatro alternativas precisam ser diferentes.")
    valid_correct_position = _strict_int(correct_position, "A posição correta", 1, 4)
    valid_time_limit = _strict_int(time_limit, "O tempo limite", MIN_TIME_LIMIT, MAX_TIME_LIMIT)

    with write_transaction(connection):
        total = connection.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        if int(total) >= MAX_TOTAL_QUESTIONS:
            raise ValueError(f"O banco atingiu o limite de {MAX_TOTAL_QUESTIONS} perguntas.")
        cursor = connection.execute(
            "INSERT INTO questions(prompt, time_limit, created_at) VALUES (?, ?, ?)",
            (clean_prompt, valid_time_limit, time.time()),
        )
        question_id = int(cursor.lastrowid)
        connection.executemany(
            """INSERT INTO options(question_id, option_text, is_correct, position)
               VALUES (?, ?, ?, ?)""",
            [
                (question_id, text, int(position == valid_correct_position), position)
                for position, text in enumerate(clean_options, start=1)
            ],
        )
    return question_id


def create_quiz(
    connection: sqlite3.Connection,
    title: str,
    description: str,
    question_ids: Sequence[int],
) -> int:
    clean_title = _validated_text(title, "O nome do quiz", MAX_QUIZ_TITLE_LENGTH)
    clean_description = _validated_text(
        description, "A descrição", MAX_DESCRIPTION_LENGTH, allow_empty=True
    )
    if isinstance(question_ids, (str, bytes)) or not isinstance(question_ids, Sequence):
        raise ValueError("Selecione pelo menos uma pergunta válida.")
    if not question_ids:
        raise ValueError("Um quiz precisa ter pelo menos uma pergunta.")
    if len(question_ids) > MAX_QUESTIONS_PER_QUIZ:
        raise ValueError(f"Um quiz pode ter no máximo {MAX_QUESTIONS_PER_QUIZ} perguntas.")
    normalized_ids = [_strict_int(qid, "O ID da pergunta", 1) for qid in question_ids]
    if len(set(normalized_ids)) != len(normalized_ids):
        raise ValueError("O quiz não pode conter perguntas duplicadas.")

    with write_transaction(connection):
        total = connection.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0]
        if int(total) >= MAX_TOTAL_QUIZZES:
            raise ValueError(f"O sistema atingiu o limite de {MAX_TOTAL_QUIZZES} quizzes.")
        placeholders = ",".join("?" for _ in normalized_ids)  # só "?", nunca dados
        existing = connection.execute(
            f"SELECT id FROM questions WHERE id IN ({placeholders})",
            tuple(normalized_ids),
        ).fetchall()
        if set(normalized_ids) - {int(row["id"]) for row in existing}:
            raise ValueError("Uma ou mais perguntas selecionadas não existem mais. Atualize a página.")
        for qid in normalized_ids:
            if not question_is_well_formed(connection, qid):
                raise ValueError(f"A pergunta #{qid} está com configuração inválida.")

        cursor = connection.execute(
            "INSERT INTO quizzes(title, description, created_at) VALUES (?, ?, ?)",
            (clean_title, clean_description, time.time()),
        )
        quiz_id = int(cursor.lastrowid)
        connection.executemany(
            "INSERT INTO quiz_questions(quiz_id, question_id, position) VALUES (?, ?, ?)",
            [(quiz_id, qid, position) for position, qid in enumerate(normalized_ids, start=1)],
        )
    return quiz_id


def delete_question(connection: sqlite3.Connection, question_id: int) -> None:
    valid_id = _strict_int(question_id, "O ID da pergunta", 1)
    with write_transaction(connection):
        if connection.execute("SELECT 1 FROM questions WHERE id = ?", (valid_id,)).fetchone() is None:
            raise ValueError("Esta pergunta não existe mais.")
        if connection.execute(
            "SELECT 1 FROM quiz_questions WHERE question_id = ? LIMIT 1", (valid_id,)
        ).fetchone():
            raise ValueError("Esta pergunta está vinculada a um quiz e não pode ser excluída.")
        if connection.execute(
            "SELECT 1 FROM answers WHERE question_id = ? LIMIT 1", (valid_id,)
        ).fetchone():
            raise ValueError("Esta pergunta possui respostas registradas e não pode ser excluída.")
        connection.execute("DELETE FROM questions WHERE id = ?", (valid_id,))


def delete_quiz(connection: sqlite3.Connection, quiz_id: int) -> None:
    valid_id = _strict_int(quiz_id, "O ID do quiz", 1)
    with write_transaction(connection):
        if connection.execute("SELECT 1 FROM quizzes WHERE id = ?", (valid_id,)).fetchone() is None:
            raise ValueError("Este quiz não existe mais.")
        if connection.execute("SELECT 1 FROM attempts WHERE quiz_id = ? LIMIT 1", (valid_id,)).fetchone():
            raise ValueError("Este quiz possui partidas registradas e não pode ser excluído.")
        connection.execute("DELETE FROM quizzes WHERE id = ?", (valid_id,))



def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def start_attempt(connection: sqlite3.Connection, quiz_id: int, player_name: str) -> tuple[int, str]:
    valid_quiz_id = _strict_int(quiz_id, "O ID do quiz", 1)
    valid_player_name = validate_player_name(player_name)
    now = time.time()
    resume_token = secrets.token_urlsafe(32)
    with write_transaction(connection):
        active = connection.execute(
            "SELECT COUNT(*) FROM attempts WHERE finished_at IS NULL"
        ).fetchone()[0]
        if int(active) >= MAX_ACTIVE_ATTEMPTS:
            raise ValueError("Há muitas partidas em andamento no momento. Tente novamente mais tarde.")
        if connection.execute("SELECT 1 FROM quizzes WHERE id = ?", (valid_quiz_id,)).fetchone() is None:
            raise ValueError("Este quiz não existe mais. Atualize a página.")
        question_ids = get_quiz_question_ids(connection, valid_quiz_id)
        if not question_ids:
            raise ValueError("Este quiz não possui perguntas.")
        placeholders = ",".join("?" for _ in question_ids)
        validity_rows = connection.execute(
            f"""SELECT q.id, COUNT(o.id) AS option_count,
                       COALESCE(SUM(o.is_correct), 0) AS correct_count,
                       MIN(q.time_limit) AS time_limit
                FROM questions q LEFT JOIN options o ON o.question_id = q.id
                WHERE q.id IN ({placeholders}) GROUP BY q.id""",
            tuple(question_ids),
        ).fetchall()
        if len(validity_rows) != len(question_ids):
            raise ValueError("Este quiz contém uma pergunta que não está mais disponível.")
        for row in validity_rows:
            try:
                row_time_limit = int(row["time_limit"])
            except (TypeError, ValueError, OverflowError):
                raise ValueError("Este quiz contém uma pergunta com tempo limite inválido.")
            if (
                int(row["option_count"]) != 4
                or int(row["correct_count"]) != 1
                or not (MIN_TIME_LIMIT <= row_time_limit <= MAX_TIME_LIMIT)
            ):
                raise ValueError("Este quiz contém uma pergunta com configuração inválida.")
        cursor = connection.execute(
            """INSERT INTO attempts(
                   quiz_id, player_name, total_questions, started_at,
                   question_started_at, resume_token_hash
               ) VALUES (?, ?, ?, ?, ?, ?)""",
            (valid_quiz_id, valid_player_name, len(question_ids), now, now, _hash_token(resume_token)),
        )
        return int(cursor.lastrowid), resume_token


def verify_resume_token(connection: sqlite3.Connection, attempt_id: int, resume_token: str) -> bool:
    try:
        valid_attempt_id = _strict_int(attempt_id, "O ID da partida", 1)
    except ValueError:
        return False
    if not isinstance(resume_token, str) or not (20 <= len(resume_token) <= 128):
        return False
    row = connection.execute(
        "SELECT resume_token_hash, finished_at FROM attempts WHERE id = ?",
        (valid_attempt_id,),
    ).fetchone()
    if row is None or not row["resume_token_hash"] or row["finished_at"] is not None:
        return False
    return hmac.compare_digest(str(row["resume_token_hash"]), _hash_token(resume_token))


def revoke_resume_token(connection: sqlite3.Connection, attempt_id: int) -> None:
    with write_transaction(connection):
        connection.execute("UPDATE attempts SET resume_token_hash = NULL WHERE id = ?", (attempt_id,))


def get_attempt_progress(
    connection: sqlite3.Connection, attempt_id: int, quiz_id: int
) -> tuple[list[int], set[int]]:
    rows = connection.execute(
        """SELECT qq.question_id, ans.question_id AS answered_question_id
           FROM quiz_questions qq
           LEFT JOIN answers ans
             ON ans.attempt_id = ? AND ans.question_id = qq.question_id
           WHERE qq.quiz_id = ?
           ORDER BY qq.position""",
        (attempt_id, quiz_id),
    ).fetchall()
    question_ids = [int(row["question_id"]) for row in rows]
    answered_ids = {int(row["answered_question_id"]) for row in rows if row["answered_question_id"] is not None}
    return question_ids, answered_ids


def submit_answer(
    connection: sqlite3.Connection,
    attempt_id: int,
    question_id: int,
    selected_option_id: int,
    now: float | None = None,
) -> dict[str, object]:
    valid_attempt_id = _strict_int(attempt_id, "O ID da partida", 1)
    valid_question_id = _strict_int(question_id, "O ID da pergunta", 1)
    valid_option_id = _strict_int(selected_option_id, "A alternativa selecionada", 1)
    try:
        current_time = time.time() if now is None else float(now)
    except (TypeError, ValueError, OverflowError):
        current_time = time.time()
    if not math.isfinite(current_time):
        current_time = time.time()

    with write_transaction(connection):
        attempt = connection.execute(
            "SELECT id, quiz_id, finished_at, question_started_at FROM attempts WHERE id = ?",
            (valid_attempt_id,),
        ).fetchone()
        if attempt is None or attempt["finished_at"] is not None:
            raise ValueError("Esta partida não está mais ativa.")
        question_ids, answered_ids = get_attempt_progress(connection, valid_attempt_id, int(attempt["quiz_id"]))
        next_question_id = next((qid for qid in question_ids if qid not in answered_ids), None)
        if next_question_id is None:
            raise ValueError("Todas as perguntas desta partida já foram respondidas.")
        if next_question_id != valid_question_id:
            raise ValueError("A pergunta exibida ficou desatualizada. Atualize a página.")
        if attempt["question_started_at"] is None:
            raise ValueError("O cronômetro desta pergunta ainda não foi iniciado. Avance para começar.")

        question = connection.execute(
            "SELECT id, time_limit FROM questions WHERE id = ?", (valid_question_id,)
        ).fetchone()
        if question is None:
            raise ValueError("Esta pergunta não está mais disponível.")
        selected = connection.execute(
            "SELECT id, is_correct FROM options WHERE id = ? AND question_id = ?",
            (valid_option_id, valid_question_id),
        ).fetchone()
        if selected is None:
            raise ValueError("A alternativa selecionada não pertence a esta pergunta.")
        correct_option = connection.execute(
            "SELECT option_text FROM options WHERE question_id = ? AND is_correct = 1 LIMIT 1",
            (valid_question_id,),
        ).fetchone()
        if correct_option is None:
            raise ValueError("A pergunta está sem uma alternativa correta válida.")

        try:
            safe_limit = max(1, int(question["time_limit"]))
        except (TypeError, ValueError, OverflowError):
            safe_limit = 1
        try:
            question_started_at = float(attempt["question_started_at"])
        except (TypeError, ValueError, OverflowError):
            raise ValueError("O cronômetro desta pergunta está inconsistente. Atualize a página.")
        if not math.isfinite(question_started_at):
            raise ValueError("O cronômetro desta pergunta está inconsistente. Atualize a página.")
        elapsed_seconds = max(0.0, current_time - question_started_at)
        elapsed_ms = max(0, int(elapsed_seconds * 1000))
        timed_out = elapsed_seconds > safe_limit
        raw_is_correct = bool(selected["is_correct"])
        scored_correct = raw_is_correct and not timed_out
        points = calculate_points(raw_is_correct, elapsed_seconds, safe_limit)
        connection.execute(
            """INSERT INTO answers(
                   attempt_id, question_id, selected_option_id, is_correct,
                   elapsed_ms, points_awarded, timed_out
               ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (valid_attempt_id, valid_question_id, valid_option_id,
             int(scored_correct), elapsed_ms, points, int(timed_out)),
        )
        connection.execute(
            "UPDATE attempts SET question_started_at = NULL WHERE id = ? AND finished_at IS NULL",
            (valid_attempt_id,),
        )

    return {
        "is_correct": scored_correct,
        "timed_out": timed_out,
        "points": points,
        "elapsed_ms": elapsed_ms,
        "correct_text": str(correct_option["option_text"]),
    }


def get_latest_feedback(connection: sqlite3.Connection, attempt_id: int) -> sqlite3.Row | None:
    return connection.execute(
        """SELECT ans.is_correct, ans.timed_out, ans.points_awarded,
                  ans.elapsed_ms, correct.option_text AS correct_text
           FROM answers ans
           JOIN options correct
             ON correct.question_id = ans.question_id AND correct.is_correct = 1
           WHERE ans.attempt_id = ?
           ORDER BY ans.id DESC
           LIMIT 1""",
        (attempt_id,),
    ).fetchone()


def begin_next_question(connection: sqlite3.Connection, attempt_id: int) -> None:
    valid_attempt_id = _strict_int(attempt_id, "O ID da partida", 1)
    with write_transaction(connection):
        attempt = connection.execute(
            "SELECT quiz_id, finished_at, question_started_at FROM attempts WHERE id = ?",
            (valid_attempt_id,),
        ).fetchone()
        if attempt is None or attempt["finished_at"] is not None:
            raise ValueError("Esta partida não está mais ativa.")
        if attempt["question_started_at"] is not None:
            return
        question_ids, answered_ids = get_attempt_progress(connection, valid_attempt_id, int(attempt["quiz_id"]))
        if not question_ids or len(answered_ids) >= len(question_ids):
            raise ValueError("Não há outra pergunta disponível nesta partida.")
        connection.execute(
            "UPDATE attempts SET question_started_at = ? WHERE id = ? AND finished_at IS NULL",
            (time.time(), valid_attempt_id),
        )


def finalize_attempt(connection: sqlite3.Connection, attempt_id: int) -> None:
    valid_attempt_id = _strict_int(attempt_id, "O ID da partida", 1)
    with write_transaction(connection):
        attempt = connection.execute(
            "SELECT started_at, total_questions, finished_at FROM attempts WHERE id = ?",
            (valid_attempt_id,),
        ).fetchone()
        if attempt is None:
            raise ValueError("Esta partida não existe mais.")
        if attempt["finished_at"] is not None:
            return
        row = connection.execute(
            """SELECT COALESCE(SUM(points_awarded), 0) AS score,
                      COALESCE(SUM(is_correct), 0) AS correct_count,
                      COALESCE(SUM(elapsed_ms), 0) AS total_response_ms,
                      COUNT(*) AS answered_count
               FROM answers WHERE attempt_id = ?""",
            (valid_attempt_id,),
        ).fetchone()
        if int(row["answered_count"]) != int(attempt["total_questions"]):
            raise ValueError("A partida ainda não possui todas as respostas.")
        connection.execute(
            """UPDATE attempts
               SET score = ?, correct_count = ?, finished_at = ?, elapsed_ms = ?,
                   question_started_at = NULL, resume_token_hash = NULL
               WHERE id = ? AND finished_at IS NULL""",
            (int(row["score"]), int(row["correct_count"]), time.time(),
             max(0, int(row["total_response_ms"])), valid_attempt_id),
        )



def format_timestamp(timestamp: float | None) -> str:
    if timestamp is None:
        return "—"
    try:
        return datetime.fromtimestamp(float(timestamp), tz=timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        return "—"


def format_duration(milliseconds: int | None) -> str:
    if milliseconds is None:
        return "—"
    total_seconds = max(0, int(milliseconds) // 1000)
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"


def render_header(kicker: str, title: str, subtitle: str) -> None:
    st.markdown(f'<div class="qa-kicker">{html.escape(str(kicker))}</div>', unsafe_allow_html=True)
    st.title(title)
    st.caption(subtitle)


def report_database_error(action: str, error: sqlite3.Error) -> None:
    logger.exception("Falha de banco durante: %s", action)
    if isinstance(error, sqlite3.OperationalError):
        st.error("O banco de dados está temporariamente ocupado ou indisponível. Tente novamente.")
    elif isinstance(error, sqlite3.IntegrityError):
        st.error("A operação não pôde ser concluída porque os dados entrariam em conflito com uma regra do sistema.")
    else:
        st.error("Não foi possível concluir a operação no banco de dados. Tente novamente.")


def require_admin() -> bool:
    if is_admin_session():
        return True
    st.error("Acesso restrito ao administrador. Faça login na página Administração.")
    return False


def page_home(connection: sqlite3.Connection) -> None:
    render_header("CENTRAL DE JOGO", "QuizArena", "Responda quizzes e suba no ranking.")
    quiz_count = connection.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0]
    question_count = connection.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    player_count = connection.execute(
        "SELECT COUNT(DISTINCT lower(player_name)) FROM attempts WHERE finished_at IS NOT NULL"
    ).fetchone()[0]
    play_count = connection.execute("SELECT COUNT(*) FROM attempts WHERE finished_at IS NOT NULL").fetchone()[0]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Quizzes", quiz_count)
    c2.metric("Perguntas", question_count)
    c3.metric("Jogadores", player_count)
    c4.metric("Partidas concluídas", play_count)

    st.write("")
    left, right = st.columns([1.3, 1])
    with left:
        st.subheader("Como funciona")
        st.markdown(
            """
            1. **O administrador monta o banco:** perguntas com quatro alternativas.
            2. **O administrador cria quizzes** com as perguntas cadastradas.
            3. **Jogue:** informe um apelido e responda antes do limite de tempo.
            4. **Suba no ranking:** respostas corretas rendem pontos extras conforme a rapidez.
            """
        )
    with right:
        st.subheader("Pontuação")
        st.markdown(
            f"- Resposta correta: **{BASE_POINTS:,} pontos base**\n"
            f"- Bônus de velocidade: **até {SPEED_BONUS:,} pontos**\n"
            "- Resposta errada ou fora do tempo: **0 pontos**"
        )
        st.info("O ranking é compartilhado entre as partidas concluídas neste banco local.")

    best = connection.execute(
        """SELECT a.player_name, a.score, q.title
           FROM attempts a JOIN quizzes q ON q.id = a.quiz_id
           WHERE a.finished_at IS NOT NULL
           ORDER BY a.score DESC, a.elapsed_ms ASC, a.finished_at ASC
           LIMIT 5"""
    ).fetchall()
    st.subheader("Melhores pontuações")
    if best:
        st.dataframe(
            [{"Jogador": safe_cell(r["player_name"]), "Pontuação": r["score"], "Quiz": safe_cell(r["title"])}
             for r in best],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("Ainda não há partidas concluídas. Seja o primeiro a jogar!")


def page_question_bank(connection: sqlite3.Connection) -> None:
    render_header("CONTEÚDO", "Banco de perguntas", "Cadastre questões reutilizáveis em quantos quizzes desejar.")
    if not require_admin():
        return
    with st.expander("＋ Cadastrar nova pergunta", expanded=not bool(get_questions(connection))):
        with st.form("create_question_form", clear_on_submit=True):
            prompt_input = st.text_area(
                "Enunciado", max_chars=MAX_QUESTION_LENGTH, height=100,
                placeholder="Ex.: Qual estrutura armazena os dados de forma permanente?",
            )
            st.markdown("**Alternativas**")
            col_a, col_b = st.columns(2)
            with col_a:
                option_a = st.text_input("Alternativa A", max_chars=MAX_OPTION_LENGTH)
                option_c = st.text_input("Alternativa C", max_chars=MAX_OPTION_LENGTH)
            with col_b:
                option_b = st.text_input("Alternativa B", max_chars=MAX_OPTION_LENGTH)
                option_d = st.text_input("Alternativa D", max_chars=MAX_OPTION_LENGTH)
            correct = st.selectbox(
                "Resposta correta", [1, 2, 3, 4],
                format_func=lambda x: f"Alternativa {'ABCD'[x - 1]}",
            )
            time_limit = st.number_input(
                "Tempo para responder (segundos)", min_value=MIN_TIME_LIMIT,
                max_value=MAX_TIME_LIMIT, value=20, step=5,
            )
            submitted = st.form_submit_button("Salvar pergunta", width="stretch")

        if submitted:
            try:
                create_question(
                    connection, prompt_input,
                    [option_a, option_b, option_c, option_d],
                    int(correct), int(time_limit),
                )
                st.success("Pergunta cadastrada!")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
            except sqlite3.Error as error:
                report_database_error("cadastro de pergunta", error)

    st.divider()
    st.subheader("Perguntas cadastradas")
    questions = get_questions(connection)
    if not questions:
        st.info("Seu banco ainda está vazio. Cadastre a primeira pergunta acima.")
        return

    st.dataframe(
        [
            {
                "ID": q["id"],
                "Enunciado": safe_cell(q["prompt"]),
                "Alternativas": q["option_count"],
                "Tempo": f"{q['time_limit']} s",
                "Usada em quizzes": q["quiz_usage"],
            }
            for q in questions
        ],
        width="stretch",
        hide_index=True,
    )

    deletable = [q for q in questions if q["quiz_usage"] == 0]
    if deletable:
        with st.expander("Excluir pergunta não utilizada"):
            deletable_lookup = {int(q["id"]): q for q in deletable}
            selected_id = st.selectbox(
                "Pergunta", list(deletable_lookup),
                format_func=lambda qid: (
                    f"#{qid} — {deletable_lookup[qid]['prompt'][:70]}"
                    if qid in deletable_lookup else "Pergunta indisponível"
                ),
                key="delete_question_select",
            )
            confirm = st.checkbox("Confirmo que desejo excluir esta pergunta e suas alternativas.")
            if st.button("Excluir pergunta", disabled=not confirm, key="delete_question_button"):
                try:
                    delete_question(connection, int(selected_id))
                    st.success("Pergunta excluída.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
                except sqlite3.Error as error:
                    report_database_error("exclusão de pergunta", error)
    else:
        st.caption("As perguntas existentes já estão vinculadas a quizzes e não podem ser excluídas.")


def page_quiz_builder(connection: sqlite3.Connection) -> None:
    render_header("MONTAGEM", "Montar quizzes", "Combine perguntas do banco para criar diferentes desafios.")
    if not require_admin():
        return
    questions = get_questions(connection)
    if not questions:
        st.warning("Cadastre pelo menos uma pergunta antes de montar um quiz.")
    else:
        question_lookup = {int(q["id"]): str(q["prompt"]) for q in questions}
        with st.form("create_quiz_form", clear_on_submit=True):
            title_input = st.text_input(
                "Nome do quiz", max_chars=MAX_QUIZ_TITLE_LENGTH, placeholder="Ex.: Fundamentos da computação"
            )
            description_input = st.text_area(
                "Descrição (opcional)", max_chars=MAX_DESCRIPTION_LENGTH,
                placeholder="Uma breve descrição do desafio.",
            )
            selected_ids = st.multiselect(
                "Selecione as perguntas e defina a ordem",
                options=list(question_lookup),
                format_func=lambda qid: (
                    f"#{qid} — {question_lookup[qid][:85]}" if qid in question_lookup else "Pergunta indisponível"
                ),
                max_selections=MAX_QUESTIONS_PER_QUIZ,
                help="A ordem selecionada será a ordem apresentada durante a partida.",
            )
            submitted = st.form_submit_button("Criar quiz", width="stretch")
        if submitted:
            try:
                create_quiz(connection, title_input, description_input, [int(x) for x in selected_ids])
                st.success("Quiz criado com sucesso!")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
            except sqlite3.Error as error:
                report_database_error("criação de quiz", error)

    st.divider()
    st.subheader("Seus quizzes")
    quizzes = get_quizzes(connection)
    if not quizzes:
        st.caption("Nenhum quiz criado até agora.")
        return
    st.dataframe(
        [
            {
                "ID": q["id"], "Quiz": safe_cell(q["title"]), "Perguntas": q["question_count"],
                "Partidas concluídas": q["plays"], "Criado em": format_timestamp(q["created_at"]),
            }
            for q in quizzes
        ],
        width="stretch",
        hide_index=True,
    )

    removable = [q for q in quizzes if q["attempt_count"] == 0]
    if removable:
        with st.expander("Excluir quiz sem partidas"):
            removable_lookup = {int(q["id"]): q for q in removable}
            remove_id = st.selectbox(
                "Quiz", list(removable_lookup),
                format_func=lambda qid: (
                    f"#{qid} — {removable_lookup[qid]['title']}" if qid in removable_lookup else "Quiz indisponível"
                ),
                key="delete_quiz_select",
            )
            confirm = st.checkbox("Confirmo a exclusão deste quiz.", key="delete_quiz_confirm")
            if st.button("Excluir quiz", disabled=not confirm, key="delete_quiz_button"):
                try:
                    delete_quiz(connection, int(remove_id))
                    st.success("Quiz excluído.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
                except sqlite3.Error as error:
                    report_database_error("exclusão de quiz", error)
    if len(removable) != len(quizzes):
        st.caption("Quizzes com partidas registradas não podem ser excluídos, para preservar o histórico e o ranking.")


def page_admin(connection: sqlite3.Connection) -> None:
    render_header("ACESSO RESTRITO", "Administração", "Somente o administrador cadastra e exclui conteúdo.")
    if is_admin_session():
        st.success("Sessão de administrador ativa. As páginas de gestão aparecem no menu lateral.")
        st.caption(f"A sessão expira após {ADMIN_SESSION_TTL_SECONDS // 60} minutos sem atividade.")
        if st.button("Sair da administração", width="stretch"):
            logout_admin()
            st.rerun()
        return

    if get_admin_password_hash() is None:
        st.warning(
            "A área administrativa está desativada porque nenhuma senha de administrador foi configurada. "
            "Assim, ninguém consegue alterar perguntas ou quizzes por engano ou por ataque."
        )
        st.markdown("**Como ativar:** gere o hash da senha no terminal:")
        st.code("python quiz_arena.py --gerar-hash", language="bash")
        st.markdown("Depois, crie o arquivo `.streamlit/secrets.toml` com o conteúdo:")
        st.code('admin_password_hash = "pbkdf2_sha256$..."', language="toml")
        return

    with st.form("admin_login_form", clear_on_submit=True):
        password = st.text_input("Senha do administrador", type="password", max_chars=MAX_PASSWORD_INPUT_LENGTH)
        submitted = st.form_submit_button("Entrar", width="stretch")
    if submitted:
        try:
            ok, message = attempt_admin_login(connection, password or "")
        except sqlite3.Error as error:
            report_database_error("login administrativo", error)
            return
        if ok:
            st.session_state["admin_last_seen"] = time.time()
            st.rerun()
        else:
            st.error(message)


def show_result(connection: sqlite3.Connection, attempt_id: int) -> None:
    result = connection.execute(
        """SELECT a.player_name, a.score, a.correct_count, a.total_questions, a.elapsed_ms, q.title
           FROM attempts a JOIN quizzes q ON q.id = a.quiz_id
           WHERE a.id = ? AND a.finished_at IS NOT NULL""",
        (attempt_id,),
    ).fetchone()
    if result is None:
        st.warning("O resultado não está disponível.")
        return
    st.success("Quiz concluído!")
    st.text(f"Mandou bem, {result['player_name']}!")
    c1, c2, c3 = st.columns(3)
    c1.metric("Pontuação", f"{result['score']:,} pts")
    c2.metric("Acertos", f"{result['correct_count']} / {result['total_questions']}")
    c3.metric("Tempo total", format_duration(result["elapsed_ms"]))
    st.text(f"Quiz: {result['title']}")


def _clear_active_game_state() -> None:
    for key in ("active_attempt_id", "active_attempt_token"):
        st.session_state.pop(key, None)
    for query_key in ("attempt", "resume"):
        try:
            st.query_params.pop(query_key, None)
        except (AttributeError, KeyError, TypeError):
            pass


def page_play(connection: sqlite3.Connection) -> None:
    render_header("PARTIDA", "Hora de jogar", "Escolha um quiz, use um apelido e tente responder rápido.")

    completed_id = st.session_state.get("last_result_attempt_id")
    if completed_id is not None:
        try:
            show_result(connection, _strict_int(completed_id, "O ID da partida", 1))
        except ValueError:
            st.warning("O resultado selecionado não está mais disponível.")
        if st.button("Jogar outro quiz", width="stretch"):
            st.session_state.pop("last_result_attempt_id", None)
            st.rerun()
        return

    active_id = st.session_state.get("active_attempt_id")
    if active_id is None:
        query_attempt = st.query_params.get("attempt")
        query_token = st.query_params.get("resume")
        if query_attempt is not None and query_token is not None:
            try:
                resumed_id = int(str(query_attempt)) if str(query_attempt).isdigit() else 0
            except (TypeError, ValueError, OverflowError):
                resumed_id = 0
            if resumed_id > 0 and verify_resume_token(connection, resumed_id, str(query_token)):
                st.session_state["active_attempt_id"] = resumed_id
                st.session_state["active_attempt_token"] = str(query_token)
                active_id = resumed_id
            else:
                _clear_active_game_state()
                st.warning("O link de retomada é inválido ou esta partida não está mais disponível.")

    if active_id is not None:
        try:
            render_active_game(connection, _strict_int(active_id, "O ID da partida", 1))
        except ValueError as error:
            _clear_active_game_state()
            st.warning(str(error))
        return

    quizzes = [q for q in get_quizzes(connection) if int(q["question_count"]) > 0]
    if not quizzes:
        st.info("Ainda não há quizzes prontos para jogar. Peça ao administrador para criar um.")
        return

    quiz_lookup = {int(q["id"]): q for q in quizzes}
    with st.form("start_game_form"):
        quiz_id = st.selectbox(
            "Escolha o quiz", list(quiz_lookup),
            format_func=lambda qid: (
                f"{quiz_lookup[qid]['title']} · {quiz_lookup[qid]['question_count']} pergunta(s)"
                if qid in quiz_lookup else "Quiz indisponível"
            ),
        )
        player_input = st.text_input("Nome ou apelido", max_chars=MAX_PLAYER_NAME_LENGTH, placeholder="Ex.: Player01")
        submitted = st.form_submit_button("Iniciar partida", width="stretch")
    if submitted:
        now = time.time()
        last_start = st.session_state.get("last_attempt_start")
        if isinstance(last_start, float) and 0 <= now - last_start < ATTEMPT_START_COOLDOWN_SECONDS:
            st.error("Aguarde alguns segundos antes de iniciar outra partida.")
            return
        try:
            attempt_id, resume_token = start_attempt(connection, int(quiz_id), player_input or "")
            st.session_state["last_attempt_start"] = now
            st.session_state["active_attempt_id"] = attempt_id
            st.session_state["active_attempt_token"] = resume_token
            st.query_params["attempt"] = str(attempt_id)
            st.query_params["resume"] = resume_token
            st.rerun()
        except ValueError as error:
            st.error(str(error))
        except sqlite3.Error as error:
            report_database_error("início de partida", error)


def render_active_game(connection: sqlite3.Connection, attempt_id: int) -> None:
    attempt = connection.execute(
        """SELECT a.id, a.quiz_id, a.player_name, a.total_questions, a.finished_at,
                  a.question_started_at, q.title
           FROM attempts a JOIN quizzes q ON q.id = a.quiz_id
           WHERE a.id = ?""",
        (attempt_id,),
    ).fetchone()
    if attempt is None:
        _clear_active_game_state()
        st.warning("Esta partida não está mais disponível. Ela pode ter expirado após 24 horas sem conclusão.")
        return
    if attempt["finished_at"] is not None:
        st.session_state["last_result_attempt_id"] = attempt_id
        _clear_active_game_state()
        show_result(connection, attempt_id)
        return

    question_ids, answered_ids = get_attempt_progress(connection, attempt_id, int(attempt["quiz_id"]))
    if not question_ids or len(question_ids) != int(attempt["total_questions"]):
        st.error("A estrutura deste quiz mudou ou está inconsistente. A partida não pode continuar.")
        return

    if len(answered_ids) == len(question_ids):
        try:
            finalize_attempt(connection, attempt_id)
            st.session_state["last_result_attempt_id"] = attempt_id
            _clear_active_game_state()
            st.rerun()
        except ValueError as error:
            st.error(str(error))
        except sqlite3.Error as error:
            report_database_error("finalização de partida", error)
        return

    next_index = next((i for i, qid in enumerate(question_ids) if qid not in answered_ids), len(question_ids))
    if not (0 <= next_index < len(question_ids)):
        st.error("O progresso desta partida está inconsistente.")
        return

    st.subheader("Partida em andamento")
    st.text(f"Quiz: {attempt['title']} · Jogador: {attempt['player_name']}")
    st.progress(len(answered_ids) / len(question_ids), text=f"Pergunta {next_index + 1} de {len(question_ids)}")

    if attempt["question_started_at"] is None:
        feedback = get_latest_feedback(connection, attempt_id)
        if feedback is None:
            with write_transaction(connection):
                connection.execute(
                    "UPDATE attempts SET question_started_at = ? WHERE id = ? AND question_started_at IS NULL",
                    (time.time(), attempt_id),
                )
            st.rerun()
            return
        if feedback["timed_out"]:
            st.warning("Tempo esgotado! Esta resposta não pontuou.")
        elif feedback["is_correct"]:
            st.success(f"Resposta correta! Você ganhou {int(feedback['points_awarded']):,} pontos.")
        else:
            st.error("Não foi dessa vez. Confira a resposta correta abaixo.")
        st.text(f"Resposta correta: {feedback['correct_text']}")
        st.caption(
            f"Tempo de resposta: {int(feedback['elapsed_ms']) / 1000:.2f} s · "
            f"Pontos: {int(feedback['points_awarded']):,}"
        )
        if st.button("Próxima pergunta", width="stretch"):
            try:
                begin_next_question(connection, attempt_id)
                st.rerun()
            except ValueError as error:
                st.error(str(error))
            except sqlite3.Error as error:
                report_database_error("avanço de pergunta", error)
        return

    current_question_id = question_ids[next_index]
    question = get_question(connection, current_question_id)
    if question is None:
        st.error("Uma pergunta deste quiz não está mais disponível.")
        return
    if not question_is_well_formed(connection, current_question_id):
        st.error("Esta pergunta possui uma configuração inválida e não pode ser respondida.")
        return
    options = get_public_options(connection, current_question_id)

    st.subheader("Pergunta")
    st.text(str(question["prompt"]))
    st.caption(
        f"Tempo limite: {int(question['time_limit'])} segundos · "
        f"Resposta correta vale até {BASE_POINTS + SPEED_BONUS:,} pontos"
    )
    option_lookup = {int(option["id"]): str(option["option_text"]) for option in options}
    with st.form(f"answer_form_{attempt_id}_{current_question_id}"):
        selected_id = st.radio(
            "Selecione uma alternativa",
            options=list(option_lookup),
            format_func=lambda option_id: (
                escape_markdown(option_lookup[option_id]) if option_id in option_lookup else "Alternativa indisponível"
            ),
            index=None,
        )
        submitted = st.form_submit_button("Confirmar resposta", width="stretch")

    if submitted:
        if selected_id is None:
            st.error("Selecione uma alternativa antes de confirmar.")
            return
        try:
            submit_answer(connection, attempt_id, current_question_id, int(selected_id))
            st.rerun()
        except ValueError as error:
            st.error(str(error))
        except sqlite3.Error as error:
            report_database_error("registro de resposta", error)


def page_leaderboard(connection: sqlite3.Connection) -> None:
    render_header("COMPETIÇÃO", "Ranking", "Veja quem fez mais pontos em cada quiz.")
    quizzes = get_quizzes(connection)
    if not quizzes:
        st.info("Ainda não há quizzes. Conclua uma partida para inaugurar o ranking.")
        return
    quiz_lookup = {int(q["id"]): q for q in quizzes}
    quiz_id = st.selectbox(
        "Ranking do quiz", list(quiz_lookup),
        format_func=lambda qid: str(quiz_lookup[qid]["title"]) if qid in quiz_lookup else "Quiz indisponível",
    )
    rows = connection.execute(
        """SELECT player_name, score, correct_count, total_questions, elapsed_ms, finished_at
           FROM attempts
           WHERE quiz_id = ? AND finished_at IS NOT NULL
           ORDER BY score DESC, elapsed_ms ASC, finished_at ASC, id ASC
           LIMIT 100""",
        (int(quiz_id),),
    ).fetchall()
    if not rows:
        st.info("Este quiz ainda não possui partidas concluídas.")
        return
    ranking = [
        {
            "Posição": position,
            "Jogador": safe_cell(row["player_name"]),
            "Pontos": row["score"],
            "Acertos": f"{row['correct_count']}/{row['total_questions']}",
            "Tempo": format_duration(row["elapsed_ms"]),
            "Concluído em": format_timestamp(row["finished_at"]),
        }
        for position, row in enumerate(rows, start=1)
    ]
    st.dataframe(ranking, width="stretch", hide_index=True)
    st.caption(
        "Desempate: maior pontuação, menor tempo total e, por fim, partida concluída primeiro. "
        "São exibidas até 100 partidas. Apelidos não são verificados."
    )


def main() -> None:
    st.set_page_config(page_title="QuizArena", page_icon="🎯", layout="wide", initial_sidebar_state="expanded")
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    with db_connection() as connection:
        ensure_database_ready(connection)
        admin = is_admin_session()
        page_options = list(PUBLIC_PAGES) + (list(ADMIN_PAGES) if admin else []) + [PAGE_ADMIN]

        if "nav_page" not in st.session_state:
            has_resume_link = bool(st.query_params.get("attempt") and st.query_params.get("resume"))
            st.session_state["nav_page"] = PAGE_PLAY if has_resume_link else PAGE_HOME
        if st.session_state["nav_page"] not in page_options:
            st.session_state["nav_page"] = PAGE_HOME

        with st.sidebar:
            st.markdown('<div class="qa-logo">QUIZ<span>ARENA</span></div>', unsafe_allow_html=True)
            st.caption("PLAY · THINK · CLIMB")
            page = st.radio("Navegação", page_options, key="nav_page", label_visibility="collapsed")
            st.divider()
            st.caption("🔓 Administrador conectado" if admin else "Modo jogador")
            st.caption("Versão local · Python + SQLite")

        if page == PAGE_HOME:
            page_home(connection)
        elif page == PAGE_PLAY:
            page_play(connection)
        elif page == PAGE_RANKING:
            page_leaderboard(connection)
        elif page == PAGE_QUESTIONS:
            page_question_bank(connection)
        elif page == PAGE_BUILDER:
            page_quiz_builder(connection)
        elif page == PAGE_ADMIN:
            page_admin(connection)


def _cli_generate_hash() -> None:
    import getpass

    password = getpass.getpass("Nova senha de administrador: ")
    confirmation = getpass.getpass("Repita a senha: ")
    if password != confirmation:
        print("As senhas não conferem.")
        sys.exit(1)
    if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
        print(f"Use pelo menos {MIN_ADMIN_PASSWORD_LENGTH} caracteres.")
        sys.exit(1)
    if len(password) > MAX_PASSWORD_INPUT_LENGTH:
        print(f"Use no máximo {MAX_PASSWORD_INPUT_LENGTH} caracteres.")
        sys.exit(1)
    print("\nCopie a linha abaixo para .streamlit/secrets.toml:\n")
    print(f'admin_password_hash = "{hash_password(password)}"')


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--gerar-hash":
        _cli_generate_hash()
    else:
        try:
            main()
        except sqlite3.Error:
            logger.exception("Falha não tratada ao acessar o banco de dados.")
            st.error("Ocorreu um problema ao acessar o banco de dados local. Tente novamente.")
        except Exception:
            logger.exception("Erro inesperado na aplicação.")
            st.error("Ocorreu um erro inesperado. Tente novamente.")
