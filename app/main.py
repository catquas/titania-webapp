import os
import threading
import time
import uuid
from contextlib import asynccontextmanager, closing
from pathlib import Path

import polars as pl
import psycopg2
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .auth import (
    create_session,
    get_current_user,
    get_db,
    get_optional_current_user,
    hash_password,
    hash_token,
    verify_password,
)
from .link_titles import fetch_title, normalize_url
from .todo_emoji import todo_emoji

BASE_DIR = Path(__file__).resolve().parent
# database_url contains host, database, user, and password
DATABASE_URL = os.getenv("DATABASE_URL")
ALLOW_SIGNUPS = os.getenv("ALLOW_SIGNUPS", "false").lower() == "true"

# Uploaded files live outside /code so uvicorn --reload never sees them
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))
MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB
CHUNK_SIZE = 1024 * 1024

# Only these types are ever shown in the browser. Everything else (including
# .html, .htm, .js, .svg) is served as a download with a generic content type,
# so it can't run when opened from the site.
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
}
PDF_TYPES = {".pdf": "application/pdf"}
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".tsv", ".log", ".json", ".yaml", ".yml", ".ini",
    ".cfg", ".conf", ".toml", ".py", ".ahk", ".sql", ".sh", ".bat", ".ps1",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS todo (
    id SERIAL PRIMARY KEY,
    time TEXT,
    task TEXT NOT NULL,
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    added TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS links (
    id SERIAL PRIMARY KEY,
    url TEXT NOT NULL
);
-- NULL = title not fetched yet, '' = page had no title / couldn't be reached
ALTER TABLE links ADD COLUMN IF NOT EXISTS title TEXT;
CREATE TABLE IF NOT EXISTS notes (
    id SERIAL PRIMARY KEY,
    content TEXT NOT NULL,
    added TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS files (
    id SERIAL PRIMARY KEY,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL UNIQUE,
    size BIGINT NOT NULL,
    uploaded TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def get_conn():
    return psycopg2.connect(DATABASE_URL)


def execute(sql: str, params: tuple = (), fetchone: bool = False):
    """Run a write query with parameterized values (%s placeholders) and commit."""
    with closing(get_conn()) as conn:
        with conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone() if fetchone else None


def query(sql: str) -> list[dict]:
    """Query PostgreSQL directly into a Polars DataFrame, returned as a list of dicts."""
    return pl.read_database_uri(query=sql, uri=DATABASE_URL).to_dicts()


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    # The db container may still be starting, so retry for a bit
    for attempt in range(15):
        try:
            execute(SCHEMA)
            break
        except psycopg2.OperationalError:
            if attempt == 14:
                raise
            time.sleep(2)
    # Fill in titles for links saved before titles existed, without delaying startup
    threading.Thread(target=backfill_link_titles, daemon=True).start()
    yield


def backfill_link_titles():
    with closing(get_conn()) as conn:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT id, url FROM links WHERE title IS NULL;")
            rows = cur.fetchall()
    for link_id, url in rows:
        execute(
            "UPDATE links SET title = %s WHERE id = %s;",
            (fetch_title(normalize_url(url)) or "", link_id),
        )


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
STATIC_DIR = BASE_DIR / "static"


def static_version(path: str) -> str:
    """A version tag that changes whenever the file changes (its modification time).

    Templates add it to CSS/JS links as ?v=..., so after an update browsers and
    CDNs fetch the new file instead of reusing a cached old copy.
    """
    try:
        return str(int((STATIC_DIR / path).stat().st_mtime))
    except OSError:
        return "0"


templates.env.globals["static_version"] = static_version


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        if "v" in request.query_params:
            # Versioned URL: its contents never change, so it can be cached for good
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
    else:
        # Pages and files are per user: never store them in a shared cache (CDN/proxy)
        response.headers.setdefault("Cache-Control", "private, no-store")
    return response


def human_size(num) -> str:
    num = float(num or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024


def file_kind(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext in IMAGE_TYPES:
        return "image"
    if ext in PDF_TYPES:
        return "pdf"
    if ext in TEXT_EXTENSIONS:
        return "text"
    return "download"


templates.env.filters["human_size"] = human_size
templates.env.filters["file_kind"] = file_kind
templates.env.filters["normalize_url"] = normalize_url
templates.env.filters["todo_emoji"] = todo_emoji

MESSAGES = {
    "too_large": "Upload is too large. The maximum is 100 MB.",
    "no_file": "Choose a file to upload first.",
}

TS = "TO_CHAR({col} AT TIME ZONE 'America/New_York', 'YYYY-MM-DD HH12:MI AM')"


# ---------- Auth ----------

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="login.html", context={"allow_signups": ALLOW_SIGNUPS}
    )


@app.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    conn=Depends(get_db),
):
    with conn.cursor() as cur:
        cur.execute("SELECT id, password_hash FROM users WHERE username = %s", (username,))
        row = cur.fetchone()

    if not row or not verify_password(password, row[1]):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": "Invalid username or password",
                "allow_signups": ALLOW_SIGNUPS,
                "username": username,
            },
            status_code=401,
        )

    redirect = RedirectResponse(url="/", status_code=303)
    create_session(conn, row[0], redirect)
    return redirect


def require_signups():
    if not ALLOW_SIGNUPS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="New signups are currently disabled.",
        )


