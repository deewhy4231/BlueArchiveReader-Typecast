"""Small local PCM effects; no external services or new dependencies."""
from array import array
import io
import sys
import wave


def _write(params, pcm):
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams(params)
        wav.writeframes(pcm)
    return output.getvalue()


def join_wav(parts):
    """Join into ONE playback, so auto-advance happens only after all parts."""
    if len(parts) == 1:
        return parts[0]
    frames, params = [], None
    for part in parts:
        with wave.open(io.BytesIO(part), "rb") as wav:
            current = wav.getparams()
            if params is not None and current[:3] != params[:3]:
                raise ValueError("음성 조각의 오디오 형식이 다릅니다.")
            params = current
            frames.append(wav.readframes(wav.getnframes()))
    if params is None:
        raise ValueError("합성한 음성이 비어 있습니다.")
    return _write(params, b"".join(frames))


def rise_question(audio):
    """Give an isolated '네?' a gentle upward glide without repeating it.

    Variable-rate interpolation changes pitch and slightly changes duration.
    This isn't a formant-preserving vocoder or an emotion model.
    """
    with wave.open(io.BytesIO(audio), "rb") as wav:
        params = wav.getparams()
        if params.nchannels != 1 or params.sampwidth != 2:
            return audio  # Windows Heami emits mono 16-bit PCM.
        samples = array("h", wav.readframes(wav.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max((abs(s) for s in samples), default=0)
    if peak < 100:
        return audio
    # Ignore leading/trailing silence; base the glide on audible speech only.
    threshold = max(80, peak * .04)
    voiced = [i for i, s in enumerate(samples) if abs(s) >= threshold]
    start, end = voiced[0], voiced[-1]
    if end - start < params.framerate * .04:
        return audio
    output = array("h")
    position = 0.0
    while position < len(samples) - 1:
        index = int(position)
        fraction = position - index
        output.append(round(samples[index] * (1 - fraction) + samples[index + 1] * fraction))
        if start <= position <= end:
            t = (position - start) / (end - start)
            smooth = t * t * (3 - 2 * t)
            step = .92 + .20 * smooth  # Lower start -> higher ending.
        else:
            step = 1.0
        position += step
    if sys.byteorder != "little":
        output.byteswap()
    return _write(params, output.tobytes())
