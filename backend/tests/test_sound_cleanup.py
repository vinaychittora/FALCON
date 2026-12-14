# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import numpy as np

from app.media.sound_cleanup import clean, read_wav, spectrogram_png, write_wav

RATE = 16000


def owl_in_noise(seconds: float = 6.0) -> tuple[np.ndarray, np.ndarray]:
    t = np.arange(int(seconds * RATE)) / RATE
    rng = np.random.default_rng(7)
    hiss = rng.normal(0, 0.02, t.size)
    rumble = 0.05 * np.sin(2 * np.pi * 60 * t)
    hoot = np.where((t > 3) & (t < 3.6), 0.03 * np.sin(2 * np.pi * 450 * t), 0.0)  # a soft owl hoot
    return (hiss + rumble + hoot).astype(np.float32), hoot.astype(np.float32)


def band(samples: np.ndarray, low: float, high: float, start: float, end: float) -> float:
    piece = samples[int(start * RATE):int(end * RATE)]
    spectrum = np.abs(np.fft.rfft(piece))
    f = np.fft.rfftfreq(piece.size, 1 / RATE)
    return float(spectrum[(f >= low) & (f <= high)].sum())


def test_cleaning_keeps_the_owl_and_removes_rumble_and_hiss():
    noisy, _ = owl_in_noise()
    cleaned = clean(noisy, RATE)
    # The hoot stands out much more against the quiet part after cleaning.
    before = band(noisy, 400, 500, 3.1, 3.5) / band(noisy, 400, 500, 0.5, 0.9)
    after = band(cleaned, 400, 500, 3.1, 3.5) / band(cleaned, 400, 500, 0.5, 0.9)
    assert after > 1.2 * before  # gentle by design: noise down about 12 dB, no warble
    # 60 Hz rumble is cut; the level is raised at most +20 dB and never above -1 dBFS.
    assert band(cleaned, 50, 70, 0, 6) / band(cleaned, 400, 500, 3.1, 3.5) < band(noisy, 50, 70, 0, 6) / band(noisy, 400, 500, 3.1, 3.5) / 5
    assert float(np.max(np.abs(cleaned))) <= 10 ** (-1 / 20) + 1e-6


def test_the_noise_stays_smooth_no_musical_noise():
    rng = np.random.default_rng(3)
    hiss = rng.normal(0, 0.02, 6 * RATE).astype(np.float32)
    cleaned = clean(hiss, RATE)

    def flicker(x: np.ndarray) -> float:
        frames = np.lib.stride_tricks.sliding_window_view(x, 1024)[::256] * np.hanning(1024)
        level = 20 * np.log10(np.abs(np.fft.rfft(frames, axis=1))[:, 5:85] + 1e-9)
        return float(np.mean(np.std(level, axis=0)))

    # A hard gate makes isolated bins pop in and out ("watery" warble); the soft one
    # keeps the noise texture close to the original.
    assert flicker(cleaned) < flicker(hiss) + 1.0


def test_a_soft_call_is_never_taken_as_the_noise_sample():
    t = np.arange(6 * RATE) / RATE
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 0.01, t.size)
    loud = np.where((t > 1) & (t < 1.5), 0.3 * np.sin(2 * np.pi * 900 * t), 0.0)
    soft = np.where((t > 4) & (t < 4.8), 0.02 * np.sin(2 * np.pi * 450 * t), 0.0)
    cleaned = clean((noise + loud + soft).astype(np.float32), RATE)
    # The soft call survives: still well above the noise around it.
    assert band(cleaned, 430, 470, 4.1, 4.7) > 5 * band(cleaned, 430, 470, 2.6, 3.2)


def test_a_silenced_stretch_is_not_taken_as_the_noise_sample():
    # A clip with 2 s of exact zeros (a stretch silenced earlier): the noise profile
    # must come from the real sound, so the hiss is lowered, not only raised.
    noisy, _ = owl_in_noise()
    muted = noisy.copy()
    muted[int(1.0 * RATE):int(3.0 * RATE)] = 0
    cleaned = clean(muted, RATE)
    plain = clean(noisy, RATE)
    hiss_before = band(muted, 1000, 3000, 4.0, 5.5) / band(muted, 400, 500, 3.1, 3.5)
    hiss_after = band(cleaned, 1000, 3000, 4.0, 5.5) / band(cleaned, 400, 500, 3.1, 3.5)
    assert hiss_after < 0.9 * hiss_before  # reduced (a zero profile left it 3 % worse)
    # The same result as on the clip without the silenced stretch.
    plain_ratio = band(plain, 1000, 3000, 4.0, 5.5) / band(plain, 400, 500, 3.1, 3.5)
    assert abs(hiss_after / plain_ratio - 1) < 0.02
    assert not cleaned[int(1.2 * RATE):int(2.8 * RATE)].any()


