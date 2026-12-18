import time


def test_system_settings_and_engine(client):
    assert client.get("/api/health").json()["status"] == "ok"
    status = client.get("/api/engine/status").json()
    assert status["kind"] in ("stockfish", "builtin")
    assert status["name"]

    settings = client.get("/api/settings").json()
    assert settings["language"] in ("ru", "en")
    updated = client.put("/api/settings", json={"nickname": "Tester", "language": "en", "board_theme": "brown"}).json()
    assert updated["nickname"] == "Tester"
    assert updated["language"] == "en"
    assert updated["board_theme"] == "brown"
    assert client.put("/api/settings", json={"language": "de"}).status_code == 400

    ev = client.post("/api/engine/eval", json={
        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "movetime_ms": 80,
        "multipv": 2,
    })
    assert ev.status_code == 200
    data = ev.json()
    assert data["lines"]
    assert data["eval"]["text"]

    quality = client.post("/api/engine/move-quality", json={
        "fen_before": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "uci": "e2e4",
        "movetime_ms": 80,
    })
    assert quality.status_code == 200
    assert quality.json()["classification"] in ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")


def test_local_game_flow_undo_resign_history_and_timeout(client):
    created = client.post("/api/games", json={
        "mode": "local",
        "time_control": {"initial_ms": None, "increment_ms": 0, "label": "∞"},
    })
    assert created.status_code == 200
    game = created.json()
    gid = game["id"]
    assert game["status"] == "active"
    assert game["turn"] == "white"

    bad = client.post(f"/api/games/{gid}/move", json={"from": "e2", "to": "e5"})
    assert bad.status_code == 400

    moved = client.post(f"/api/games/{gid}/move", json={"from": "e2", "to": "e4"}).json()
    assert moved["moves_san"] == ["e4"]
    assert moved["last_move"]["from"] == "e2"
    assert moved["move_history"][0]["fen_before"]

    moved2 = client.post(f"/api/games/{gid}/move", json={"from": "e7", "to": "e5"}).json()
    assert moved2["moves_san"] == ["e4", "e5"]

    undone = client.post(f"/api/games/{gid}/undo").json()
    assert undone["moves_san"] == ["e4"]

    pgn = client.get(f"/api/games/{gid}/pgn").text
    assert "1. e4" in pgn

    resigned = client.post(f"/api/games/{gid}/resign", json={"side": "white"}).json()
    assert resigned["status"] == "finished"
    assert resigned["result"] == "0-1"
    assert resigned["result_reason"] == "resignation"

    history = client.get("/api/games").json()
    assert any(item["id"] == gid for item in history)
    assert client.delete(f"/api/games/{gid}").json()["ok"] is True
    assert client.get(f"/api/games/{gid}").status_code == 404

    timed = client.post("/api/games", json={
        "mode": "local",
        "time_control": {"initial_ms": 150, "increment_ms": 0, "label": "0.15"},
    }).json()
    time.sleep(0.25)
    expired = client.get(f"/api/games/{timed['id']}").json()
    assert expired["status"] == "finished"
    assert expired["result"] == "0-1"
    assert expired["result_reason"] == "timeout"


def test_bot_game_and_draw(client):
    created = client.post("/api/games", json={
        "mode": "bot",
        "color": "white",
        "bot_level": 1,
        "time_control": {"initial_ms": None, "increment_ms": 0, "label": "∞"},
    })
    assert created.status_code == 200
    game = created.json()
    assert game["mode"] == "bot"
    assert game["local_side"] == "white"
    moved = client.post(f"/api/games/{game['id']}/move", json={"from": "e2", "to": "e4"})
    assert moved.status_code == 200
    updated = moved.json()
    assert len(updated["moves_san"]) >= 2
    assert updated["moves_san"][0] == "e4"

    undone = client.post(f"/api/games/{game['id']}/undo").json()
    assert undone["moves_san"] == []
    assert undone["turn"] == "white"

    local = client.post("/api/games", json={
        "mode": "local",
        "time_control": {"initial_ms": None, "increment_ms": 0, "label": "∞"},
    }).json()
    drawn = client.post(f"/api/games/{local['id']}/draw", json={"action": "offer"}).json()
    assert drawn["status"] == "finished"
    assert drawn["result"] == "1/2-1/2"
    assert drawn["result_reason"] == "agreement"


def test_pgn_import_and_history(client):
    pgn = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5"
    imported = client.post("/api/import/pgn", json={"pgn": pgn})
    assert imported.status_code == 200
    data = imported.json()
    assert data["mode"] == "import"
    assert data["moves_san"] == ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]
    assert data["opening"]["id"] == "italian-game"
    assert data["status"] == "finished"
    history = client.get("/api/games?mode=import").json()
    assert any(item["id"] == data["id"] for item in history)
    assert client.post("/api/import/pgn", json={"pgn": "1. e4 e9"}).status_code == 400


