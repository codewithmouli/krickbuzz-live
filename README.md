# Krikbuzz Live

A real-time cricket match centre with a live scoreboard, ball-by-ball feed, predictions, fan chat and "Ask the match".

Stack: React (Vite), Python (FastAPI), Postgres (Neon), Gemini through its OpenAI-compatible API.

**Live link:** _to be added after deployment_

## Setup

Needs Python 3.10+, Node.js 20+, a Neon database and an LLM API key.

### Backend

    cd backend
    python -m venv .venv
    .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt
    copy .env.example .env          # macOS/Linux: cp
    uvicorn app.main:app --port 8000

Run one worker only. The simulator, WebSocket rooms and rate limiter live in memory.

### Frontend

    cd frontend
    npm install
    copy .env.example .env          # macOS/Linux: cp
    npm run dev

Open http://localhost:5173.

## Environment variables

Templates are in `backend/.env.example` and `frontend/.env.example`. Never commit `.env`.

| Variable                                         | Purpose                              |
| ------------------------------------------------ | ------------------------------------ |
| `DATABASE_URL`                                 | Neon connection string               |
| `JWT_SECRET`                                   | Random string, 32+ characters        |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD`              | Admin account created at startup     |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | Model access                         |
| `FRONTEND_ORIGIN`                              | Allowed browser origin               |
| `BALL_INTERVAL`                                | Seconds between balls (default 2.5)  |
| `VITE_API_URL`                                 | Backend address used by the frontend |

## Test logins

Use throwaway passwords created only for evaluation.

| Role  | Email                                 | Password    |
| ----- | ------------------------------------- | ----------- |
| Fan   | _fill in (sign up on the live app)_ | _fill in_ |
| Admin | _fill in (`ADMIN_EMAIL`)_         | _fill in_ |

## Tests

With the backend running:

    cd backend
    pip install -r requirements-dev.txt
    python -m pytest -v

Set `BASE_URL` to run the contract tests against a deployment. Last local run: 14 passed.

## Feature status

| Feature                               | Status                                                          |
| ------------------------------------- | --------------------------------------------------------------- |
| M1 Auth and roles                     | Done                                                            |
| M2 Live feed and scorecard            | Done (team score, wickets, overs, run rate)                     |
| M3 WebSocket fan-out and replay       | Done locally; 50-client latency not yet measured on a live link |
| M4 Predictions and leaderboard        | Done; an adjacent bucket earns 3 points                         |
| M5 Chat, rate limit, moderation       | Done                                                            |
| M6 AI commentary and Ask              | Done; limited by LLM quota                                      |
| M7 Mobile UI and accessibility basics | Done; no formal accessibility audit                             |
| G1 Redis scaling                      | Not implemented                                                 |
| G2 Innings summary                    | Not implemented                                                 |
| Bonus features                        | Not implemented                                                 |

The running app also uses an LLM for commentary, question classification and chat moderation.
