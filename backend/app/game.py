import asyncio, json, logging, os, random, re
from . import core

TEAMS = [["Arjun", "Vikram", "Rahul", "Sameer", "Dev", "Karan", "Nikhil", "Irfan", "Manoj", "Tarun", "Yash"],
         ["Rohan", "Aditya", "Farhan", "Kunal", "Pranav", "Sanjay", "Varun", "Harsh", "Imran", "Deepak", "Ajay"]]
BUCKETS = ["0-5", "6-10", "11+"]
lock = asyncio.Lock()
clients: dict[str, set[asyncio.Queue]] = {}
tasks = set()
state = None

def new_innings(cycle=1, innings=1, target=None):
    return dict(cycle=cycle, innings=innings, over=0, legal=0, runs=0, wickets=0, over_runs=0,
                striker=0, partner=1, target=target, done=False)

def broadcast(match_id, msg):
    for q in list(clients.get(match_id, ())):
        try:
            q.put_nowait(msg)
        except asyncio.QueueFull:  # slow client: disconnect it so it replays on reconnect
            clients[match_id].discard(q)
            while not q.empty():
                q.get_nowait()
            q.put_nowait(None)

async def load():
    global state
    row = await core.pool.fetchrow("select data from balls where match_id='demo' order by seq desc limit 1")
    state = json.loads(row["data"])["state"] if row else new_innings()

async def bowl():
    global state
    async with lock:
        s = dict(state)
        if s["done"]:
            if s["innings"] == 1:
                s = new_innings(s["cycle"], 2, s["runs"] + 1)
            else:
                s = new_innings(s["cycle"] + 1)
        if s["legal"] % 6 == 0 and s["over"] == s["legal"] // 6:
            s["over"] += 1
            s["over_runs"] = 0
        batting = TEAMS[s["innings"] - 1]
        bowler = TEAMS[2 - s["innings"]][6 + (s["over"] - 1) % 5]
        outcome = random.choices(["0", "1", "2", "4", "6", "W", "wd", "nb"],
                                 [32, 36, 9, 11, 5, 4, 2, 1])[0]
        extra = outcome if outcome in ("wd", "nb") else None
        wicket = outcome == "W"
        bat_runs = 0 if extra or wicket else int(outcome)
        runs = bat_runs + (1 if extra else 0)
        batter = batting[s["striker"]]
        s["runs"] += runs
        s["over_runs"] += runs
        s["legal"] += 0 if extra else 1
        if wicket:
            s["wickets"] += 1
            s["striker"] = s["wickets"] + 1
        if bat_runs % 2:
            s["striker"], s["partner"] = s["partner"], s["striker"]
        over_done = not extra and s["legal"] % 6 == 0
        if over_done:
            s["striker"], s["partner"] = s["partner"], s["striker"]
        s["done"] = bool(s["wickets"] >= 10 or s["legal"] >= 120 or (s["target"] and s["runs"] >= s["target"]))
        over, innings, cycle = s["over"], s["innings"], s["cycle"]
        score = dict(runs=s["runs"], wickets=s["wickets"], overs=f"{s['legal']//6}.{s['legal']%6}",
                     run_rate=round(s["runs"] * 6 / s["legal"], 2) if s["legal"] else 0, target=s["target"])
        # The next innings starts at once so fans can predict its first over.
        if s["done"]:
            next_state = new_innings(cycle, 2, s["runs"] + 1) if innings == 1 else new_innings(cycle + 1)
        else:
            next_state = s
        seq = await core.pool.fetchval("select coalesce(max(seq),0)+1 from balls where match_id='demo'")
        ball = dict(type="ball", seq=seq, cycle=cycle, innings=innings, over=over, batter=batter,
                    bowler=bowler, runs=runs, bat_runs=bat_runs, extra=extra, wicket=wicket,
                    score=score, state=next_state, commentary=None)
        async with core.pool.acquire() as db, db.transaction():
            await db.execute("insert into balls values('demo',$1,$2)", seq, json.dumps(ball))
            if over_done or s["done"]:
                actual = 0 if s["over_runs"] <= 5 else 1 if s["over_runs"] <= 10 else 2
                await db.execute(
                    "update predictions set points = case abs(array_position($5::text[],bucket)-1-$6) "
                    "when 0 then 10 when 1 then 3 else 0 end "
                    "where match_id='demo' and cycle=$1 and innings=$2 and over=$3 and $4",
                    cycle, innings, over, True, BUCKETS, actual)
        state = next_state
        broadcast("demo", ball)
    task = asyncio.create_task(commentate(ball))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return ball

async def commentate(ball):
    what = "OUT" if ball["wicket"] else {"wd": "wide", "nb": "no ball"}.get(ball["extra"], f"{ball['bat_runs']} runs")
    fallback = f"{ball['bowler']} to {ball['batter']}: {what}."
    facts = f"Bowler: {ball['bowler']}. Batter: {ball['batter']}. Result: {what}."
    text = None
    if len(tasks) <= 4 and clients.get("demo"):  # save quota when nobody is watching
        text = await core.llm("Write one short cricket commentary line using only these facts. No statistics.", facts)
    if not text or set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", facts)):
        text = fallback
    text = text.splitlines()[0][:200]
    await core.pool.execute("update balls set data=jsonb_set(data,'{commentary}',to_jsonb($2::text)) "
                            "where match_id='demo' and seq=$1", ball["seq"], text)
    broadcast("demo", {"type": "commentary", "seq": ball["seq"], "text": text})

async def simulator():
    loop = asyncio.get_running_loop()
    while True:
        started = loop.time()
        try:
            await bowl()
        except Exception:
            logging.exception("ball failed")
        await asyncio.sleep(max(0, float(os.getenv("BALL_INTERVAL", 2.5)) - (loop.time() - started)))
