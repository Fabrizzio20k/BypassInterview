import io
import wave
from array import array
from collections import deque
from functools import lru_cache
from queue import Empty, Full, Queue


PAUSE_BLOCKS = 20
OVERLAP_BLOCKS = 6


@lru_cache(maxsize=1)
def speech_model():
    from faster_whisper import WhisperModel

    return WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=4)


def speech_updates(blocks, is_loud):
    lead_in = deque(maxlen=3)
    message = []
    quiet_blocks = 0
    next_preview = 24
    speaking = False
    has_voice = False
    overlap = False
    for block in blocks:
        loud = block is not None and is_loud(block)
        if not speaking and not loud:
            if block is not None:
                lead_in.append(block)
            continue

        if not speaking:
            speaking = True
            message.extend(lead_in)
            lead_in.clear()
        if block is not None:
            message.append(block)
        has_voice = has_voice or loud
        quiet_blocks = 0 if loud else quiet_blocks + 1
        if quiet_blocks >= PAUSE_BLOCKS:
            yield "end", b"".join(message) if has_voice else b"", overlap
            message.clear()
            speaking = has_voice = overlap = False
            quiet_blocks = 0
            next_preview = 24
        elif len(message) >= 120 or (len(message) >= 100 and quiet_blocks >= 2):
            if has_voice:
                yield "segment", b"".join(message), overlap
            overlap = quiet_blocks < 2
            message = message[-OVERLAP_BLOCKS:] if overlap else []
            has_voice = False
            next_preview = 24
        elif loud and len(message) >= next_preview:
            yield "preview", b"".join(message), overlap
            next_preview += 24

    if speaking:
        yield "end", b"".join(message) if has_voice else b"", overlap


def join_transcripts(previous, current, overlap):
    if overlap and previous and current:
        # shortcut: quita palabras repetidas por el solapamiento, usar marcas de tiempo si divergen las versiones.
        punctuation = ".,:;!?¿¡…“”\"'"
        tail = [word.strip(punctuation).casefold() for word in previous.rsplit(maxsplit=6)[-6:]]
        words = current.split()
        head = [word.strip(punctuation).casefold() for word in words[:6]]
        for count in range(min(len(tail), len(head)), 0, -1):
            if all(head[:count]) and tail[-count:] == head[:count]:
                if count < len(words) and words[count - 1][-1] not in punctuation:
                    previous = previous.rstrip(".!?…")
                current = " ".join(words[count:])
                break
    return " ".join(filter(None, (previous, current)))


def listen(stop, emit, language=None, *, flush):
    import pyaudiowpatch as pa

    emit("audio_status", "Cargando el modelo de voz…")
    model = speech_model()
    if stop.is_set():
        return

    audio_blocks = Queue(maxsize=160)

    def capture(data, frame_count, time_info, status):
        if stop.is_set():
            return None, pa.paComplete
        try:
            audio_blocks.put_nowait(data)
        except Full:
            return None, pa.paAbort
        return None, pa.paContinue

    def blocks(stream):
        while not stop.is_set():
            try:
                yield audio_blocks.get(timeout=0.1)
            except Empty:
                if not stream.is_active() and not stop.is_set():
                    raise RuntimeError("Se interrumpió la captura de audio.")
                yield None
        if flush.is_set():
            if stream.is_active():
                stream.stop_stream()
            while flush.is_set():
                try:
                    yield audio_blocks.get_nowait()
                except Empty:
                    return

    def is_loud(block):
        samples = array("h", block)
        return sum(sample * sample for sample in samples) > len(samples) * 100 ** 2

    with pa.PyAudio() as audio:
        device = audio.get_default_wasapi_loopback()
        rate = int(device["defaultSampleRate"])
        channels = device["maxInputChannels"]
        with audio.open(
            format=pa.paInt16,
            channels=channels,
            rate=rate,
            frames_per_buffer=rate // 10,
            input=True,
            input_device_index=device["index"],
            stream_callback=capture,
        ) as stream:
            emit("audio_ready", f"Escuchando · {device['name']}")
            utterance = ""
            for kind, clip, overlap in speech_updates(blocks(stream), is_loud):
                if stop.is_set() and not flush.is_set():
                    return
                if kind == "preview" and (stop.is_set() or audio_blocks.qsize() > 15):
                    continue
                transcript = transcribe_clip(model, clip, rate, channels, language) if clip else ""
                if stop.is_set() and not flush.is_set():
                    return
                combined = join_transcripts(utterance, transcript, overlap)
                if kind == "preview":
                    emit("transcript_preview", combined)
                elif kind == "end":
                    emit("transcript", combined)
                    utterance = ""
                else:
                    utterance = combined
                    emit("transcript_preview", utterance)


def transcribe_clip(model, clip, rate, channels, language):
    wav_bytes = io.BytesIO()
    with wave.open(wav_bytes, "wb") as wav:
        wav.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(clip)
    wav_bytes.seek(0)
    segments, _ = model.transcribe(
        wav_bytes, language=language, beam_size=1, vad_filter=True, condition_on_previous_text=False
    )
    return " ".join(segment.text.strip() for segment in segments).strip()
