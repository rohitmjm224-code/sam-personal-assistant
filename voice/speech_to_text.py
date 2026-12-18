
"""
Sam - Speech-to-Text Module

Converts recorded audio into readable text
using Faster Whisper.
"""

import wave
import tempfile
import numpy as np
from faster_whisper import WhisperModel


class SpeechToText:

    def __init__(self, model_size="base"):
        print(f"Loading Whisper model ({model_size})...")

        self.model = WhisperModel(
            model_size,
            device="cpu",
            compute_type="int8"
        )

        print("Whisper model loaded successfully!")

    def transcribe(self, audio, sample_rate=16000, prompt=None):
        """
        Convert audio samples into text.

        prompt is an optional hint about what may be said, such as a name.
        """

        # Convert floating-point audio to 16-bit PCM.
        audio = np.asarray(audio, dtype=np.float32)
        audio = np.clip(audio, -1.0, 1.0)

        audio_int16 = (audio * 32767).astype(np.int16)

        # Create a temporary WAV file.
        with tempfile.NamedTemporaryFile(suffix=".wav") as temp_file:

            with wave.open(temp_file.name, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(sample_rate)
                wav_file.writeframes(audio_int16.tobytes())

            # Transcribe the audio.
            segments, info = self.model.transcribe(
                temp_file.name,
                beam_size=5,
                vad_filter=True,
                initial_prompt=prompt
            )

            recognized_text = " ".join(
                segment.text.strip() for segment in segments
            )

        return recognized_text


if __name__ == "__main__":
    print("Speech-to-Text module is ready.")
