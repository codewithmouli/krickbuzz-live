"""Runs against a live server. Set BASE_URL to test a deployment."""
import json, os, uuid
import httpx
import pytest
from websockets.sync.client import connect

BASE = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
api = httpx.Client(base_url=BASE + "/api", timeout=20)
MATCH = "/matches/demo"


@pytest.fixture(scope="module")
def fan():
    try:
        api.get("/health")
    except httpx.TransportError:
        pytest.skip(f"No server at {BASE}")
    body = {"email": f"{uuid.uuid4().hex}@test.com", "password": "secret123", "name": "Tester"}
    assert api.post("/auth/signup", json=body).status_code == 201
    login = api.post("/auth/login", json=body).json()
    assert login["user"]["role"] == "fan"
    return {"Authorization": f"Bearer {login['token']}"}


def test_health(fan):
    assert api.get("/health").json() == {"status": "ok"}


def test_balls_are_sequenced(fan):
    seqs = [b["seq"] for b in api.get(MATCH + "/balls?since=-10").json()["balls"]]
    assert seqs and seqs == list(range(seqs[0], seqs[0] + len(seqs)))


def test_websocket_replays_then_goes_live(fan):
    start = api.get(MATCH + "/balls?since=-5").json()["balls"][0]["seq"]
    url = BASE.replace("http", "ws", 1) + f"/ws?matchId=demo&since={start}"
    seqs = []
    with connect(url) as socket:
        while len(seqs) < 7:
            message = json.loads(socket.recv(timeout=10))
            if message["type"] == "ball":
                seqs.append(message["seq"])
    assert seqs == list(range(start + 1, start + 8))


def test_no_double_prediction(fan):
    state = api.get(MATCH + "/balls?since=-1").json()["balls"][0]["state"]
    body = {"innings": state["innings"], "over": state["over"] + 1, "bucket": "6-10"}
    first = api.post(MATCH + "/predictions", json=body, headers=fan).status_code
    second = api.post(MATCH + "/predictions", json=body, headers=fan).status_code
    assert first in (201, 409) and second == 409


def test_moderation_and_rate_limit(fan):
    codes = [api.post(MATCH + "/chat", json={"text": "you idiot"}, headers=fan).status_code
             for _ in range(6)]
    assert codes == [422] * 5 + [429]


def test_protected_routes(fan):
    assert api.post(MATCH + "/chat", json={"text": "hi"}).status_code == 401
    assert api.post(MATCH + "/simulate", headers=fan).status_code == 403
