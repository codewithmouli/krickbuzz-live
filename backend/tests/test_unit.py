import asyncio, json
from unittest.mock import AsyncMock, MagicMock
import pytest
from app import ask, core, game, main


def test_password_hashing():
    stored = core.hash_pw("secret123")
    assert "secret123" not in stored
    assert core.check_pw("secret123", stored)
    assert not core.check_pw("wrong", stored)


@pytest.mark.parametrize("outcome,runs,overs,wickets", [
    ("4", 4, "0.1", 0), ("wd", 1, "0.0", 0), ("nb", 1, "0.0", 0), ("W", 0, "0.1", 1)])
def test_scoreboard_counts_legal_balls_only(monkeypatch, outcome, runs, overs, wickets):
    pool = MagicMock()
    pool.fetchval = AsyncMock(return_value=1)
    pool.acquire.return_value.__aenter__.return_value.execute = AsyncMock()
    pool.acquire.return_value.__aenter__.return_value.transaction = MagicMock()
    monkeypatch.setattr(core, "pool", pool)
    monkeypatch.setattr(game, "state", game.new_innings())
    monkeypatch.setattr(game, "commentate", AsyncMock())
    monkeypatch.setattr(game.random, "choices", lambda *a, **k: [outcome])
    score = asyncio.run(game.bowl())["score"]
    assert (score["runs"], score["overs"], score["wickets"]) == (runs, overs, wickets)


def ask_with(monkeypatch, reply, question):
    ball = dict(cycle=1, innings=1, batter="Dev", bowler="Ajay", bat_runs=4, wicket=False,
                score=dict(runs=4, wickets=0, overs="0.1"))
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[{"data": json.dumps(ball)}])
    monkeypatch.setattr(core, "pool", pool)
    monkeypatch.setattr(core, "llm", AsyncMock(return_value=reply))
    return asyncio.run(ask.answer("demo", question))


def test_answers_come_from_stored_balls(monkeypatch):
    reply = '{"intent":"top_scorer","player":null,"runs":999}'
    answer = ask_with(monkeypatch, reply, "top scorer?")
    assert "Dev with 4 runs" in answer and "999" not in answer


def test_unsupported_question_is_refused(monkeypatch):
    assert ask_with(monkeypatch, "Mumbai will win by 50", "who will win?") == ask.REFUSE


def test_word_list():
    assert main.ABUSE.search("you idiot")
    assert not main.ABUSE.search("what a great shot")
