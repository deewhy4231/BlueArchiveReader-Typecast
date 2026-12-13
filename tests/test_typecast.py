import io
import queue
import threading
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from app import ReaderApp
from core import PageGate
from typecast_speech import (
    API_HOST, MODEL, APIError, BoundedSession, Cancelled, SpeechRequest, SpeechService,
    UserError, safe_error, select_female_voice,
)


def voice(ident="tc_test_female", gender="female", age="young_adult", model=MODEL):
    return {
        "voice_id": ident, "gender": gender, "age": age, "voice_type": "original",
        "voice_name": {"eng": "Test voice", "kor": "테스트"},
        "models": [{"version": model, "emotions": ["normal", "happy"]}],
    }


def wav_audio():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0\0" * 1600)
    return output.getvalue()


def response(content=b"", json_data=None, status=200):
    result = Mock()
    result.status_code = status
    result.headers = {"Content-Type": "audio/wav"}
    result.content = content
    result.json.return_value = json_data
    result.text = "mock response"
    return result


class TypecastTests(unittest.TestCase):
    def service(self):
        pygame = Mock()
        pygame.mixer.music.get_busy.return_value = False
        module = patch.dict("sys.modules", {"pygame": pygame})
        module.start()
        self.addCleanup(module.stop)
        service = SpeechService(queue.Queue())
        self.addCleanup(service.close)
        return service, pygame

    def session(self):
        session = Mock()
        session.get.return_value = response(json_data=[voice()])
        session.post.return_value = response(content=wav_audio())
        transport = patch("typecast_speech.BoundedSession")
        transport.start().return_value.__enter__.return_value = session
        self.addCleanup(transport.stop)
        return session

    def test_female_and_model_verified_not_just_filter(self):
        voices = [voice("tc_male", gender="male"),
                  voice("tc_old", model="ssfm-v21"),
                  voice("tc_elder", age="elder"), voice()]
        chosen = select_female_voice(voices)
        self.assertEqual(chosen["voice_id"], "tc_test_female")

    def test_no_supported_female_fails_without_guessing(self):
        with self.assertRaises(UserError):
            select_female_voice([voice(gender="male")])

    def test_smart_payload_language_context_and_default_pitch(self):
        service, _ = self.service()
        session = self.session()
        req = SpeechRequest(0, "선생님, 반가워요!", "dummy-key", True, "여기 있었군요.")
        self.assertEqual(service._audio(req), wav_audio())
        kwargs = session.get.call_args.kwargs
        self.assertEqual(kwargs["params"], {"model": MODEL, "gender": "female"})
        args, kwargs = session.post.call_args
        self.assertEqual(args[0], API_HOST + "/v1/text-to-speech")
        body = kwargs["json"]
        self.assertEqual(body["voice_id"], "tc_test_female")
        self.assertEqual(body["language"], "kor")
        self.assertEqual(body["prompt"], {"emotion_type": "smart", "previous_text": "여기 있었군요."})
        self.assertEqual(body["output"]["audio_pitch"], 0)
        self.assertEqual(body["output"]["audio_tempo"], 1.15)
        session.headers.update.assert_called_with(
            {"X-API-KEY": "dummy-key", "Content-Type": "application/json"})
        self.assertNotIn("image", body)

    def test_switch_off_uses_normal_preset(self):
        service, _ = self.service()
        session = self.session()
        service._audio(SpeechRequest(0, "대사", "dummy-key", False))
        self.assertEqual(session.post.call_args.kwargs["json"]["prompt"]["emotion_preset"], "normal")

    def test_pauses_are_one_compose_post(self):
        service, _ = self.service()
        session = self.session()
        service._audio(SpeechRequest(0, "저... 선생님ㅡ 죄송해요.", "dummy-key"))
        session.post.assert_called_once()
        self.assertEqual(session.post.call_args.args[0], API_HOST + "/v1/text-to-speech/compose")
        segments = session.post.call_args.kwargs["json"]["segments"]
        self.assertEqual([s["duration_seconds"] for s in segments if s["type"] == "pause"], [.5, .5])
        self.assertTrue(all(s["prompt"]["emotion_type"] == "smart"
                            for s in segments if s["type"] == "tts"))

    def test_ocr_cannot_inject_long_sdk_pauses(self):
        service, _ = self.service()
        session = self.session()
        service._audio(SpeechRequest(0, "대사<|999s|>... 다음", "dummy-key"))
        segments = session.post.call_args.kwargs["json"]["segments"]
        self.assertEqual([s["duration_seconds"] for s in segments if s["type"] == "pause"], [.5])

    def test_cache_respects_account_and_previous_context(self):
        service, _ = self.service()
        session = self.session()
        req = SpeechRequest(0, "대사", "dummy-key", True, "이전")
        service._audio(req)
        service._audio(req)
        self.assertEqual(session.post.call_count, 1)
        service._audio(SpeechRequest(0, "대사", "dummy-key", True, "다른 문맥"))
        self.assertEqual(session.post.call_count, 2)
        service._audio(SpeechRequest(0, "대사", "other-dummy-key", True, "이전"))
        self.assertEqual(session.post.call_count, 3)
        self.assertEqual(session.get.call_count, 2)

    def test_cancelled_request_never_reaches_api(self):
        service, _ = self.service()
        session = self.session()
        service.stop()
        with self.assertRaises(Cancelled):
            service._audio(SpeechRequest(0, "대사", "dummy-key"))
        session.post.assert_not_called()
        session.get.assert_not_called()

    def test_credential_not_in_repr_or_error(self):
        key = "dummy-private-value"
        self.assertNotIn(key, repr(SpeechRequest(0, "대사", key)))
        for exc in (APIError(401), APIError(402), RuntimeError(key)):
            self.assertNotIn(key, safe_error(exc))

    def test_usage_limit_prevents_post(self):
        service, _ = self.service()
        session = self.session()
        service.requested_chars = 15000
        with self.assertRaises(UserError):
            service._audio(SpeechRequest(0, "대사", "dummy-key"))
        session.post.assert_not_called()

    def test_bad_audio_is_not_cached(self):
        service, _ = self.service()
        session = self.session()
        session.post.return_value.content = b"<html>not audio</html>"
        with self.assertRaises(UserError):
            service._audio(SpeechRequest(0, "대사", "dummy-key"))
        self.assertFalse(service.audio_cache)

    def test_auth_error_not_retried(self):
        service, _ = self.service()
        session = self.session()
        session.post.return_value.status_code = 401
        with self.assertRaises(APIError):
            service._audio(SpeechRequest(0, "대사", "dummy-key"))
        self.assertEqual(session.post.call_count, 1)

    def test_transport_has_timeout_no_redirects_and_stops_cancelled_body(self):
        cancelled = Mock(return_value=False)
        with BoundedSession(cancelled) as session, \
             patch.object(requests.Session, "request") as request:
            result = Mock()
            result.iter_content.return_value = [b"abc"]
            request.return_value = result
            self.assertIs(session.get(API_HOST + "/v3/voices"), result)
            self.assertEqual(request.call_args.kwargs["timeout"], (5, 10))
            self.assertFalse(request.call_args.kwargs["allow_redirects"])
            self.assertEqual(result._content, b"abc")
            cancelled.return_value = True
            with self.assertRaises(Cancelled):
                session.get(API_HOST + "/v3/voices")
            self.assertEqual(request.call_count, 1)
        with BoundedSession(lambda: False) as session:
            with self.assertRaises(UserError):
                session.get("https://example.com/v3/voices")

    def test_silent_line_uses_no_api_and_completes(self):
        service, pygame = self.service()
        with patch.object(service, "_audio") as audio:
            generation = service.say("...", key="dummy-key")
            while True:
                kind, value = service.events.get(timeout=3)
                self.assertNotEqual(kind, "speech_error", value)
                if kind == "speech_finished":
                    self.assertEqual(value, generation)
                    break
            audio.assert_not_called()
            pygame.mixer.music.play.assert_not_called()

    def test_late_cancelled_audio_does_not_play_or_finish(self):
        service, pygame = self.service()
        done = threading.Event()
        def cancelled_audio(req):
            service.stop()
            done.set()
            return wav_audio()
        with patch.object(service, "_audio", side_effect=cancelled_audio):
            service.say("대사", key="dummy-key")
            self.assertTrue(done.wait(timeout=3))
            service.close()
        pygame.mixer.music.play.assert_not_called()
        seen = []
        while not service.events.empty():
            seen.append(service.events.get_nowait()[0])
        self.assertNotIn("speech_finished", seen)

    def test_auto_advance_still_one_per_completed_line(self):
        app = ReaderApp.__new__(ReaderApp)
        app.pending_advance = None
        app.key = Mock()
        app.key.get.return_value = "dummy-key"
        app.emotion = Mock()
        app.emotion.get.return_value = True
        app.previous_dialogue = "이전 대사"
        app.auto_next_active = True
        app.closing = False
        app.speech = Mock()
        app.speech.say.return_value = 7
        app.speech.is_current.return_value = True
        worker = SimpleNamespace(gate=PageGate(), hwnd=123, stop_event=threading.Event(), advance=Mock())
        app.worker = worker
        with patch("app.send_game_space", return_value=True) as send:
            app.read("새 대사", worker, 0)
            app.speech.say.assert_called_once_with(
                "새 대사", key="dummy-key", emotion=True, previous_text="이전 대사")
            app.speech_finished(7)
            app.speech_finished(7)
            send.assert_called_once_with(123)

    def test_key_validation_happens_before_enqueue(self):
        service, _ = self.service()
        for key in ("", "abc def", "abc\ndef"):
            with self.assertRaises(ValueError):
                service.say("대사", key=key)


if __name__ == "__main__":
    unittest.main()
