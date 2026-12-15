"""Compose a short, soft Indian-style instrumental for each post: a tanpura drone
and a sitar, santoor or harp melody in a raga, with optional soft tabla. The
strings are physically modelled (Karplus-Strong), so they sound plucked rather
than electronic. Every post gets a different piece: the event id picks
the raga, key, tempo, instrument and melody. The music is generated here, so it
is original and free of copyright claims."""
import hashlib
import wave
from pathlib import Path

import numpy as np

SR = 44100

RAGAS = {  # semitones above Sa
    "yaman": [0, 2, 4, 6, 7, 9, 11],
    "bhupali": [0, 2, 4, 7, 9],
    "desh": [0, 2, 4, 5, 7, 9, 10],
    "kafi": [0, 2, 3, 5, 7, 9, 10],
    "durga": [0, 2, 5, 7, 9],
    "bhairavi": [0, 1, 3, 5, 7, 8, 10],
    "khamaj": [0, 2, 4, 5, 7, 9, 10],
}

# Mood by category: (ragas, instruments, tempo range in bpm, tabla chance)
MOODS = {
    "temple": (["yaman", "bhupali", "bhairavi", "durga"], ["santoor", "harp"], (58, 72), 0.0),
    "indian_music": (["desh", "kafi", "yaman", "khamaj"], ["sitar", "santoor", "harp"], (72, 92), 0.8),
    "festival": (["desh", "khamaj", "durga", "bhupali"], ["santoor", "sitar"], (80, 98), 0.9),
    "comedy": (["bhupali", "durga", "khamaj"], ["santoor", "sitar"], (88, 104), 0.8),
    "cricket": (["desh", "durga", "khamaj"], ["sitar", "santoor"], (92, 108), 1.0),
    "afl": (["desh", "durga", "khamaj"], ["sitar", "santoor"], (92, 108), 1.0),
    "welcome": (["yaman", "desh", "bhupali"], ["santoor", "harp"], (70, 84), 0.5),
    "other": (["yaman", "bhupali", "desh", "kafi", "khamaj"], ["santoor", "sitar", "harp"], (68, 92), 0.6),
}


def _t(seconds):
    return np.arange(int(seconds * SR)) / SR


def _env(n, attack, release_from=None, release=0.05):
    """Linear attack, optional release, as an array of length n."""
    e = np.ones(n)
    a = max(1, int(attack * SR))
    e[:a] = np.linspace(0, 1, a)
    if release_from is not None:
        start = int(release_from * SR)
        r = max(1, int(release * SR))
        if start < n:
            end = min(n, start + r)
            e[start:end] *= np.linspace(1, 0, end - start)
            e[end:] = 0
    return e


def _place(buf, sound, at):
    i = int(at * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sound))
    buf[i:j] += sound[: j - i]


def _string(f, dur, g=0.996, bright=1.0, rng=None, os_=2):
    """Karplus-Strong plucked string: a burst of noise circulating in a delay line
    with gentle damping. Sounds like a real plucked string, not a tone.
    Runs at 2x the sample rate for better tuning, then averages back down."""
    rng = rng or np.random.default_rng(0)
    sr = SR * os_
    n_len = int(dur * sr)
    period = sr / f
    N = max(2, int(period))
    frac = period - N                       # fractional part, via a 1st-order allpass-ish blend
    out = np.zeros(n_len + N + 2)
    burst = rng.uniform(-1, 1, N + 1)
    if bright < 1:                           # softer excitation = mellower tone
        k = max(1, int((1 - bright) * 12))
        burst = np.convolve(burst, np.ones(k) / k, mode="same")
    burst -= burst.mean()
    out[: N + 1] = burst
    a = 0.5 * (1 - frac)
    b = 0.5 * (1 + frac) if frac else 0.5
    # y[n] = g * (a*y[n-N] + b*y[n-N-1]) computed one period at a time (vectorised)
    start = N + 1
    while start < len(out):
        end = min(len(out), start + N)
        out[start:end] = g * (b * out[start - N:end - N] + a * out[start - N - 1:end - N - 1])
        start = end
    y = out[N + 1: N + 1 + n_len]
    y = y[: len(y) // os_ * os_].reshape(-1, os_).mean(axis=1)
    return y * _env(len(y), 0.002)


def _buzz(y, amount):
    """Soft saturation: the 'jawari' buzz of sitar and tanpura bridges."""
    peak = np.max(np.abs(y)) or 1
    return np.tanh(amount * y / peak) / np.tanh(amount) * peak


def _tanpura_pluck(f, rng, dur=5.0):
    """Long, buzzy drone string."""
    y = _string(f, dur, g=0.9992, bright=0.3, rng=rng)
    return _buzz(y, 1.25)


def _sitar(f, dur, rng):
    y = _string(f, dur + 1.6, g=0.9985, bright=0.6, rng=rng)
    y = _buzz(y, 1.8)
    ring = 0.18 * _string(f * 2, dur + 1.2, g=0.998, bright=0.5, rng=rng)  # sympathetic ring
    y[: len(ring)] += ring
    return y


def _santoor(f, dur, rng):
    """Hammered pair of strings, slightly detuned, for that shimmering santoor sound."""
    a = _string(f, dur + 1.4, g=0.9975, bright=0.45, rng=rng)
    b = _string(f * 1.0035, dur + 1.4, g=0.9975, bright=0.45, rng=rng)
    n = min(len(a), len(b))
    return a[:n] + 0.8 * b[:n]


def _harp(f, dur, rng):
    """Soft swarmandal / harp pluck."""
    return _string(f, dur + 1.8, g=0.999, bright=0.35, rng=rng)


def _tabla(kind, rng):
    """Soft tabla-like strokes: 'dha' (low + high), 'ge' (low), 'na' (high ring)."""
    t = _t(0.6)
    out = np.zeros_like(t)
    if kind in ("dha", "ge"):
        f = 95 * (1 + 0.45 * np.exp(-t / 0.05))  # bayan pitch glide
        out += np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.22)
    if kind in ("dha", "na", "tin"):
        f0 = 420 if kind != "tin" else 520
        ring = sum(np.sin(2 * np.pi * f0 * m * t) / m for m in (1, 2.02, 3.01))
        out += 0.5 * ring * np.exp(-t / (0.12 if kind != "tin" else 0.2))
        click = rng.standard_normal(len(t)) * np.exp(-t / 0.004)
        out += 0.15 * click
    return out * _env(len(t), 0.002)


