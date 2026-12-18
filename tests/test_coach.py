import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.errors import ServiceError
from app.services import coach, tts

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
QUALITY = {
    "classification": "best",
    "cp_loss": 0.0,
    "accuracy": 100.0,
    "eval_before": {"text": "+0.30", "raw_cp": 30.0},
    "eval_after": {"text": "+0.35", "raw_cp": 35.0},
    "best_move_san": "e4",
    "best_line_pv_san": ["e4", "e5", "Nf3"],
}


def _commentary_payload(**overrides):
    payload = {
        "fen_before": START_FEN,
        "uci": "e2e4",
        "ply": 0,
        "move_number": 1,
        "side": "white",
        "language": "ru",
        "quality": QUALITY,
    }
    payload.update(overrides)
    return payload


def test_settings_masks_and_persists_deepseek_key(client):
    initial = client.get("/api/settings").json()
    assert "deepseek_api_key" not in initial
    assert initial["deepseek_api_key_set"] is False
    assert initial["commentary_enabled"] is True
    assert initial["commentary_voice"] is True
    assert initial["show_best_move_arrow"] is True

    saved = client.put("/api/settings", json={"deepseek_api_key": "  sk-secret-123  "}).json()
    assert "deepseek_api_key" not in saved
    assert saved["deepseek_api_key_set"] is True

    fetched = client.get("/api/settings")
    assert fetched.json()["deepseek_api_key_set"] is True
    assert "sk-secret-123" not in fetched.text
    status = client.get("/api/engine/status")
    assert status.json()["settings"]["deepseek_api_key_set"] is True
    assert "sk-secret-123" not in status.text

    kept = client.put("/api/settings", json={"deepseek_api_key": ""}).json()
    assert kept["deepseek_api_key_set"] is True

    toggled = client.put("/api/settings", json={
        "commentary_enabled": False,
        "commentary_voice": False,
        "show_best_move_arrow": False,
    }).json()
    assert toggled["commentary_enabled"] is False
    assert toggled["commentary_voice"] is False
    assert toggled["show_best_move_arrow"] is False

    cleared = client.put("/api/settings", json={"deepseek_api_key_clear": True}).json()
    assert cleared["deepseek_api_key_set"] is False

    invalid_arrow = client.put("/api/settings", json={"show_best_move_arrow": "yes"})
    assert invalid_arrow.status_code == 400


def test_commentary_local_fallback_without_key(client):
    response = client.post("/api/coach/commentary", json=_commentary_payload())
    assert response.status_code == 200
    data = response.json()
    assert data["san"] == "e4"
    assert data["ply"] == 0
    assert data["source"] == "local"
    assert data["warning"] == "deepseek_key_missing"
    assert data["strength"] and data["prospects"] and data["key_idea"]
    assert data["cached"] is False

    english = client.post("/api/coach/commentary", json=_commentary_payload(language="en")).json()
    assert english["source"] == "local"
    assert english["strength"] and english["prospects"] and english["key_idea"]

    illegal = client.post("/api/coach/commentary", json=_commentary_payload(uci="e2e5", quality=None))
    assert illegal.status_code == 400


def test_commentary_deepseek_response_and_cache(client, monkeypatch):
    client.put("/api/settings", json={"deepseek_api_key": "sk-test"})
    calls = {"count": 0}

    def fake_call(messages, max_tokens=400, api_key=None):
        calls["count"] += 1
        return json.dumps({
            "strength": "Сильный ход.",
            "prospects": "Белым удобно развиваться.",
            "key_idea": "Захват центра пешкой.",
        }, ensure_ascii=False)

    monkeypatch.setattr(coach, "_call_deepseek", fake_call)

    first = client.post("/api/coach/commentary", json=_commentary_payload()).json()
    assert first["source"] == "deepseek"
    assert first["cached"] is False
    assert first["warning"] is None
    assert first["strength"] == "Сильный ход."
    assert first["prospects"] == "Белым удобно развиваться."
    assert first["key_idea"] == "Захват центра пешкой."

    second = client.post("/api/coach/commentary", json=_commentary_payload()).json()
    assert second["cached"] is True
    assert second["source"] == "deepseek"
    assert calls["count"] == 1

    other_language = client.post("/api/coach/commentary", json=_commentary_payload(language="en")).json()
    assert other_language["cached"] is False
    assert calls["count"] == 2


