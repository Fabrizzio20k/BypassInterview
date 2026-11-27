import json
import unittest
from threading import Event
from unittest.mock import Mock, patch

from PySide6.QtGui import QGuiApplication

from app.controller import InterviewController


def configured_store():
    store = Mock()
    store.load.return_value = ("deepseek", "deepseek-flash", "low", "sk-" + "a" * 32)
    return store


class InterviewControllerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QGuiApplication.instance() or QGuiApplication([])

    def test_written_answer_accumulates_fragments_and_releases_the_request(self):
        backend = InterviewController(configured_store())
        queued = Event()

        def fetch(key, messages, emit, provider, model, effort):
            emit("text", "Respuesta: ")
            emit("text", messages[-1]["content"])
            emit("done", "Respuesta completa.")
            queued.set()

        with patch("app.controller.fetch_answer", fetch):
            backend.submit("  Pregunta  ")
            self.assertTrue(queued.wait(2))
        self.assertEqual(backend.state["busy"], "writing")
        backend._process_updates()
        self.assertEqual(backend.content["writing"], "Respuesta: Pregunta")
        self.assertEqual(backend.state["busy"], "")
        self.assertEqual(backend.state["writingStatus"], "Respuesta completa.")

    def test_preview_does_not_submit_but_final_uses_the_current_context(self):
        backend = InterviewController(configured_store())
        backend.saveSettings("Explica el enfoque.", "es", "Puesto Python")
        with patch("app.controller.Thread"):
            backend.toggleAudio("en")
        backend._emit("audio_ready", "Escuchando")
        backend._emit("pdf_loaded", ("cv.pdf", "Proyectos con Django", ""))
        backend._emit("transcript_preview", "¿Cómo harías")
        with patch("app.controller.Thread") as thread:
            backend._process_updates()
            self.assertEqual(backend.content["preview"], "¿Cómo harías")
            thread.assert_not_called()
            backend._emit("transcript", "¿Cómo harías una API?")
            backend._process_updates()
        self.assertEqual(backend.content["preview"], "")
        self.assertEqual(backend.content["transcript"], "¿Cómo harías una API?")
        messages = thread.call_args.kwargs["args"][1]
        self.assertIn("Answer in English.", messages[0]["content"])
        self.assertIn("Explica el enfoque.", messages[0]["content"])
        self.assertIn("2 a 4 frases cortas", messages[0]["content"])
        context = json.loads(messages[1]["content"])
        self.assertEqual(context["pregunta"], "¿Cómo harías una API?")
        self.assertEqual(context["notas_de_referencia"], "Puesto Python")
        self.assertEqual(context["texto_pdf"], "Proyectos con Django")

    def test_pause_keeps_history_and_stop_discards_it_and_any_old_reply(self):
        backend = InterviewController(configured_store())
        backend.saveSettings("Explica con claridad.", "es", "Mantén estas notas.")
        with patch("app.controller.Thread") as thread:
            backend.toggleAudio("es")
            backend._emit("audio_ready", "Escuchando")
            backend._emit("transcript", "¿Cómo buscarías en un árbol?")
            backend._process_updates()
            first_reply = thread.call_args.kwargs["args"][2]
            first_reply("text", "Usaría búsqueda binaria.")
            first_reply("done", "Respuesta completa.")
            backend._process_updates()

            capture_stop = backend._audio_stop
            backend.toggleAudio("es")
            self.assertTrue(capture_stop.is_set())
            backend._emit("audio_done", "Escucha detenida.")
            backend._process_updates()
            self.assertEqual(backend.state["audioPhase"], "paused")
            self.assertEqual(backend.content["listening"], "Usaría búsqueda binaria.")
            self.assertIn("árbol", backend.content["transcript"])

            backend.toggleAudio("es")
            backend._emit("audio_ready", "Escuchando")
            backend._emit("transcript", "¿Y su complejidad?")
            backend._process_updates()
            _, messages, late_reply, *_ = thread.call_args.kwargs["args"]
            self.assertEqual(messages[1:3], [
                {"role": "user", "content": "¿Cómo buscarías en un árbol?"},
                {"role": "assistant", "content": "Usaría búsqueda binaria."},
            ])

            late_reply("text", "Fragmento pendiente")
            backend.stopAudio()
            self.assertFalse(late_reply("done", "Respuesta completa."))
            backend._emit("audio_done", "Escucha detenida.")
            backend._process_updates()
            self.assertEqual(backend.state["audioPhase"], "idle")
            self.assertEqual(backend.content["transcript"], "")
            self.assertEqual(backend.content["listening"], "")
            self.assertEqual(backend.settings["notes"], "Mantén estas notas.")

            backend.toggleAudio("es")
            backend._emit("audio_ready", "Escuchando")
            backend._emit("transcript", "Pregunta nueva")
            backend._process_updates()
            messages = thread.call_args.kwargs["args"][1]
            self.assertEqual([message["role"] for message in messages], ["system", "user"])
            self.assertEqual(json.loads(messages[-1]["content"])["pregunta"], "Pregunta nueva")

    def test_pause_sends_confirmed_and_buffered_speech_without_resuming(self):
        backend = InterviewController(configured_store())
        with patch("app.controller.Thread") as thread:
            backend.submit("Pregunta escrita")
            writing_reply = thread.call_args.kwargs["args"][2]
            backend.toggleAudio("en")
            backend._emit("audio_ready", "Escuchando")
            backend._emit("transcript", "First follow-up")
            backend._emit("transcript", "Second follow-up")
            backend._process_updates()
            backend.toggleAudio("en")
            self.assertTrue(backend._audio_flush.is_set())
            backend._emit("transcript", "The rest of the sentence.")
            backend._process_updates()
            self.assertEqual(backend.state["audioPhase"], "pausing")
            self.assertEqual(backend.state["busy"], "writing")
            backend._emit("audio_done", "Escucha detenida.")
            writing_reply("done", "Respuesta completa.")
            backend._process_updates()
            self.assertEqual(backend.state["audioPhase"], "paused")
            self.assertEqual(backend.state["busy"], "listening")
            messages = thread.call_args.kwargs["args"][1]
            self.assertEqual(
                messages[-1]["content"],
                "First follow-up\n\nSecond follow-up\n\nThe rest of the sentence.",
            )

    def test_model_activates_and_saves_only_after_successful_validation(self):
        store = Mock()
        store.load.return_value = None
        backend = InterviewController(store)
        self.assertFalse(backend.state["hasKey"])
        with patch("app.controller.Thread") as thread:
            backend.validateModel("claude", "claude-haiku-5-5", "low", "sk-ant-test")
            self.assertTrue(backend.state["validating"])
            self.assertFalse(backend.state["hasKey"])
            backend.submit("Pregunta")
            thread.assert_called_once()

            config = thread.call_args.kwargs["args"]
            backend._emit("model_validation", ("Revisa la clave de Claude.", *config))
            backend._process_updates()
            self.assertEqual(backend.state["model"], "")
            store.save.assert_not_called()

            backend.validateModel(*config)
            backend._emit("model_validation", ("Respuesta completa.", *config))
            backend._process_updates()
            self.assertEqual(backend.state["model"], "claude-haiku-5-5")
            store.save.assert_called_once_with(*config)
            backend.submit("Pregunta")
            args = thread.call_args.kwargs["args"]
            self.assertEqual((args[3], args[4], args[5], args[0]), config)
