import sys
from collections import deque
from pathlib import Path
from queue import Empty, Queue
from sqlite3 import Error as DatabaseError
from threading import Event, Thread

from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from pypdf.errors import PdfReadError

from .audio import listen
from .credentials import KeyringUnavailable
from .deepseek import (
    ANSWER_COMPLETE, ANSWER_LANGUAGES, DEFAULT_PROMPT, EFFORTS, PROVIDERS,
    build_messages, fetch_answer,
)
from .documents import read_pdf
from .response_format import render_markdown


class InterviewController(QObject):
    stateChanged = Signal()
    contentChanged = Signal()
    settingsChanged = Signal()

    def __init__(self, credential_store, preferences=None):
        super().__init__()
        self._credentials = credential_store
        self._api_key = ""
        self._updates = Queue()
        self._audio_stop = None
        self._audio_flush = None
        self._listen_language = ""
        self._pending_transcript = []
        self._listen_history = deque(maxlen=24)
        self._reply_stop = None
        self._preferences = preferences
        prompt = DEFAULT_PROMPT
        language = "auto"
        if preferences is not None:
            prompt = preferences.value("prompt", DEFAULT_PROMPT, type=str) or DEFAULT_PROMPT
            language = preferences.value("answerLanguage", "auto", type=str)
        self._settings = {
            "defaultPrompt": DEFAULT_PROMPT,
            "prompt": prompt,
            "language": language if language in ANSWER_LANGUAGES else "auto",
            "notes": "",
            "pdfName": "",
            "pdfStatus": "",
            "pdfBusy": False,
        }
        self._pdf_text = ""
        self._state = {
            "hasKey": False,
            "audioSupported": sys.platform == "win32",
            "provider": "",
            "providerName": "",
            "model": "",
            "effort": "",
            "validating": False,
            "modelError": "",
            "busy": "",
            "audioPhase": "idle",
            "audioStatus": "Escucha detenida.",
            "writingStatus": "",
            "listeningStatus": "",
            "spokenTopic": "",
        }
        self._content = {"writing": "", "listening": "", "transcript": "", "preview": ""}
        try:
            if saved := self._credentials.load():
                self._activate_model(*saved)
        except KeyringUnavailable as exc:
            self._state["modelError"] = str(exc)
        except (OSError, DatabaseError, ValueError, KeyError):
            self._state["modelError"] = "No se pudo leer la configuración local del modelo."
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._process_updates)
        self._timer.start(35)

    @Property("QVariantMap", notify=stateChanged)
    def state(self):
        return self._state.copy()

    @Slot(str, result="QVariantMap")
    def modelOptions(self, provider):
        if provider not in PROVIDERS:
            return {}
        models = PROVIDERS[provider][1]
        result = {"models": list(models), "model": models[0], "effort": "low", "savedKey": False}
        try:
            if saved := self._credentials.load(provider):
                _, model, effort, _ = saved
                result.update(model=model if model in models else models[0], effort=effort, savedKey=True)
        except KeyringUnavailable as exc:
            result["error"] = str(exc)
        except (OSError, DatabaseError, ValueError):
            pass
        return result

    @Slot(str, str, str, str)
    def validateModel(self, provider, model, effort, api_key):
        if (
            self._state["busy"] or self._state["validating"] or self._state["audioPhase"] != "idle"
            or provider not in PROVIDERS or model not in PROVIDERS[provider][1] or effort not in EFFORTS
        ):
            return
        self._api_key = ""
        self._state.update(
            hasKey=False, provider="", providerName="", model="", effort="", modelError="",
        )
        try:
            self._credentials.clear_selection()
            api_key = api_key.strip()
            if not api_key and (saved := self._credentials.load(provider)):
                api_key = saved[3]
        except KeyringUnavailable as exc:
            self._state["modelError"] = str(exc)
        except (OSError, DatabaseError, ValueError):
            self._state["modelError"] = "No se pudo acceder a las claves guardadas."
        else:
            self._state["validating"] = True
            Thread(
                target=self._validate_model, args=(provider, model, effort, api_key), daemon=True
            ).start()
        self.stateChanged.emit()

    def _validate_model(self, provider, model, effort, api_key):
        messages = [
            {"role": "system", "content": "Responde únicamente OK."},
            {"role": "user", "content": "Prueba de conexión."},
        ]

        def emit(kind, value):
            if kind == "done":
                self._emit("model_validation", (value, provider, model, effort, api_key))
            return True

        fetch_answer(api_key, messages, emit, provider, model, effort)

    def _activate_model(self, provider, model, effort, api_key):
        name, models = PROVIDERS[provider]
        if model not in models or effort not in EFFORTS or not api_key:
            raise ValueError("Configuración de modelo incompatible.")
        self._api_key = api_key
        self._state.update(hasKey=True, provider=provider, providerName=name, model=model, effort=effort)

    @Property("QVariantMap", notify=contentChanged)
    def content(self):
        return self._content.copy()

    @Slot(str, result=str)
    def formatAnswer(self, text):
        return render_markdown(text)

    @Slot(str)
    def copyAnswer(self, text):
        QGuiApplication.clipboard().setText(text)

    @Property("QVariantMap", notify=settingsChanged)
    def settings(self):
        return self._settings.copy()

    @Slot(str, str, str)
    def saveSettings(self, prompt, language, notes):
        if language not in ANSWER_LANGUAGES:
            return
        self._settings.update(prompt=prompt.strip() or DEFAULT_PROMPT, language=language, notes=notes.strip())
        if self._preferences is not None:
            self._preferences.setValue("prompt", self._settings["prompt"])
            self._preferences.setValue("answerLanguage", language)
        self.settingsChanged.emit()

    def _load_pdf(self, path):
        try:
            text, truncated = read_pdf(path)
        except (OSError, ValueError, PdfReadError) as exc:
            self._emit("pdf_error", str(exc))
        except Exception:
            self._emit("pdf_error", "No pude extraer el texto de este PDF.")
        else:
            status = "PDF adjunto (extracto de hasta 100 páginas y 24 000 caracteres)." if truncated else ""
            self._emit("pdf_loaded", (path.name, text, status))

    @Slot(QUrl)
    def attachPdf(self, url):
        if not url.isLocalFile() or self._settings["pdfBusy"]:
            return
        path = Path(url.toLocalFile())
        if path.suffix.lower() != ".pdf":
            self._settings["pdfStatus"] = "Selecciona un archivo PDF."
            self.settingsChanged.emit()
            return
        self._settings.update(pdfBusy=True, pdfStatus="Leyendo PDF…")
        self.settingsChanged.emit()
        Thread(target=self._load_pdf, args=(path,), daemon=True).start()

    @Slot()
    def removePdf(self):
        if self._settings["pdfBusy"]:
            return
        self._pdf_text = ""
        self._settings.update(pdfName="", pdfStatus="")
        self.settingsChanged.emit()

    def _emit(self, kind, value):
        self._updates.put((kind, value))

    def _respond(self, prompt, mode):
        self._state["busy"] = mode
        self._state[f"{mode}Status"] = "Generando respuesta…"
        self._content[mode] = ""
        language = self._settings["language"]
        if mode == "listening" and self._listen_language:
            language = self._listen_language
        messages = build_messages(
            prompt, self._settings["prompt"], language,
            self._settings["notes"], self._pdf_text,
            self._listen_history if mode == "listening" else (),
        )
        if mode == "listening":
            self._remember("user", prompt)
        stop = self._reply_stop = Event()

        def emit(kind, value):
            if stop.is_set():
                return False
            self._emit("reply", (stop, kind, value))
            return True

        Thread(
            target=fetch_answer,
            args=(
                self._api_key, messages, emit,
                self._state["provider"], self._state["model"], self._state["effort"],
            ),
            daemon=True,
        ).start()

    def _remember(self, role, text):
        # shortcut: recorta cada turno a 4000 caracteres, resumir si se necesita recuperar turnos más largos.
        self._listen_history.append({"role": role, "content": text[:4000]})

    @Slot(str)
    def submit(self, prompt):
        if not self._state["hasKey"] or self._state["busy"]:
            return
        prompt = prompt.strip()
        if prompt:
            self._respond(prompt, "writing")
            self.contentChanged.emit()
        else:
            self._state["writingStatus"] = "Escribe o pega una pregunta."
        self.stateChanged.emit()

    def _capture_audio(self, stop, flush, language):
        try:
            listen(stop, self._emit, language=language or None, flush=flush)
        except ImportError:
            self._emit("audio_done", "Instala las dependencias con uv sync.")
        except Exception as exc:
            self._emit("audio_done", f"No se pudo mantener la escucha: {exc}")
        else:
            self._emit("audio_done", "Escucha detenida.")

    @Slot(str)
    def toggleAudio(self, language):
        phase = self._state["audioPhase"]
        if not self._state["hasKey"] or phase in ("pausing", "stopping"):
            return
        if self._audio_stop is not None:
            self._audio_flush.set()
            self._audio_stop.set()
            self._state.update(audioPhase="pausing", audioStatus="Finalizando la transcripción…")
        else:
            self._audio_stop = Event()
            self._audio_flush = Event()
            self._listen_language = language if language in ("es", "en") else ""
            self._state.update(audioPhase="starting", audioStatus="Iniciando escucha…")
            Thread(
                target=self._capture_audio, args=(self._audio_stop, self._audio_flush, language), daemon=True
            ).start()
        self.stateChanged.emit()

    @Slot()
    def stopAudio(self):
        if self._audio_stop is not None:
            self._audio_flush.clear()
            self._audio_stop.set()
        if self._state["busy"] == "listening":
            self._reply_stop.set()
            self._reply_stop = None
            self._state["busy"] = ""
        self._listen_history.clear()
        self._pending_transcript.clear()
        self._content.update(listening="", transcript="", preview="")
        self._state.update(
            audioPhase="stopping" if self._audio_stop is not None else "idle",
            audioStatus="Sesión de escucha terminada.",
            listeningStatus="",
            spokenTopic="",
        )
        self.contentChanged.emit()
        self.stateChanged.emit()

    def _process_updates(self):
        state_changed = False
        content_changed = False
        settings_changed = False
        for _ in range(100):
            try:
                kind, value = self._updates.get_nowait()
            except Empty:
                break
            if kind == "model_validation":
                result, *config = value
                self._state["validating"] = False
                if result == ANSWER_COMPLETE:
                    try:
                        self._credentials.save(*config)
                        self._activate_model(*config)
                    except KeyringUnavailable as exc:
                        self._state["modelError"] = str(exc)
                    except (OSError, DatabaseError, ValueError):
                        self._state["modelError"] = "La prueba respondió, pero no se pudo guardar la clave cifrada."
                else:
                    self._state["modelError"] = result
                state_changed = True
            elif kind == "reply":
                stop, event, payload = value
                if stop is not self._reply_stop:
                    continue
                mode = self._state["busy"]
                if event == "text":
                    self._content[mode] += payload
                    content_changed = True
                elif event == "done":
                    if mode == "listening" and payload == ANSWER_COMPLETE:
                        self._remember("assistant", self._content[mode])
                    self._state.update({f"{mode}Status": payload, "busy": ""})
                    self._reply_stop = None
                    state_changed = True
            elif kind == "pdf_loaded":
                name, self._pdf_text, status = value
                self._settings.update(pdfName=name, pdfStatus=status, pdfBusy=False)
                settings_changed = True
            elif kind == "pdf_error":
                self._settings.update(pdfStatus=value, pdfBusy=False)
                settings_changed = True
            elif kind == "audio_done":
                self._audio_stop = None
                self._audio_flush = None
                phase = self._state["audioPhase"]
                if phase == "stopping":
                    self._state["audioPhase"] = "idle"
                else:
                    status = value
                    if phase == "pausing" and value == "Escucha detenida.":
                        status = "Escucha pausada. Se conserva el contexto."
                    self._state.update(audioPhase="paused", audioStatus=status)
                self._content["preview"] = ""
                content_changed = True
                state_changed = True
            elif kind == "transcript":
                if self._state["audioPhase"] in ("active", "pausing"):
                    self._content["preview"] = ""
                    if value:
                        separator = "\n\n" if self._content["transcript"] else ""
                        self._content["transcript"] += separator + value
                        self._pending_transcript.append(value)
                    content_changed = True
            elif self._audio_stop is not None and not self._audio_stop.is_set():
                if kind == "transcript_preview":
                    self._content["preview"] = value
                    content_changed = True
                else:
                    self._state["audioStatus"] = value
                    if kind == "audio_ready":
                        self._state["audioPhase"] = "active"
                    state_changed = True

        if (self._pending_transcript and self._state["audioPhase"] in ("active", "paused")
                and not self._state["busy"]):
            prompt = "\n\n".join(self._pending_transcript)
            self._pending_transcript.clear()
            self._state["spokenTopic"] = prompt
            self._respond(prompt, "listening")
            content_changed = state_changed = True
        if state_changed:
            self.stateChanged.emit()
        if content_changed:
            self.contentChanged.emit()
        if settings_changed:
            self.settingsChanged.emit()

    @Slot()
    def close(self):
        if self._audio_stop is not None:
            self._audio_flush.clear()
            self._audio_stop.set()
        if self._reply_stop is not None:
            self._reply_stop.set()
