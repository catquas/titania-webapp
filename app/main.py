import os
from pathlib import Path
import polars as pl
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL")

app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    # Query PostgreSQL directly into a Polars DataFrame
    query = "SELECT id, name, value FROM items;"
    df = pl.read_database_uri(query=query, uri=DATABASE_URL)
    
    # Convert to a list of dicts for easy Jinja2 rendering
    rows = df.to_dicts()
    columns = df.columns

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"rows": rows, "columns": columns}
    )