def _reverb(x, rng, seconds=2.2, decay=0.75):
    """Soft room: convolve with a decaying, darkened noise burst (FFT)."""
    n = int(seconds * SR)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / (decay * SR))
    ir = np.convolve(ir, np.ones(30) / 30, mode="same")
    ir /= np.sqrt(np.sum(ir ** 2))
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return y


def _lowpass(x, cutoff):
    """Gentle low-pass in the frequency domain."""
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    spec *= 1 / np.sqrt(1 + (freqs / cutoff) ** 4)
    return np.fft.irfft(spec, len(x))


def compose(key: str, category: str, seconds: float, out_wav: Path) -> dict:
    """Write a stereo WAV of `seconds` length. Returns what was chosen."""
    seed = int(hashlib.sha256(key.encode()).hexdigest()[:12], 16)
    rng = np.random.default_rng(seed)
    ragas, instruments, (lo, hi), tabla_chance = MOODS.get(category, MOODS["other"])
    raga = ragas[rng.integers(len(ragas))]
    inst = instruments[rng.integers(len(instruments))]
    bpm = int(rng.integers(lo, hi + 1))
    sa = 130.81 * 2 ** (rng.integers(0, 6) / 12)  # Sa between C3 and F3
    beat = 60 / bpm
    use_tabla = rng.random() < tabla_chance

    total = seconds + 1.0
    n = int(total * SR)
    drone = np.zeros(n)
    melody = np.zeros(n)
    perc = np.zeros(n)

    # Tanpura cycle: Pa, Sa', Sa', Sa (Ma instead of Pa for ragas without Pa)
    first = sa * (2 ** (5 / 12) if 7 not in RAGAS[raga] else 2 ** (7 / 12)) / 2
    cycle = [first, sa, sa, sa / 2]
    step = 1.15 + rng.random() * 0.3
    t0, i = 0.0, 0
    while t0 < total:
        _place(drone, _tanpura_pluck(cycle[i % 4], rng), t0)
        t0 += step
        i += 1

    # Melody: phrases that wander through the raga and come home to Sa or Pa
    scale = RAGAS[raga]
    notes = [sa * 2 ** ((s + 12 * o) / 12) for o in (1, 2) for s in scale] + [sa * 4]
    home = [i for i, f in enumerate(notes) if abs(np.log2(f / (sa * 2))) < 1e-6
            or abs(np.log2(f / (sa * 2 * 2 ** (7 / 12)))) < 1e-6] or [0]
    idx = len(scale) // 2
    at = 0.8 + rng.random() * 0.6
    while at < seconds - 1.2:
        length = int(rng.integers(4, 8))
        for k in range(length):
            if k == length - 1:
                idx = home[int(rng.integers(len(home)))]
            else:
                idx = int(np.clip(idx + rng.choice([-2, -1, -1, 1, 1, 2]), 0, len(notes) - 1))
            dur = beat * float(rng.choice([0.5, 0.5, 1, 1, 1.5]))
            if k == length - 1:
                dur = beat * 2
            f = notes[idx]
            if inst == "sitar":
                sound = _sitar(f, dur, rng)
            elif inst == "santoor":
                sound = _santoor(f, dur, rng)
                if rng.random() < 0.25:      # santoor tremolo: a quick repeated strike
                    _place(melody, 0.45 * _santoor(f, dur, rng), at + beat / 4)
            else:
                sound = _harp(f, dur, rng)
            _place(melody, sound, at)
            at += dur
        at += beat * float(rng.choice([1, 1.5, 2]))

    # Soft keherwa-style tabla: dha ge na ti | na ka dhi na
    if use_tabla:
        pattern = ["dha", "ge", "na", "tin", "na", "ge", "dha", "na"]
        b, j = 0.0, 0
        while b < seconds:
            _place(perc, _tabla(pattern[j % 8], rng) * (1.0 if j % 4 == 0 else 0.7), b)
            b += beat / 2
            j += 1

    def norm(x):
        peak = np.max(np.abs(x)) or 1
        return x / peak

    dry = (0.20 * norm(drone) + 0.66 * norm(melody)
           + (0.16 * norm(perc) if use_tabla else 0))
    dry = _lowpass(dry, 4200)
    left = dry + 0.45 * _reverb(dry, rng)
    right = dry + 0.45 * _reverb(dry, rng)
    stereo = np.stack([left, right], axis=1)[: int(seconds * SR)]

    # Fade in/out, then gentle level: peaks at -3 dB, soft-limited
    fade = np.ones(len(stereo))
    fi, fo = int(0.8 * SR), int(1.8 * SR)
    fade[:fi] = np.linspace(0, 1, fi)
    fade[-fo:] = np.linspace(1, 0, fo)
    stereo *= fade[:, None]
    stereo /= np.max(np.abs(stereo)) or 1
    stereo = np.tanh(stereo * 1.2) / np.tanh(1.2) * 0.7

    pcm = (stereo * 32767).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return {"raga": raga, "instrument": inst, "bpm": bpm, "tabla": use_tabla}
