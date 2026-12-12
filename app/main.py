import os
from pathlib import Path
import psycopg2
import polars as pl
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
# database_url contains host, database, user, and password
DATABASE_URL = os.getenv("DATABASE_URL")

app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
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
    ORDER BY id
    """

    df = pl.read_database_uri(query=query, uri=DATABASE_URL)
    
    # Convert to a list of dicts for easy Jinja2 rendering
    rows = df.to_dicts()
    columns = df.columns

    query2 = """
    SELECT url FROM links
    ORDER BY id
    """

    df2 = pl.read_database_uri(query=query2, uri=DATABASE_URL)
    
    # Convert to a list of dicts for easy Jinja2 rendering
    rows2 = df2.to_dicts()
    columns2 = df2.columns

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"rows": rows, "columns": columns, "rows2": rows2, "columns2": columns2}
    )

@app.post("/add-todo")
def add_todo(time: str = Form(...), task: str = Form(...)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(
        host="db",
        database=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD")
    ) as conn:
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "INSERT INTO todo (time, task) VALUES (%s, %s);",
                (time, task)
            )
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"rows": rows, "columns": columns}
    )

@app.post("/add-todo")
def add_todo(time: str = Form(...), task: str = Form(...)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(
        host="db",
        database=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD")
    ) as conn:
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
def mark_completed(todo_id: int):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(
        host="db",
        database=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD")
    ) as conn:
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
def delete_todo(todo_id: int):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(
        host="db",
        database=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD")
    ) as conn:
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
def add_link(url: str = Form(...)):
    # Cannot just use database_url because pw contains %, so need 4 params for psycopg2.connect
    with psycopg2.connect(
        host="db",
        database=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD")
    ) as conn:
        with conn.cursor() as cur:
            # Use parameterized queries to prevent SQL injection:
            # %s placeholders for values of tuple (time, task)
            cur.execute(
                "INSERT INTO links (url) VALUES (%s);",
                (url,)
            )
    # The 'with' blocks automatically commit the transaction and close the cursor/connection
    return RedirectResponse(url="/", status_code=303)