#!/usr/bin/env python3
"""Original synth-pad score for 'Astral Age' — slow detuned pad chords,
a soft shimmer of pentatonic pings and a low noise swell. All synthesized
from sine waves here; nothing sampled or borrowed. 44.1 kHz stereo WAV."""
import math
import random
import struct
import wave

SR = 44100
DUR = 45.0
N = int(SR * DUR)

# chord progression: Am9 - Fmaj7 - Cmaj7 - Em7, one chord per ~11.25 s
CHORDS = [
    [110.00, 130.81, 164.81, 196.00, 246.94],   # Am9
    [87.31, 110.00, 130.81, 164.81, 220.00],   # Fmaj7
    [130.81, 164.81, 196.00, 246.94, 293.66],  # Cmaj7
    [82.41, 98.00, 123.47, 146.83, 196.00],    # Em7
]
CHORD_LEN = DUR / len(CHORDS)
XFADE = 2.5


def note_wave(freq, n, t0, t1, amp=1.0):
    """A soft pad note: fundamental + detuned 2nd/3rd partials, slow env."""
    idx = range(n)
    out = [0.0] * n
    for mult, gain, det in ((1.0, 1.0, 0.0), (2.0, 0.45, 0.003), (3.01, 0.18, -0.004)):
        f = freq * mult * (1.0 + det)
        for i in idx:
            tt = i / SR
            out[i] += gain * math.sin(2 * math.pi * f * tt)
    # envelope: attack, sustain with slow LFO, release
    for i in idx:
        tt = i / SR
        env = 1.0
        if tt < 3.0:
            env = tt / 3.0
        if tt > (t1 - t0) - 3.0:
            env = max(0.0, ((t1 - t0) - tt) / 3.0)
        env *= 0.85 + 0.15 * math.sin(2 * math.pi * 0.09 * tt + freq)
        out[i] *= amp * env
    return out


def main():
    rng = random.Random(42)
    mix = [0.0] * N
    for ci, chord in enumerate(CHORDS):
        t0 = ci * CHORD_LEN - (XFADE if ci else 0)
        t1 = (ci + 1) * CHORD_LEN + (XFADE if ci < len(CHORDS) - 1 else 0)
        t0 = max(0.0, t0)
        t1 = min(DUR, t1)
        s0, s1 = int(t0 * SR), int(t1 * SR)
        for freq in chord:
            w = note_wave(freq, s1 - s0, t0, t1, amp=0.16)
            for i, v in enumerate(w):
                mix[s0 + i] += v

    # pentatonic sparkle pings (A C D E G, octaves 5-6)
    scale = [880.0, 1046.5, 1174.7, 1318.5, 1568.0, 1760.0, 2093.0]
    t = 1.5
    while t < DUR - 2:
        f = rng.choice(scale)
        dur = rng.uniform(1.2, 2.2)
        s0 = int(t * SR)
        ln = int(dur * SR)
        amp = rng.uniform(0.05, 0.10)
        for i in range(ln):
            if s0 + i >= N:
                break
            tt = i / SR
            env = math.exp(-2.2 * tt)
            mix[s0 + i] += amp * env * math.sin(2 * math.pi * f * tt)
            mix[s0 + i] += amp * 0.4 * env * math.sin(2 * math.pi * f * 2.005 * tt)
        t += rng.uniform(0.6, 1.4)

    # low noise swell, gently filtered by a moving average
    noise = [rng.uniform(-1, 1) for _ in range(N)]
    filt = [0.0] * N
    acc = 0.0
    for i, v in enumerate(noise):
        acc += 0.002 * (v - acc)
        filt[i] = acc
    for i in range(N):
        tt = i / SR
        swell = 0.10 + 0.10 * math.sin(2 * math.pi * tt / DUR)
        mix[i] += filt[i] * swell * 0.5

    peak = max(abs(v) for v in mix) or 1.0
    gain = 0.85 / peak
    frames = bytearray()
    for v in mix:
        s = max(-1.0, min(1.0, v * gain))
        iv = int(s * 32767)
        frames += struct.pack("<hh", iv, iv)  # stereo, same both sides
    with wave.open("audio.wav", "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(bytes(frames))
    print("wrote audio.wav", DUR, "s")


if __name__ == "__main__":
    main()
