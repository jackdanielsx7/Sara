"""Male, middle-aged character AI Text-to-Speech service using Windows SAPI."""

from __future__ import annotations

import html
import os
import re
import tempfile
from pathlib import Path
from typing import Any


def clean_speech_text(text: str) -> str:
    """Strip markdown formatting and symbols so speech sounds natural."""
    cleaned = re.sub(r"```[\s\S]*?```", " code block omitted. ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"[*_#>~|]", " ", cleaned)
    cleaned = re.sub(r"https?://\S+", "link", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:2000]


def list_available_voices() -> list[dict[str, str]]:
    """List installed Windows SAPI voices, highlighting male adult character voices."""
    voices: list[dict[str, str]] = []
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            for token in speaker.GetVoices():
                desc = token.GetDescription()
                gender = "Male" if "david" in desc.lower() or "male" in desc.lower() or "george" in desc.lower() or "mark" in desc.lower() else "Female"
                voices.append({"name": desc, "gender": gender, "age": "Adult"})
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    return voices


def synthesize_character_speech(
    text: str,
    voice_name: str = "Microsoft David Desktop",
    pitch: int = -3,
    rate: int = -1,
) -> bytes:
    """Synthesize a calm, middle-aged male character voice WAV buffer via SAPI."""
    spoken = clean_speech_text(text)
    if not spoken:
        return b""

    import pythoncom
    import win32com.client

    fd, tmp_path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    pythoncom.CoInitialize()
    try:
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        # Prefer requested male adult voice, fallback to any male voice
        selected = None
        for token in speaker.GetVoices():
            desc = token.GetDescription()
            if voice_name and voice_name.lower() in desc.lower():
                selected = token
                break
            if selected is None and any(k in desc.lower() for k in ("david", "george", "mark", "male")):
                selected = token
        if selected is not None:
            speaker.Voice = selected

        speaker.Rate = max(-10, min(10, int(rate)))
        speaker.Volume = 100

        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        # SSFMCreateForWrite = 3
        stream.Open(tmp_path, 3, False)
        speaker.AudioOutputStream = stream
        try:
            # SVSFlagsAsync = 0, SVSFIsXML = 8
            escaped = html.escape(spoken)
            ssml = f'<pitch absmiddle="{int(pitch)}">{escaped}</pitch>'
            speaker.Speak(ssml, 8)
        finally:
            stream.Close()

        return Path(tmp_path).read_bytes()
    finally:
        pythoncom.CoUninitialize()
        try:
            os.remove(tmp_path)
        except OSError:
            pass