def test_commentary_bad_deepseek_response_falls_back(client, monkeypatch):
    client.put("/api/settings", json={"deepseek_api_key": "sk-test"})
    monkeypatch.setattr(coach, "_call_deepseek", lambda *args, **kwargs: "not json at all")

    data = client.post("/api/coach/commentary", json=_commentary_payload()).json()
    assert data["source"] == "local"
    assert data["warning"] == "deepseek_bad_response"
    assert data["strength"] and data["prospects"] and data["key_idea"]


def test_coach_test_endpoint(client, monkeypatch):
    missing = client.post("/api/coach/test").json()
    assert missing["ok"] is False
    assert missing["code"] == "deepseek_key_missing"

    seen = {}

    def fake_call(messages, max_tokens=400, api_key=None):
        seen["api_key"] = api_key
        return '{"ok": true}'

    monkeypatch.setattr(coach, "_call_deepseek", fake_call)
    ok = client.post("/api/coach/test", json={"api_key": "sk-override"}).json()
    assert ok["ok"] is True
    assert seen["api_key"] == "sk-override"

    def failing_call(*args, **kwargs):
        raise ServiceError("DeepSeek вернул ошибку 401", 502, "deepseek_error")

    monkeypatch.setattr(coach, "_call_deepseek", failing_call)
    failed = client.post("/api/coach/test", json={"api_key": "sk-override"}).json()
    assert failed["ok"] is False
    assert failed["code"] == "deepseek_error"


def test_tts_proxy_endpoints(client, monkeypatch):
    seen = {}

    def fake_synthesize(text, language="ru", voice=None):
        seen.update({"text": text, "language": language, "voice": voice})
        return b"ID3-fake-mp3"

    monkeypatch.setattr(tts, "synthesize", fake_synthesize)
    response = client.post("/api/tts/speak", json={"text": "Отличный ход", "language": "ru"})
    assert response.status_code == 200
    assert response.content == b"ID3-fake-mp3"
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert seen == {"text": "Отличный ход", "language": "ru", "voice": None}

    assert client.post("/api/tts/speak", json={"text": "", "language": "ru"}).status_code == 422

    monkeypatch.setattr(
        tts,
        "status",
        lambda: {"available": True, "url": "http://127.0.0.1:8010", "service": "chess-tts", "engine": "edge-tts", "error": None},
    )
    status = client.get("/api/tts/status").json()
    assert status["available"] is True
    assert status["engine"] == "edge-tts"

    def failing_synthesize(*args, **kwargs):
        raise ServiceError("Сервис озвучки недоступен", 503, "tts_unavailable")

    monkeypatch.setattr(tts, "synthesize", failing_synthesize)
    failed = client.post("/api/tts/speak", json={"text": "Привет", "language": "ru"})
    assert failed.status_code == 503
    assert failed.json()["code"] == "tts_unavailable"


