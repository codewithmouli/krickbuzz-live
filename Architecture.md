
# Architecture

## Diagram

```mermaid
flowchart LR
  UI[React client] -->|REST| API[FastAPI]
  UI <-->|WebSocket| HUB[In-memory hub]
  SIM[Ball simulator] -->|store| DB[(Neon Postgres)]
  SIM -->|then broadcast| HUB
  API --> DB
  API --> HUB
  API -->|moderate, classify| LLM[LLM API]
  SIM -.->|commentary, in background| LLM
```

The API, hub and simulator run in one process.

## Data model

| Table           | Columns                                                 | Key rule                    |
| --------------- | ------------------------------------------------------- | --------------------------- |
| `users`       | id, email, password (salted scrypt), name, role         | email unique                |
| `matches`     | id, title                                               | `demo` is seeded          |
| `balls`       | match_id, seq, data (JSONB)                             | primary key (match_id, seq) |
| `predictions` | match_id, cycle, innings, over, user_id, bucket, points | one per fan per over        |
| `chat`        | id, match_id, user_id, text, created_at                 |                             |

`cycle` counts repeats of the looping demo match, while `seq` keeps increasing.

## Key flows

- **Ball:** generate, store (and score a finished over in the same transaction), broadcast, then add commentary.
- **Reconnect:** subscribe to live events, replay balls after `since`, skip duplicates by `seq`. A negative `since` returns the latest balls.
- **Predictions:** only the next over is open. A lock shared with the simulator prevents late entries.
- **Ask:** the model only picks an intent and player. Code calculates every number from stored balls, and other intents are refused.
- **Commentary:** a line containing a number absent from the ball facts is replaced by a template.

## Trade-offs

| Choice                                             | Benefit                        | Cost                                                       |
| -------------------------------------------------- | ------------------------------ | ---------------------------------------------------------- |
| Single process                                     | Simple, fast fan-out           | Cannot scale horizontally                                  |
| Ball stored as JSONB                               | Easy replay and state recovery | Weaker for analytics; Ask reads every ball of the match id |
| Fixed Ask intents                                  | No invented statistics         | Narrow range of questions                                  |
| AI commentary skipped with no viewers or when busy | Saves quota                    | Those balls get template lines                             |
| Moderation allows messages if the LLM fails        | Chat stays usable              | Only the word list protects it then                        |
| Token in localStorage                              | Simple                         | Exposed if a script injection occurs                       |

## At 100,000 fans

The single process breaks first: it holds every socket and sends every message. Reconnect storms would then load the database with replays.

Next steps: several hub instances behind a load balancer with Redis pub/sub, one dedicated simulator, a cache of recent balls, capped replay, and shared rate limiting.