def test_puzzles_api_flow(client):
    listing = client.get("/api/puzzles").json()
    assert len(listing["puzzles"]) >= 30
    assert listing["state"]["rating"] == 1000

    puzzle = client.get("/api/puzzles/mate-001").json()
    assert "solution" not in puzzle
    assert puzzle["progress"]["solved"] is False
    assert puzzle["state"]["total"] >= 30
    assert "solved_total" in puzzle["state"]

    hint = client.get("/api/puzzles/mate-001/hint?ply=0").json()
    assert hint["from"] == "a1" and hint["to"] == "a8"

    wrong = client.post("/api/puzzles/mate-001/move", json={"ply": 0, "uci": "g1f2"}).json()
    assert wrong["correct"] is False
    assert wrong["state"]["rating"] < 1000

    solved = client.post("/api/puzzles/mate-001/move", json={"ply": 0, "uci": "a1a8", "elapsed_ms": 1500})
    assert solved.status_code == 200
    result = solved.json()
    assert result["correct"] is True
    assert result["solved"] is True
    assert result["status"] == "checkmate"
    assert result["progress"]["solved"] is True
    assert result["state"]["solved_count"] == 1

    solution = client.get("/api/puzzles/mate-001/solution").json()
    assert solution["solution"] == ["Ra8#"]
    daily = client.get("/api/puzzles/daily").json()
    assert daily["id"]


def test_lessons_openings_and_endgames_api(client):
    chapters = client.get("/api/lessons").json()["chapters"]
    assert len(chapters) == 4
    lesson = client.get("/api/lessons/board-coordinates").json()
    assert "steps" in lesson

    wrong = client.post("/api/lessons/board-coordinates/check", json={"step": 2, "uci": "e2e3"}).json()
    assert wrong["correct"] is False
    right = client.post("/api/lessons/board-coordinates/check", json={"step": 2, "uci": "e2e4"}).json()
    assert right["correct"] is True
    assert right["progress"]["step"] == 3
    quiz_bad = client.post("/api/lessons/board-coordinates/check", json={"step": 1, "answer": "b"}).json()
    assert quiz_bad["correct"] is False
    quiz_ok = client.post("/api/lessons/board-coordinates/check", json={"step": 1, "answer": "a"}).json()
    assert quiz_ok["correct"] is True
    reset = client.post("/api/lessons/board-coordinates/reset").json()
    assert reset == {"step": 0, "completed": False}

    opening_list = client.get("/api/openings").json()["openings"]
    assert len(opening_list) >= 20
    ident = client.post("/api/openings/identify", json={"moves_san": ["e4", "e5", "Nf3", "Nc6", "Bc4"]}).json()
    assert ident["opening"]["id"] == "italian-game"

    wrong_move = client.post("/api/openings/italian-game/check", json={"ply": 0, "uci": "e2e3"}).json()
    assert wrong_move["correct"] is False
    assert wrong_move["expected_san"] == "e4"
    correct = client.post("/api/openings/italian-game/check", json={"ply": 4, "uci": "f1c4"}).json()
    assert correct["correct"] is True

    drills = client.get("/api/endgames").json()["endgames"]
    assert len(drills) >= 7
    started = client.post("/api/endgames/kq-vs-k/start", json={"player_name": "Tester"}).json()
    assert started["mode"] == "endgame"
    assert started["endgame"]["id"] == "kq-vs-k"
    assert started["local_side"] == "white"
    assert started["status"] == "active"


def test_review_job_and_stats(client):
    game = client.post("/api/games", json={
        "mode": "local",
        "time_control": {"initial_ms": None, "increment_ms": 0, "label": "∞"},
        "player_id": "tester",
    }).json()
    gid = game["id"]
    client.post(f"/api/games/{gid}/move", json={"from": "e2", "to": "e4"})
    client.post(f"/api/games/{gid}/move", json={"from": "e7", "to": "e5"})
    client.post(f"/api/games/{gid}/resign", json={"side": "white"})

    job_resp = client.post("/api/analysis/review", json={"game_id": gid, "depth": 2, "movetime_ms": 60})
    assert job_resp.status_code == 200
    job = job_resp.json()
    for _ in range(100):
        job = client.get(f"/api/analysis/jobs/{job['id']}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert job["status"] == "done", job.get("error")
    result = job["result"]
    assert len(result["moves"]) == 2
    assert all(move["classification"] for move in result["moves"])
    assert result["summary"]["accuracy_white"] is not None
    assert result["eval_graph"]

    refreshed = client.get(f"/api/games/{gid}").json()
    assert refreshed["review"] is not None
    assert refreshed["accuracy_white"] is not None

    stats = client.get("/api/stats?player_id=tester").json()
    assert stats["total_games"] >= 1
    assert stats["puzzles"]["total"] >= 30
    assert stats["lessons"]["total"] >= 12

    reset = client.post("/api/settings/reset-progress")
    assert reset.status_code == 200