@app.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    require_signups()
    return templates.TemplateResponse(request=request, name="signup.html")


@app.post("/signup")
def signup(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    conn=Depends(get_db),
):
    require_signups()
    pw_hash = hash_password(password)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id",
                (username, pw_hash),
            )
            user_id = cur.fetchone()[0]
        conn.commit()
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return templates.TemplateResponse(
            request=request,
            name="signup.html",
            context={"error": "Username already exists", "username": username},
            status_code=400,
        )

    redirect = RedirectResponse(url="/", status_code=303)
    create_session(conn, user_id, redirect)
    return redirect


@app.post("/logout")
def logout(request: Request, conn=Depends(get_db)):
    raw_token = request.cookies.get("session_token")
    if raw_token:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE token_hash = %s", (hash_token(raw_token),))
        conn.commit()

    redirect = RedirectResponse(url="/login", status_code=303)
    redirect.delete_cookie("session_token")
    return redirect


# ---------- Home ----------

@app.get("/", response_class=HTMLResponse)
async def home(
    request: Request,
    msg: str | None = None,
    user: dict | None = Depends(get_optional_current_user),
):
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    todos = query(f"""
        SELECT id, task, time AS due, completed, {TS.format(col='added')} AS added
        FROM todo
        ORDER BY id
    """)
    links = query("SELECT id, url, title FROM links ORDER BY id")
    notes = query(f"""
        SELECT id, content, {TS.format(col='added')} AS added
        FROM notes
        ORDER BY id DESC
    """)
    files = query(f"""
        SELECT id, original_name, size, {TS.format(col='uploaded')} AS uploaded
        FROM files
        ORDER BY id DESC
    """)

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "open_todos": [t for t in todos if not t["completed"]],
            "done_todos": [t for t in todos if t["completed"]],
            "links": links,
            "notes": notes,
            "files": files,
            "message": MESSAGES.get(msg or ""),
            "max_upload_bytes": MAX_UPLOAD_BYTES,
            "user": user,
        },
    )


def back(section: str, msg: str | None = None) -> RedirectResponse:
    url = "/" + (f"?msg={msg}" if msg else "") + f"#{section}"
    return RedirectResponse(url=url, status_code=303)


# ---------- Todos ----------

@app.post("/add-todo")
def add_todo(task: str = Form(...), time: str = Form(""), user: dict = Depends(get_current_user)):
    execute("INSERT INTO todo (time, task) VALUES (%s, %s);", (time.strip(), task.strip()))
    return back("todos")


@app.post("/complete-todo/{todo_id}")
def mark_completed(todo_id: int, user: dict = Depends(get_current_user)):
    execute("UPDATE todo SET completed = TRUE WHERE id = %s;", (todo_id,))
    return back("todos")


@app.post("/uncomplete-todo/{todo_id}")
def mark_uncompleted(todo_id: int, user: dict = Depends(get_current_user)):
    execute("UPDATE todo SET completed = FALSE WHERE id = %s;", (todo_id,))
    return back("todos")


@app.post("/delete-todo/{todo_id}")
def delete_todo(todo_id: int, user: dict = Depends(get_current_user)):
    execute("DELETE FROM todo WHERE id = %s;", (todo_id,))
    return back("todos")


