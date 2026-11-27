import sys
import unittest
from array import array
from threading import Event
from unittest.mock import MagicMock, patch

from app.audio import PAUSE_BLOCKS, join_transcripts, listen, speech_updates


class SpeechClipsTest(unittest.TestCase):
    def test_silence_does_not_open_a_clip(self):
        self.assertEqual(list(speech_updates([b"quiet"] * 20, self.is_loud)), [])

    def test_pause_emits_the_clip_with_its_lead_in(self):
        blocks = [b"quiet"] * 5 + [b"voice"] + [None] * PAUSE_BLOCKS
        self.assertEqual(
            list(speech_updates(blocks, self.is_loud)),
            [("end", b"quiet" * 3 + b"voice", False)],
        )

    def test_short_pause_keeps_both_phrases_in_one_utterance(self):
        blocks = [b"voice"] + [None] * (PAUSE_BLOCKS - 1) + [b"voice"]
        self.assertEqual(
            list(speech_updates(blocks + [None] * PAUSE_BLOCKS, self.is_loud)),
            [("end", b"voice" * 2, False)],
        )

    def test_long_utterance_is_decoded_in_blocks_but_ends_only_once(self):
        blocks = [b"voice"] * 120 + [b"more"] * 114 + [None] * PAUSE_BLOCKS
        updates = list(speech_updates(blocks, self.is_loud))
        self.assertEqual(updates[0], ("preview", b"voice" * 24, False))
        self.assertEqual(
            [update for update in updates if update[0] != "preview"],
            [
                ("segment", b"voice" * 120, False),
                ("segment", b"voice" * 6 + b"more" * 114, True),
                ("end", b"", True),
            ],
        )

    def test_splits_at_a_short_pause_without_overlapping_when_possible(self):
        blocks = [b"voice"] * 99 + [b"quiet"] * 2 + [b"more"]
        updates = [update for update in speech_updates(blocks, self.is_loud) if update[0] != "preview"]
        self.assertEqual(updates, [
            ("segment", b"voice" * 99 + b"quiet" * 2, False),
            ("end", b"more", False),
        ])

    def test_does_not_repeat_words_from_overlapping_audio(self):
        self.assertEqual(
            join_transcripts("Usaría una caché.", "Una caché de tamaño fijo.", True),
            "Usaría una caché de tamaño fijo.",
        )
        self.assertEqual(
            join_transcripts("Nadie dijo no.", "No hace falta.", False),
            "Nadie dijo no. No hace falta.",
        )

    def test_pause_decodes_buffered_audio_shorter_than_the_first_preview(self):
        stop, flush = Event(), Event()
        pyaudio = MagicMock()
        device = pyaudio.PyAudio.return_value.__enter__.return_value
        device.get_default_wasapi_loopback.return_value = {
            "defaultSampleRate": 16000, "maxInputChannels": 1, "index": 0, "name": "Test",
        }
        stream = MagicMock()
        samples = array("h", [600] * 1600).tobytes()

        def open_stream(stream_callback, **kwargs):
            stream_callback(samples, 1600, None, 0)
            flush.set()
            stop.set()
            return stream

        device.open.side_effect = open_stream
        events = []
        with (patch.dict(sys.modules, {"pyaudiowpatch": pyaudio}),
              patch("app.audio.speech_model"),
              patch("app.audio.transcribe_clip", return_value="Última frase") as decode):
            listen(stop, lambda kind, value: events.append((kind, value)), language="es", flush=flush)
        self.assertEqual(decode.call_args.args[1:], (samples, 16000, 1, "es"))
        self.assertEqual(events[-1], ("transcript", "Última frase"))

    @staticmethod
    def is_loud(block):
        return block in (b"voice", b"more")