def test_a_stereo_clip_uses_the_microphone_channel():
    right = (0.1 * np.sin(2 * np.pi * 500 * np.arange(RATE) / RATE)).astype(np.float32)
    stereo = np.stack([np.zeros_like(right), right], axis=1).ravel()
    import io
    import wave
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((stereo * 32767).astype("<i2").tobytes())
    samples, _ = read_wav(buffer.getvalue())
    assert abs(float(np.max(np.abs(samples))) - 0.1) < 0.01  # not halved by the silent left channel


def test_wav_round_trip_and_spectrogram():
    noisy, _ = owl_in_noise(2.0)
    samples, rate = read_wav(write_wav(noisy, RATE))
    assert rate == RATE and samples.size == noisy.size
    png = spectrogram_png(samples, rate)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_playing_clean_cuts_rumble_below_250_hz_and_levels_to_about_minus_20_dbfs():
    from app.media.sound_cleanup import clean_to_play

    t = np.arange(6 * RATE) / RATE
    rng = np.random.default_rng(3)
    # A steady call at 1 kHz over household rumble at 150 Hz and a little hiss.
    call = np.where((t % 1.5) < 0.4, 0.1, 0.0) * np.sin(2 * np.pi * 1000 * t)  # short calls, quiet between
    sound = (call + 0.03 * np.sin(2 * np.pi * 150 * t) + rng.normal(0, 0.0015, t.size)).astype(np.float32)
    played, listened = clean_to_play(sound, RATE), clean(sound, RATE)
    # 150 Hz against the call: the old 150 Hz slope barely touches it, the low cut takes ~9 dB more.
    ratio = lambda x: band(x, 140, 160, 1, 5) / band(x, 990, 1010, 1, 5)  # noqa: E731
    assert ratio(played) < ratio(listened) / 2.5
    rms = 20 * np.log10(np.sqrt(np.mean(played[RATE:-RATE].astype(np.float64) ** 2)))
    assert -21.5 < rms < -18.5  # level near -20 dBFS RMS, not raised to a -1 dBFS peak
    assert float(np.max(np.abs(played))) <= 10 ** (-1 / 20) + 1e-6


def test_playing_clean_never_raises_more_than_20_db_and_guards_peaks():
    from app.media.sound_cleanup import clean_to_play

    t = np.arange(4 * RATE) / RATE
    faint = (0.0005 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)  # -69 dBFS RMS
    gain = np.max(np.abs(clean_to_play(faint, RATE))) / np.max(np.abs(faint))
    assert gain <= 10 ** (20 / 20) * 1.05
    clicks = np.zeros(4 * RATE, np.float32)
    clicks[::RATE] = 0.5  # a few sharp peaks: the peak guard, not the RMS target, decides
    assert float(np.max(np.abs(clean_to_play(clicks, RATE)))) <= 10 ** (-1 / 20) + 1e-6


def test_live_listen_never_takes_a_stretch_of_zeros_as_the_noise():
    from app.media.denoise import Denoiser

    rng = np.random.default_rng(5)
    hiss = lambda seconds: (rng.normal(0, 0.01, int(seconds * 48000)) * 32767).astype("<i2")  # noqa: E731
    cleaner = Denoiser()
    for piece in (hiss(4), np.zeros(3 * 48000, "<i2"), hiss(2)):
        for i in range(0, len(piece), 4800):
            cleaner.process(piece[i:i + 4800].tobytes())
    assert cleaner.noise is not None and float(cleaner.noise.mean()) > 0.05  # the hiss, not the zeros


def test_silenced_frames_covers_every_stft_frame_and_clean_never_raises():
    from app.media.sound_cleanup import FRAME, _stft, silenced_frames

    rng = np.random.default_rng(11)
    for length in (2 * FRAME, 2 * FRAME + 1, 3000, 4801, 16000, 48000 + 7, 5 * 48000 + 255):
        samples = rng.normal(0, 0.01, length).astype(np.float32)
        samples[length // 3 : length // 2] = 0  # a stretch of zeros, as in a live block
        assert len(silenced_frames(samples)) >= len(_stft(samples)[0]), length
        for rate in (16000, 48000):
            assert len(clean(samples, rate)) == length
