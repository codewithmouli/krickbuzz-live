
import asyncio
import json
import logging
import os
import random
import re

from . import core

TEAMS = [
    [
        "Arjun", "Vikram", "Rahul", "Sameer", "Dev",
        "Karan", "Nikhil", "Irfan", "Manoj", "Tarun", "Yash"
    ],
    [
        "Rohan", "Aditya", "Farhan", "Kunal", "Pranav",
        "Sanjay", "Varun", "Harsh", "Imran", "Deepak", "Ajay"
    ]
]

BUCKETS = ["0-5", "6-10", "11+"]

MATCH_ID = "demo"

# Synchronizes simulator operations within this Python process.
lock = asyncio.Lock()

# Client WebSocket queues.
clients: dict[str, set[asyncio.Queue]] = {}

# Background commentary tasks.
tasks = set()

# Current match state.
state = None

def new_innings(cycle=1, innings=1, target=None):
    return {
        "cycle": cycle,
        "innings": innings,
        "over": 0,
        "legal": 0,
        "runs": 0,
        "wickets": 0,
        "over_runs": 0,
        "striker": 0,
        "partner": 1,
        "target": target,
        "done": False
    }

def decode_data(data):
    """Safely decode JSONB data returned by PostgreSQL."""
    if isinstance(data, dict):
        return data

    if isinstance(data, str):
        return json.loads(data)

    raise ValueError("Invalid ball data stored in database")

def broadcast(match_id, msg):
    """Broadcast messages to connected WebSocket clients."""

    for q in list(clients.get(match_id, ())):
        try:
            q.put_nowait(msg)

        except asyncio.QueueFull:
            # Disconnect slow clients so they can replay missed events.
            clients[match_id].discard(q)

            while not q.empty():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    break

            try:
                q.put_nowait(None)
            except asyncio.QueueFull:
                pass

async def load():
    """
    Restore the latest match state from PostgreSQL.

    Existing ball records are preserved.
    """

    global state

    row = await core.pool.fetchrow(
        """
        SELECT data
        FROM balls
        WHERE match_id = $1
        ORDER BY seq DESC
        LIMIT 1
        """,
        MATCH_ID
    )

    if row:
        ball = decode_data(row["data"])
        state = ball["state"]
    else:
        state = new_innings()

    logging.info(
        "Match state loaded: cycle=%s innings=%s runs=%s wickets=%s",
        state["cycle"],
        state["innings"],
        state["runs"],
        state["wickets"]
    )

    return state

async def get_latest_state(db):
    """Retrieve the latest persisted match state."""

    row = await db.fetchrow(
        """
        SELECT data
        FROM balls
        WHERE match_id = $1
        ORDER BY seq DESC
        LIMIT 1
        """,
        MATCH_ID
    )

    if row:
        ball = decode_data(row["data"])
        return ball["state"]

    return new_innings()