def test_tts_microservice_health_and_cache(tmp_path, monkeypatch):
    edge_tts = pytest.importorskip("edge_tts")
    import tts_service.app as tts_app

    monkeypatch.setenv("TTS_CACHE_DIR", str(tmp_path / "cache"))
    calls = {"count": 0, "kwargs": None}

    class FakeCommunicate:
        def __init__(self, text, voice, **kwargs):
            self.text = text
            self.voice = voice
            self.kwargs = kwargs
            calls["kwargs"] = kwargs

        async def save(self, path):
            calls["count"] += 1
            with open(path, "wb") as handle:
                handle.write(b"ID3-" + self.voice.encode("utf-8"))

    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)

    with TestClient(tts_app.app) as tts_client:
        health = tts_client.get("/health").json()
        assert health["status"] == "ok"
        assert health["engine"] == "edge-tts"

        first = tts_client.post("/synthesize", json={"text": "Привет", "language": "ru"})
        assert first.status_code == 200
        assert first.headers["content-type"].startswith("audio/mpeg")
        assert first.headers["x-tts-cache"] == "miss"
        assert first.content.startswith(b"ID3-")
        assert calls["kwargs"]["connect_timeout"] == 4
        assert calls["kwargs"]["receive_timeout"] == 7
        assert calls["kwargs"]["max_retries"] == 0
        assert calls["kwargs"]["rate"] == "+35%"

        second = tts_client.post("/synthesize", json={"text": "Привет", "language": "ru"})
        assert second.headers["x-tts-cache"] == "hit"
        assert second.content == first.content
        assert calls["count"] == 1

        english = tts_client.post("/synthesize", json={"text": "Hello", "language": "en"})
        assert english.status_code == 200
        assert b"Guy" in english.content

        bad_voice = tts_client.post("/synthesize", json={"text": "Hi", "language": "en", "voice": "bad voice!"})
        assert bad_voice.status_code == 400

        bad_rate = tts_client.post("/synthesize", json={"text": "Hi", "language": "en", "rate": "fast"})
        assert bad_rate.status_code == 400

        monkeypatch.setenv("TTS_RATE", "+50%")
        custom_rate = tts_client.post("/synthesize", json={"text": "Fast", "language": "en"})
        assert custom_rate.status_code == 200
        assert calls["kwargs"]["rate"] == "+50%"


def test_tts_microservice_falls_back_to_next_voice(tmp_path, monkeypatch):
    edge_tts = pytest.importorskip("edge_tts")
    import tts_service.app as tts_app

    monkeypatch.setenv("TTS_CACHE_DIR", str(tmp_path / "cache_fallback"))
    attempts: list[str] = []

    class FailingFirstVoice:
        def __init__(self, text, voice, **kwargs):
            self.voice = voice

        async def save(self, path):
            attempts.append(self.voice)
            if self.voice == "ru-RU-DmitryNeural":
                raise ConnectionError("voice stalled")
            with open(path, "wb") as handle:
                handle.write(b"ID3-fallback")

    monkeypatch.setattr(edge_tts, "Communicate", FailingFirstVoice)

    with TestClient(tts_app.app) as tts_client:
        response = tts_client.post("/synthesize", json={"text": "Резервный голос", "language": "ru"})
        assert response.status_code == 200
        assert response.headers["x-tts-voice"] == "ru-RU-SvetlanaNeural"
        assert response.content == b"ID3-fallback"
        assert attempts == ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"]


def test_tts_microservice_all_voices_fail_returns_503(tmp_path, monkeypatch):
    edge_tts = pytest.importorskip("edge_tts")
    import tts_service.app as tts_app

    monkeypatch.setenv("TTS_CACHE_DIR", str(tmp_path / "cache_fail"))
    monkeypatch.setenv("TTS_SYNTH_TIMEOUT_SECONDS", "1")

    class AlwaysFailing:
        def __init__(self, text, voice, **kwargs):
            self.voice = voice

        async def save(self, path):
            raise RuntimeError(f"failed {self.voice}")

    monkeypatch.setattr(edge_tts, "Communicate", AlwaysFailing)

    with TestClient(tts_app.app) as tts_client:
        response = tts_client.post("/synthesize", json={"text": "Нет голоса", "language": "ru"})
        assert response.status_code == 503
        detail = response.json()["detail"]
        assert "ru-RU-DmitryNeural" in detail
        assert "ru-RU-SvetlanaNeural" in detail


def test_tts_proxy_timeout_has_clear_error(monkeypatch):
    monkeypatch.setenv("TTS_TIMEOUT_SECONDS", "45")
    timeout = tts._timeout()
    assert timeout.read == 45.0
    assert timeout.connect == 3.0

    def fake_post(*args, **kwargs):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(tts.httpx, "post", fake_post)
    with pytest.raises(ServiceError) as exc_info:
        tts.synthesize("Привет", language="ru")
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "tts_timeout"
    assert "не ответил вовремя" in exc_info.value.message
