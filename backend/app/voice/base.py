"""Transcriber interface shared by the real engine and the test fake."""

from typing import Protocol

SAMPLE_RATE = 16_000  # Hz, mono, signed 16-bit little-endian
BYTES_PER_SECOND = SAMPLE_RATE * 2
MIN_SECONDS = 0.3
MAX_SECONDS = 30  # one Whisper window


class VoiceError(Exception):
    """A transcription failure with a message that is safe to show the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Transcriber(Protocol):
    model: str

    def problem(self) -> VoiceError | None:
        """Why voice can't be used right now, or None if it is ready."""
        ...

    async def transcribe(self, pcm: bytes) -> str:
        """Return the text heard, or "" if there was no speech. Raises VoiceError."""
        ...
