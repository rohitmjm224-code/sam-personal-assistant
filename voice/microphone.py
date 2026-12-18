
"""
Sam - Microphone Module

Records speech using basic voice activity detection.
Automatically stops after detecting silence.
"""

from collections import deque

import numpy as np
import sounddevice as sd


def record_audio(
    sample_rate=16000,
    max_duration=15,
    silence_duration=1.2,
    threshold=0.015,
    max_wait=None,
    verbose=True
):
    """
    Record audio until silence is detected or the time limit is reached.

    Args:
        sample_rate: Audio sampling frequency.
        max_duration: Maximum length of the speech itself, in seconds.
        silence_duration: Silence needed to stop recording.
        threshold: RMS energy threshold for detecting speech.
        max_wait: Seconds to wait for speech to start before giving up.
            Defaults to max_duration.
        verbose: Print progress messages.

    Returns:
        NumPy array containing recorded audio.
    """

    device = 0
    chunk_duration = 0.1

    chunk_size = int(sample_rate * chunk_duration)

    silence_chunks_required = int(
        silence_duration / chunk_duration
    )

    max_chunks = int(max_duration / chunk_duration)
    wait_chunks = (
        max_chunks if max_wait is None else int(max_wait / chunk_duration)
    )

    # Preserve a little audio before speech detection.
    pre_roll = deque(maxlen=3)

    recorded_chunks = []

    speech_started = False
    silent_chunks = 0

    if verbose:
        print("\nSam is listening...")
        print("Start speaking!")

    try:

        with sd.InputStream(
            samplerate=sample_rate,
            channels=1,
            dtype="float32",
            device=device,
            blocksize=chunk_size
        ) as stream:

            started_at = 0

            for index in range(wait_chunks + max_chunks):

                audio_chunk, overflowed = stream.read(chunk_size)

                if overflowed:
                    print("Warning: Audio input overflow detected.")

                audio_chunk = audio_chunk[:, 0].copy()

                # Calculate the audio volume using RMS energy.
                rms = np.sqrt(np.mean(audio_chunk ** 2))

                if not speech_started:

                    pre_roll.append(audio_chunk)

                    if rms >= threshold:

                        speech_started = True
                        started_at = index

                        if verbose:
                            print("Speech detected! Recording...")

                        recorded_chunks.extend(pre_roll)

                        pre_roll.clear()

                    elif index + 1 >= wait_chunks:

                        break

                else:

                    recorded_chunks.append(audio_chunk)

                    if rms < threshold:

                        silent_chunks += 1

                    else:

                        silent_chunks = 0

                    if silent_chunks >= silence_chunks_required:

                        if verbose:
                            print("Silence detected. Recording stopped!")
                        break

                    if index - started_at + 1 >= max_chunks:

                        if verbose:
                            print("Maximum recording duration reached.")
                        break

            if not speech_started:
                if verbose:
                    print("No speech detected.")

                return np.array([], dtype=np.float32)

        audio = np.concatenate(recorded_chunks)

        if verbose:
            print("Recording completed!")

        return audio

    except sd.PortAudioError as error:

        print(f"Microphone error: {error}")
        raise


if __name__ == "__main__":

    recorded_audio = record_audio()

    print(f"Audio samples recorded: {len(recorded_audio)}")

    if len(recorded_audio) > 0:
        print("Sam successfully captured your speech!")
    else:
        print("Sam did not detect any speech.")
