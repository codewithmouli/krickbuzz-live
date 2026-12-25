import asyncio, hashlib, hmac, json, os, re, secrets, time
import asyncpg, httpx, jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer

load_dotenv()
JWT_SECRET = os.environ["JWT_SECRET"]
pool: asyncpg.Pool = None

SCHEMA = """
create table if not exists users(id serial primary key, email text unique not null,
  password text not null, name text not null, role text not null default 'fan');
create table if not exists matches(id text primary key, title text not null);
create table if not exists balls(match_id text references matches, seq int, data jsonb not null,
  primary key(match_id, seq));
create table if not exists predictions(match_id text, cycle int, innings int, over int,
  user_id int references users, bucket text not null, points int,
  primary key(match_id, cycle, innings, over, user_id));
create table if not exists chat(id serial primary key, match_id text, user_id int references users,
  text text not null, created_at timestamptz default now());
insert into matches values('demo','Mumbai Strikers vs Hyderabad Chargers') on conflict do nothing;
"""

async def init_db():
    global pool
    dsn = re.sub(r"[?&]channel_binding=\w+", "", os.environ["DATABASE_URL"])
    pool = await asyncpg.create_pool(dsn, statement_cache_size=0)
    await pool.execute(SCHEMA)
    email, pw = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
    if email and pw:
        await pool.execute("insert into users(email,password,name,role) values($1,$2,'Admin','admin') "
                           "on conflict do nothing", email.lower(), hash_pw(pw))

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(pw.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()
    return f"{salt}${key}"

def check_pw(pw, stored):
    return hmac.compare_digest(hash_pw(pw, stored.split("$")[0]), stored)

def session(u):
    token = jwt.encode({"sub": str(u["id"]), "exp": int(time.time()) + 86400}, JWT_SECRET, "HS256")
    return {"token": token, "user": {k: u[k] for k in ("id", "email", "name", "role")}}

async def current_user(cred=Depends(HTTPBearer(auto_error=False))):
    try:
        uid = int(jwt.decode(cred.credentials, JWT_SECRET, ["HS256"])["sub"])
    except Exception:
        raise HTTPException(401, "Invalid or missing token")
    user = await pool.fetchrow("select * from users where id=$1", uid)
    if not user:
        raise HTTPException(401, "Unknown user")
    return user

async def admin_user(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admin only")
    return user

async def llm(system, text, max_tokens=80):
    """Returns None on any failure so callers can fall back."""
    try:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.post(os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
                json={"model": os.environ["LLM_MODEL"], "max_tokens": max(max_tokens, 600), "temperature": 0.3,
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": text}]})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return None
