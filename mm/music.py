"""Compose a short, soft Indian-style instrumental for each post: a tanpura drone,
a gentle pad, and a bansuri (flute), santoor or sitar-like melody in a raga,
with optional soft tabla. Every post gets a different piece: the event id picks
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
    "temple": (["yaman", "bhupali", "bhairavi", "durga"], ["flute", "santoor"], (58, 72), 0.0),
    "indian_music": (["desh", "kafi", "yaman", "khamaj"], ["sitar", "santoor", "flute"], (72, 92), 0.8),
    "festival": (["desh", "khamaj", "durga", "bhupali"], ["santoor", "sitar"], (80, 98), 0.9),
    "comedy": (["bhupali", "durga", "khamaj"], ["santoor", "sitar"], (88, 104), 0.8),
    "cricket": (["desh", "durga", "khamaj"], ["sitar", "santoor"], (92, 108), 1.0),
    "afl": (["desh", "durga", "khamaj"], ["sitar", "santoor"], (92, 108), 1.0),
    "welcome": (["yaman", "desh", "bhupali"], ["flute", "santoor"], (70, 84), 0.5),
    "other": (["yaman", "bhupali", "desh", "kafi", "khamaj"], ["flute", "santoor", "sitar"], (68, 92), 0.6),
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


def _tanpura_pluck(f, dur=4.5):
    """Rich, buzzy drone pluck: upper harmonics bloom late (the 'jawari' shimmer)."""
    t = _t(dur)
    s = np.zeros_like(t)
    for k in range(1, 16):
        if f * k > 6000:
            break
        bloom = 0.02 + 0.06 * k          # higher partials swell in later
        decay = 3.2 / (1 + 0.12 * k)
        env = (1 - np.exp(-t / bloom)) * np.exp(-t / decay)
        s += (1 / k ** 0.8) * env * np.sin(2 * np.pi * f * k * t + k)
    return s * _env(len(t), 0.004)


def _pluck(f, dur, bright=1.0, decay=1.2, detune=0.0, bend=0.0):
    """Struck or plucked string (santoor, sitar). bend = start a little sharp and slide."""
    t = _t(dur + decay * 1.5)
    freq = f * (1 + bend * np.exp(-t / 0.08))
    phase = 2 * np.pi * np.cumsum(freq) / SR
    s = np.zeros_like(t)
    for k in range(1, 10):
        amp = (bright ** (k - 1)) / k
        d = decay / (1 + 0.35 * (k - 1))
        s += amp * np.exp(-t / d) * np.sin(k * phase)
        if detune:
            s += 0.6 * amp * np.exp(-t / d) * np.sin(k * phase * (1 + detune))
    return s * _env(len(t), 0.003)


def _flute(f, dur, rng):
    """Breathy bansuri tone with gentle vibrato and soft attack."""
    t = _t(dur + 0.25)
    vib = 1 + 0.006 * np.sin(2 * np.pi * 5.2 * t) * np.clip(t / 0.4, 0, 1)
    phase = 2 * np.pi * np.cumsum(f * vib) / SR
    s = np.sin(phase) + 0.18 * np.sin(2 * phase) + 0.06 * np.sin(3 * phase)
    noise = rng.standard_normal(len(t))
    noise = np.convolve(noise, np.ones(24) / 24, mode="same")  # soften the breath
    s = s + 0.05 * noise
    return s * _env(len(t), 0.09, release_from=dur, release=0.22)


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
    pad = np.zeros(n)

    # Tanpura cycle: Pa, Sa', Sa', Sa (Ma instead of Pa for ragas without Pa)
    first = sa * (2 ** (5 / 12) if 7 not in RAGAS[raga] else 2 ** (7 / 12)) / 2
    cycle = [first, sa, sa, sa / 2]
    step = 1.15 + rng.random() * 0.3
    t0, i = 0.0, 0
    while t0 < total:
        _place(drone, _tanpura_pluck(cycle[i % 4]), t0)
        t0 += step
        i += 1

    # Pad: Sa and Pa (or Ma), slow swell
    t = _t(total)
    fifth = sa * (2 ** (7 / 12) if 7 in RAGAS[raga] else 2 ** (5 / 12))
    for f, a in ((sa, 1.0), (fifth, 0.6), (sa * 2, 0.35)):
        pad += a * (np.sin(2 * np.pi * f * t) + 0.2 * np.sin(4 * np.pi * f * t))
    pad *= np.clip(t / 2.5, 0, 1)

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
            dur = beat * float(rng.choice([0.5, 1, 1, 1.5, 2] if inst == "flute" else [0.5, 0.5, 1, 1]))
            if k == length - 1:
                dur = beat * 2
            f = notes[idx]
            if inst == "flute":
                sound = _flute(f, dur * 0.95, rng)
            elif inst == "santoor":
                sound = _pluck(f, dur, bright=0.55, decay=0.9, detune=0.0025)
            else:  # sitar-like: brighter, with a little slide into the note
                sound = _pluck(f, dur, bright=0.7, decay=1.1, bend=0.02 * rng.random())
            _place(melody, sound, at)
            if inst == "santoor" and rng.random() < 0.3:  # santoor tremolo echo
                _place(melody, 0.5 * _pluck(f, dur, bright=0.5, decay=0.6), at + beat / 4)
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

    dry = (0.32 * norm(drone) + 0.10 * norm(pad) + 0.55 * norm(melody)
           + (0.22 * norm(perc) if use_tabla else 0))
    dry = _lowpass(dry, 7000)
    left = dry + 0.35 * _reverb(dry, rng)
    right = dry + 0.35 * _reverb(dry, rng)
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
