def recv_until(ws, predicate, limit=40):
    last = None
    for _ in range(limit):
        msg = ws.receive_json()
        last = msg
        if msg.get("type") == "state" and predicate(msg):
            return msg
        if msg.get("type") == "error" and predicate(msg):
            return msg
    raise AssertionError(f"Expected message not received; last={last}")


def test_online_room_move_draw_rematch_resign_and_spectator(client):
    created = client.post("/api/rooms", json={
        "player_name": "Host",
        "player_id": "host-id",
        "color": "white",
        "time_control": {"initial_ms": None, "increment_ms": 0, "label": "∞"},
    })
    assert created.status_code == 200
    info = created.json()
    code = info["code"]
    host_token = info["host_token"]
    assert info["host_color"] == "white"

    with client.websocket_connect(f"/ws/rooms/{code}?name=Host&token={host_token}&player_id=host-id") as host:
        joined = host.receive_json()
        assert joined["type"] == "joined"
        assert joined["role"] == "host"
        host_state = recv_until(host, lambda m: m["room"]["status"] == "waiting")

        with client.websocket_connect(f"/ws/rooms/{code}?name=Guest&player_id=guest-id") as guest:
            g_joined = guest.receive_json()
            assert g_joined["type"] == "joined"
            assert g_joined["role"] == "guest"
            guest_token = g_joined["token"]
            assert guest_token
            guest_state = recv_until(guest, lambda m: m["room"]["status"] == "playing" and m.get("game"))
            host_state = recv_until(host, lambda m: m["room"]["status"] == "playing" and m.get("game"))
            assert host_state["game"]["id"] == guest_state["game"]["id"]
            game_id = guest_state["game"]["id"]

            host.send_json({"type": "move", "uci": "e2e4"})
            g_state = recv_until(guest, lambda m: len((m.get("game") or {}).get("moves_san", [])) == 1)
            host_state = recv_until(host, lambda m: len((m.get("game") or {}).get("moves_san", [])) == 1)
            assert g_state["game"]["moves_san"] == ["e4"]

            guest.send_json({"type": "move", "uci": "e7e5"})
            g_state = recv_until(guest, lambda m: len((m.get("game") or {}).get("moves_san", [])) == 2)
            host_state = recv_until(host, lambda m: len((m.get("game") or {}).get("moves_san", [])) == 2)
            assert host_state["game"]["moves_san"] == ["e4", "e5"]

            host.send_json({"type": "draw_offer"})
            offer_state = recv_until(guest, lambda m: m["room"]["draw_offer_by"] == "white")
            recv_until(host, lambda m: m["room"]["draw_offer_by"] == "white")
            assert offer_state["room"]["draw_offer_by"] == "white"

            guest.send_json({"type": "draw_accept"})
            g_final = recv_until(guest, lambda m: m["room"]["status"] == "finished")
            h_final = recv_until(host, lambda m: m["room"]["status"] == "finished")
            assert g_final["game"]["result"] == "1/2-1/2"
            assert h_final["game"]["result_reason"] == "agreement"
            assert g_final["game"]["id"] == game_id

            host.send_json({"type": "rematch"})
            recv_until(host, lambda m: "host" in m["room"].get("rematch_requested", []))
            recv_until(guest, lambda m: "host" in m["room"].get("rematch_requested", []))
            guest.send_json({"type": "rematch"})
            new_host = recv_until(
                host,
                lambda m: m["room"]["status"] == "playing" and m.get("game") and m["game"]["id"] != game_id,
            )
            new_guest = recv_until(
                guest,
                lambda m: m["room"]["status"] == "playing" and m.get("game") and m["game"]["id"] != game_id,
            )
            assert new_host["game"]["moves_san"] == []
            assert new_guest["room"]["host_color"] == "black"
            assert new_guest["room"]["guest_color"] == "white"
            new_id = new_guest["game"]["id"]

            guest.send_json({"type": "move", "uci": "e2e4"})
            host_state = recv_until(
                host,
                lambda m: (m.get("game") or {}).get("id") == new_id and m["game"]["moves_san"] == ["e4"],
            )
            recv_until(guest, lambda m: m["game"]["id"] == new_id and m["game"]["moves_san"] == ["e4"])

            host.send_json({"type": "resign"})
            h_resigned = recv_until(host, lambda m: m["room"]["status"] == "finished")
            g_resigned = recv_until(guest, lambda m: m["room"]["status"] == "finished")
            assert h_resigned["game"]["result"] == "1-0"
            assert g_resigned["game"]["result_reason"] == "resignation"

            with client.websocket_connect(f"/ws/rooms/{code}?name=Watcher") as watcher:
                w_joined = watcher.receive_json()
                assert w_joined["role"] == "spectator"
                recv_until(watcher, lambda m: m["room"]["status"] == "finished")
                watcher.send_json({"type": "move", "uci": "d2d4"})
                error = watcher.receive_json()
                assert error["type"] == "error"

    info_after = client.get(f"/api/rooms/{code}").json()
    assert info_after["status"] == "finished"
    online_games = [g for g in client.get("/api/games?mode=online").json()]
    assert len(online_games) >= 2


def test_room_not_found_and_reconnect(client):
    assert client.get("/api/rooms/NOPE99").status_code == 404

    created = client.post("/api/rooms", json={
        "player_name": "Solo",
        "color": "black",
        "time_control": {"initial_ms": 300000, "increment_ms": 0, "label": "5+0"},
    }).json()
    code = created["code"]
    token = created["host_token"]
    assert created["host_color"] == "black"

    with client.websocket_connect(f"/ws/rooms/{code}?name=Solo&token={token}") as host:
        joined = host.receive_json()
        assert joined["role"] == "host"
        recv_until(host, lambda m: m["room"]["status"] == "waiting")
    # Host reconnect should restore the same host seat with the stored token.
    with client.websocket_connect(f"/ws/rooms/{code}?name=Solo&token={token}") as host:
        joined = host.receive_json()
        assert joined["role"] == "host"
        recv_until(host, lambda m: m["room"]["status"] == "waiting" and m["room"]["host_name"] == "Solo")

    with client.websocket_connect("/ws/rooms/UNKNOWN") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert msg["code"] == "room_not_found"