# ---------- Notes ----------

@app.post("/add-note")
def add_note(content: str = Form(...), user: dict = Depends(get_current_user)):
    content = content.strip()
    if content:
        execute("INSERT INTO notes (content) VALUES (%s);", (content,))
    return back("notes")


@app.post("/delete-note/{note_id}")
def delete_note(note_id: int, user: dict = Depends(get_current_user)):
    execute("DELETE FROM notes WHERE id = %s;", (note_id,))
    return back("notes")


# ---------- Links ----------

@app.post("/add-link")
def add_link(url: str = Form(...), user: dict = Depends(get_current_user)):
    url = normalize_url(url)
    title = fetch_title(url) or ""
    execute("INSERT INTO links (url, title) VALUES (%s, %s);", (url, title))
    return back("links")


@app.post("/delete-link/{link_id}")
def delete_link(link_id: int, user: dict = Depends(get_current_user)):
    execute("DELETE FROM links WHERE id = %s;", (link_id,))
    return back("links")


# ---------- Files ----------

@app.post("/upload")
async def upload_files(request: Request, files: list[UploadFile] = File(...), user: dict = Depends(get_current_user)):
    # Reject obviously oversized requests early (allow a little multipart overhead)
    length = request.headers.get("content-length")
    if length and int(length) > MAX_UPLOAD_BYTES + 1024 * 1024:
        return back("files", "too_large")

    files = [f for f in files if f.filename]
    if not files:
        return back("files", "no_file")

    saved: list[tuple[str, str, int]] = []
    total = 0
    try:
        for upload in files:
            stored_name = uuid.uuid4().hex
            dest = UPLOAD_DIR / stored_name
            size = 0
            saved.append((Path(upload.filename).name, stored_name, 0))
            with dest.open("wb") as out:
                while chunk := await upload.read(CHUNK_SIZE):
                    size += len(chunk)
                    total += len(chunk)
                    if total > MAX_UPLOAD_BYTES:
                        raise ValueError("too_large")
                    out.write(chunk)
            saved[-1] = (saved[-1][0], stored_name, size)
    except ValueError:
        for _, stored_name, _ in saved:
            (UPLOAD_DIR / stored_name).unlink(missing_ok=True)
        return back("files", "too_large")

    for original_name, stored_name, size in saved:
        execute(
            "INSERT INTO files (original_name, stored_name, size) VALUES (%s, %s, %s);",
            (original_name, stored_name, size),
        )
    return back("files")


def get_file(file_id: int) -> tuple[str, Path]:
    row = execute(
        "SELECT original_name, stored_name FROM files WHERE id = %s;", (file_id,), fetchone=True
    )
    if not row:
        raise HTTPException(status_code=404, detail="File not found")
    path = UPLOAD_DIR / row[1]
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File missing from disk")
    return row[0], path


@app.get("/files/{file_id}/view")
def view_file(file_id: int, user: dict = Depends(get_current_user)):
    name, path = get_file(file_id)
    kind = file_kind(name)
    if kind == "download":
        # Never render other types (HTML, JS, SVG, ...) in the browser
        return download_file(file_id, user)

    ext = Path(name).suffix.lower()
    headers = {"X-Content-Type-Options": "nosniff"}
    if kind == "image":
        media_type = IMAGE_TYPES[ext]
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
    elif kind == "pdf":
        media_type = PDF_TYPES[ext]
    else:
        # Plain text so nothing in the file is ever interpreted as HTML
        media_type = "text/plain; charset=utf-8"
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'"

    return FileResponse(
        path, media_type=media_type, filename=name,
        content_disposition_type="inline", headers=headers,
    )


@app.get("/files/{file_id}/download")
def download_file(file_id: int, user: dict = Depends(get_current_user)):
    name, path = get_file(file_id)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=name,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@app.post("/delete-file/{file_id}")
def delete_file(file_id: int, user: dict = Depends(get_current_user)):
    row = execute(
        "DELETE FROM files WHERE id = %s RETURNING stored_name;", (file_id,), fetchone=True
    )
    if row:
        (UPLOAD_DIR / row[0]).unlink(missing_ok=True)
    return back("files")