async def bowl():
    """
    Generate and persist one cricket ball.

    A PostgreSQL transaction-level advisory lock prevents
    multiple simulator instances from allocating the same
    sequence number or advancing the same match state.
    """

    global state

    async with lock:

        async with core.pool.acquire() as db:

            async with db.transaction():

                # IMPORTANT:
                # Synchronize simulator instances across processes.
                await db.execute(
                    "SELECT pg_advisory_xact_lock($1)",
                    734921
                )

                # Always use the latest committed match state.
                s = dict(await get_latest_state(db))

                if s["done"]:

                    if s["innings"] == 1:
                        s = new_innings(
                            s["cycle"],
                            2,
                            s["runs"] + 1
                        )

                    else:
                        s = new_innings(
                            s["cycle"] + 1
                        )

                # Start the next over when required.
                if (
                    s["legal"] % 6 == 0
                    and s["over"] == s["legal"] // 6
                ):
                    s["over"] += 1
                    s["over_runs"] = 0

                batting = TEAMS[s["innings"] - 1]

                bowler = TEAMS[2 - s["innings"]][
                    6 + (s["over"] - 1) % 5
                ]

                # Generate ball outcome.
                outcome = random.choices(
                    ["0", "1", "2", "4", "6", "W", "wd", "nb"],
                    [32, 36, 9, 11, 5, 4, 2, 1]
                )[0]

                extra = (
                    outcome
                    if outcome in ("wd", "nb")
                    else None
                )

                wicket = outcome == "W"

                bat_runs = (
                    0
                    if extra or wicket
                    else int(outcome)
                )

                runs = bat_runs + (1 if extra else 0)

                batter = batting[s["striker"]]

                # Update innings score.
                s["runs"] += runs
                s["over_runs"] += runs

                # Extras do not count as legal deliveries.
                s["legal"] += 0 if extra else 1

                if wicket:
                    s["wickets"] += 1
                    s["striker"] = s["wickets"] + 1

                # Change strike after odd batting runs.
                if bat_runs % 2:
                    s["striker"], s["partner"] = (
                        s["partner"],
                        s["striker"]
                    )

                over_done = (
                    not extra
                    and s["legal"] % 6 == 0
                )

                if over_done:
                    s["striker"], s["partner"] = (
                        s["partner"],
                        s["striker"]
                    )

                # Check innings completion.
                s["done"] = bool(
                    s["wickets"] >= 10
                    or s["legal"] >= 120
                    or (
                        s["target"]
                        and s["runs"] >= s["target"]
                    )
                )

                over = s["over"]
                innings = s["innings"]
                cycle = s["cycle"]

                score = {
                    "runs": s["runs"],
                    "wickets": s["wickets"],
                    "overs": (
                        f"{s['legal'] // 6}."
                        f"{s['legal'] % 6}"
                    ),
                    "run_rate": (
                        round(
                            s["runs"] * 6 / s["legal"],
                            2
                        )
                        if s["legal"]
                        else 0
                    ),
                    "target": s["target"]
                }

                # Prepare state for the next ball.
                if s["done"]:

                    if innings == 1:
                        next_state = new_innings(
                            cycle,
                            2,
                            s["runs"] + 1
                        )

                    else:
                        next_state = new_innings(
                            cycle + 1
                        )

                else:
                    next_state = s

                # Allocate sequence number INSIDE the
                # transaction-level advisory lock.
                seq = await db.fetchval(
                    """
                    SELECT COALESCE(MAX(seq), 0) + 1
                    FROM balls
                    WHERE match_id = $1
                    """,
                    MATCH_ID
                )

                ball = {
                    "type": "ball",
                    "seq": seq,
                    "cycle": cycle,
                    "innings": innings,
                    "over": over,
                    "batter": batter,
                    "bowler": bowler,
                    "runs": runs,
                    "bat_runs": bat_runs,
                    "extra": extra,
                    "wicket": wicket,
                    "score": score,
                    "state": next_state,
                    "commentary": None
                }

                # Explicit column names avoid depending on
                # the physical PostgreSQL column order.
                await db.execute(
                    """
                    INSERT INTO balls (match_id, seq, data)
                    VALUES ($1, $2, $3)
                    """,
                    MATCH_ID,
                    seq,
                    json.dumps(ball)
                )

                # Update prediction points at over completion.
                if over_done or s["done"]:

                    actual = (
                        0 if s["over_runs"] <= 5
                        else 1 if s["over_runs"] <= 10
                        else 2
                    )

                    await db.execute(
                        """
                        UPDATE predictions
                        SET points =
                            CASE ABS(
                                ARRAY_POSITION($4::text[], bucket)
                                - 1 - $5
                            )
                                WHEN 0 THEN 10
                                WHEN 1 THEN 3
                                ELSE 0
                            END
                        WHERE match_id = $1
                          AND cycle = $2
                          AND innings = $3
                        """,
                        MATCH_ID,
                        cycle,
                        innings,
                        BUCKETS,
                        actual
                    )

                # Transaction commits after leaving this block.

        # Update local state only after successful database commit.
        state = next_state

        # Broadcast only after the ball is safely persisted.
        broadcast(MATCH_ID, ball)

    # Run AI commentary outside the match lock.
    task = asyncio.create_task(safe_commentate(ball))

    tasks.add(task)
    task.add_done_callback(tasks.discard)

    return ball

async def safe_commentate(ball):
    """Prevent background commentary errors from affecting simulation."""

    try:
        await commentate(ball)

    except Exception:
        logging.exception(
            "Commentary failed for ball sequence %s",
            ball["seq"]
        )

async def commentate(ball):
    """Generate AI cricket commentary with a safe fallback."""

    what = (
        "OUT"
        if ball["wicket"]
        else {
            "wd": "wide",
            "nb": "no ball"
        }.get(
            ball["extra"],
            f"{ball['bat_runs']} runs"
        )
    )

    fallback = (
        f"{ball['bowler']} to {ball['batter']}: {what}."
    )

    facts = (
        f"Bowler: {ball['bowler']}. "
        f"Batter: {ball['batter']}. "
        f"Result: {what}."
    )

    text = None

    # Avoid unnecessary AI API calls when nobody is watching.
    if len(tasks) <= 4 and clients.get(MATCH_ID):

        try:
            text = await core.llm(
                "Write one short cricket commentary line "
                "using only these facts. No statistics.",
                facts
            )

        except Exception:
            logging.exception("AI commentary generation failed")

    # Validate generated commentary.
    if not text or not isinstance(text, str):

        text = fallback

    elif (
        set(re.findall(r"\d+", text))
        - set(re.findall(r"\d+", facts))
    ):

        text = fallback

    text = text.splitlines()[0][:200]

    # Update persisted commentary.
    await core.pool.execute(
        """
        UPDATE balls
        SET data = jsonb_set(
            data,
            '{commentary}',
            to_jsonb($2::text)
        )
        WHERE match_id = $1
          AND seq = $3
        """,
        MATCH_ID,
        text,
        ball["seq"]
    )

    # Broadcast commentary separately.
    broadcast(
        MATCH_ID,
        {
            "type": "commentary",
            "seq": ball["seq"],
            "text": text
        }
    )

async def simulator():
    """
    Main cricket simulator loop.

    Continues generating balls at the configured interval.
    Database errors are logged without crashing the process.
    """

    loop = asyncio.get_running_loop()

    interval = float(
        os.getenv("BALL_INTERVAL", "2.5")
    )

    interval = max(0.5, interval)

    logging.info(
        "Cricket simulator started. Ball interval: %s seconds",
        interval
    )

    while True:

        started = loop.time()

        try:
            await bowl()

        except asyncio.CancelledError:
            logging.info("Cricket simulator cancelled")
            raise

        except Exception:
            logging.exception(
                "Ball generation failed. "
                "The next iteration will retry."
            )

        elapsed = loop.time() - started

        await asyncio.sleep(
            max(0, interval - elapsed)
        )