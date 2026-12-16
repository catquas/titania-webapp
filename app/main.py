import os
from pathlib import Path
import psycopg2
import polars as pl
from .auth import create_session, get_current_user, get_db, get_optional_current_user, hash_password, hash_token, verify_password
from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
# database_url contains host, database, user, and password
DATABASE_URL = os.getenv("DATABASE_URL")
ALLOW_SIGNUPS = os.getenv("ALLOW_SIGNUPS", "false").lower() == "true"

app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
    
@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
  return templates.TemplateResponse(request=request, name="login.html")

@app.post("/login")
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    conn=Depends(get_db),
):
  with conn.cursor() as cur:
    cur.execute(
        "SELECT id, password_hash FROM users WHERE username = %s", (username,)
    )
    row = cur.fetchone()

  if not row or not verify_password(password, row[1]):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": "Invalid username or password"},
        status_code=401,
    )

  redirect = RedirectResponse(url="/", status_code=303)
  create_session(conn, row[0], redirect)
  return redirect


@app.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    if not ALLOW_SIGNUPS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="New signups are currently disabled."
        )
    return templates.TemplateResponse(request=request, name="signup.html")


@app.post("/signup")
def signup(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    conn=Depends(get_db),
):
    if not ALLOW_SIGNUPS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, 
            detail="New signups are currently disabled."
        )
    pw_hash = hash_password(password)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s)"
                " RETURNING id",
                (username, pw_hash),
            )
            user_id = cur.fetchone()[0]
        conn.commit()
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return templates.TemplateResponse(
            request=request,
            name="signup.html",
            context={"error": "Username already exists"},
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
      cur.execute(
          "DELETE FROM sessions WHERE token_hash = %s", (hash_token(raw_token),)
      )
    conn.commit()

  redirect = RedirectResponse(url="/login", status_code=303)
  redirect.delete_cookie("session_token")
  return redirect


# Example protected route
# @app.get("/dashboard")
# def dashboard(user: dict = Depends(get_current_user)):
#   return {"message": f"Welcome back, {user['username']}"}

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, user: dict | None = Depends(get_optional_current_user)):
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    # Query PostgreSQL directly into a Polars DataFrame
    # query = "SELECT id, time, task, completed FROM todo;"

    query = """
    SELECT 
        id,
        task, 
        time AS due,
        completed, 
        TO_CHAR(added AT TIME ZONE 'America/New_York', 'YYYY-MM-DD HH12:MI AM') AS added
    FROM todo
    ORDER BY completed, id
    """

    df = pl.read_database_uri(query=query, uri=DATABASE_URL)
    
    # Convert to a list of dicts for easy Jinja2 rendering
    rows = df.to_dicts()
    columns = df.columns

    query2 = """
    SELECT id, url FROM links
    ORDER BY id
    """

    df2 = pl.read_database_uri(query=query2, uri=DATABASE_URL)
    
    # Convert to a list of dicts for easy Jinja2 rendering
    rows2 = df2.to_dicts()
    columns2 = df2.columns

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"rows": rows, "columns": columns, "rows2": rows2, "columns2": columns2, "user": user}
    )

@app.post("/add-todo")
def add_todo(time: str = Form(...), task: str = Form(...), user: dict = Depends(get_current_user)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "INSERT INTO todo (time, task) VALUES (%s, %s);",
                (time, task)
            )
    # The 'with' blocks automatically commit the transaction and close the cursor/connection
    return RedirectResponse(url="/", status_code=303)

@app.post("/complete-todo/{todo_id}")
def mark_completed(todo_id: int, user: dict = Depends(get_current_user)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "UPDATE todo SET completed = TRUE WHERE id = %s;",
                (todo_id,)
            )
    # The 'with' blocks automatically commit the transaction and close the cursor/connection
    return RedirectResponse(url="/", status_code=303)

@app.post("/delete-todo/{todo_id}")
def delete_todo(todo_id: int, user: dict = Depends(get_current_user)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(DATABASE_URL) as conn:        
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "DELETE FROM todo WHERE id = %s;",
                (todo_id,)
            )
    # The 'with' blocks automatically commit the transaction and close the cursor/connection
    return RedirectResponse(url="/", status_code=303)

@app.post("/add-link")
def add_link(url: str = Form(...), user: dict = Depends(get_current_user)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "INSERT INTO links (url) VALUES (%s);",
                (url,)
            )
    # The 'with' blocks automatically commit the transaction and close the cursor/connection
    return RedirectResponse(url="/", status_code=303)

@app.post("/delete-link/{link_id}")
def delete_link(link_id: int, user: dict = Depends(get_current_user)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(DATABASE_URL) as conn:        
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "DELETE FROM links WHERE id = %s;",
                (link_id,)
            )
    # The 'with' blocks automatically commit the transaction and close the cursor/connection
    return RedirectResponse(url="/", status_code=303)