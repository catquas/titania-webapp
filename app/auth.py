from datetime import datetime, timedelta, timezone
import hashlib
import os
import secrets
from fastapi import Depends, HTTPException, Request, Response
from passlib.context import CryptContext
import psycopg2

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ONE_YEAR_SECONDS = 60 * 60 * 24 * 365


def get_db():
  conn = psycopg2.connect(os.environ["DATABASE_URL"])
  try:
    yield conn
  finally:
    conn.close()


def hash_password(password: str) -> str:
  return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
  return pwd_context.verify(plain_password, hashed_password)


def hash_token(raw_token: str) -> str:
  return hashlib.sha256(raw_token.encode()).hexdigest()


def _get_user_by_token(conn, raw_token: str):
  token_hash = hash_token(raw_token)
  with conn.cursor() as cur:
    cur.execute(
        """
            SELECT u.id, u.username
            FROM sessions s
            JOIN users u ON s.user_id = u.id
            WHERE s.token_hash = %s AND s.expires_at > NOW()
            """,
        (token_hash,),
    )
    user = cur.fetchone()

  if not user:
    return None

  return {"id": user[0], "username": user[1]}


def get_optional_current_user(request: Request, conn=Depends(get_db)):
  raw_token = request.cookies.get("session_token")
  if not raw_token:
    return None

  return _get_user_by_token(conn, raw_token)


def create_session(conn, user_id: int, response: Response):
  raw_token = secrets.token_urlsafe(32)
  token_hash = hash_token(raw_token)
  expires_at = datetime.now(timezone.utc) + timedelta(seconds=ONE_YEAR_SECONDS)

  with conn.cursor() as cur:
    cur.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s,"
        " %s)",
        (token_hash, user_id, expires_at),
    )
  conn.commit()

  response.set_cookie(
      key="session_token",
      value=raw_token,
      max_age=ONE_YEAR_SECONDS,
      httponly=True,  # Prevents JavaScript access (XSS protection)
      secure=True,  # Requires HTTPS (set False only for local HTTP testing)
      samesite="lax",  # Protects against CSRF while allowing normal navigation
  )


def get_current_user(request: Request, conn=Depends(get_db)):
  raw_token = request.cookies.get("session_token")
  if not raw_token:
    raise HTTPException(status_code=401, detail="Not authenticated")

  user = _get_user_by_token(conn, raw_token)
  if not user:
    raise HTTPException(status_code=401, detail="Session expired or revoked")

  return user
