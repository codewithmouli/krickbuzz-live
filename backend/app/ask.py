import json
from collections import Counter
from . import core

INTENTS = ["score", "top_scorer", "top_wicket_taker", "player_runs", "sixes", "fours", "unsupported"]
REFUSE = "I can't answer that from the match data."

async def answer(match_id, question):
    rows = await core.pool.fetch("select data from balls where match_id=$1 order by seq", match_id)
    if not rows:
        return "No balls have been bowled yet."
    balls = [json.loads(r["data"]) for r in rows]
    last = balls[-1]
    balls = [b for b in balls if b["cycle"] == last["cycle"]]
    players = sorted({b["batter"] for b in balls})
    # The model only classifies the question. Every number below is computed from stored balls.
    reply = await core.llm(
        f"Classify a cricket question. Reply with JSON only: {{\"intent\":one of {INTENTS},\"player\":name or null}}. "
        f"Players: {players}. Intents cover the whole current match (score: current innings). "
        "Use unsupported for anything else, including any extra condition such as a particular over, "
        "innings or phase, predictions or opinions.", question)
    try:
        parsed = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
        intent, player = parsed["intent"], parsed.get("player")
    except Exception:
        q = question.lower().strip(" ?")
        exact = {"who is the top scorer": "top_scorer", "what is the score": "score",
                 "who has the most wickets": "top_wicket_taker"}
        intent, player = exact.get(q, "unsupported"), None
    runs, wickets = Counter(), Counter()
    for b in balls:
        runs[b["batter"]] += b["bat_runs"]
        if b["wicket"]:
            wickets[b["bowler"]] += 1
    def leaders(c):
        best = max(c.values())
        return ", ".join(n for n, v in c.items() if v == best), best
    if intent == "score":
        s = last["score"]
        return f"Innings {last['innings']}: {s['runs']}/{s['wickets']} after {s['overs']} overs."
    if intent == "top_scorer":
        name, n = leaders(runs)
        return f"Top scorer in this match: {name} with {n} runs."
    if intent == "top_wicket_taker":
        if not wickets:
            return "No wickets have fallen yet."
        name, n = leaders(wickets)
        return f"Most wickets in this match: {name} with {n}."
    if intent == "player_runs" and player in players:
        return f"{player} has scored {runs[player]} runs in this match."
    if intent in ("sixes", "fours"):
        value = 6 if intent == "sixes" else 4
        return f"{sum(b['bat_runs'] == value for b in balls)} {intent} have been hit in this match."
    return REFUSE
