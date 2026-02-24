from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
from urllib.parse import urlparse

from mido import MidiFile

SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
ML_SUPPORTED_INSTRUMENTS = {"piano", "pianica", "guitar", "harmonica", "harp", "violin"}

SOUNDFONT_PRESETS = {
    "piano": {"soundfont": "piano.sf2", "bank": 0, "program": 0},
    "pianica": {"soundfont": "pianica.sf2", "bank": 0, "program": 0},
    "guitar": {"soundfont": "guitar.sf2", "bank": 0, "program": 24},
    "harmonica": {"soundfont": "harmonica.sf2", "bank": 0, "program": 22},
    "harp": {"soundfont": "harp.sf2", "bank": 0, "program": 0},
    "violin": {"soundfont": "violin.sf2", "bank": 0, "program": 40},
}

SOUNDFONT_FALLBACKS = {
    "piano": [".sf2/piano.sf2", "piano.sf2"],
    "pianica": [".sf2/pianica.sf2", "pianica.sf2"],
    "guitar": [".sf2/guitar.sf2", "guitar.sf2"],
    "harmonica": [".sf2/harmonica.sf2", "harmonica.sf2"],
    "harp": [".sf2/harp.sf2", "harp.sf2", "assets/soundfonts/harp.sf2"],
    "violin": [".sf2/violin.sf2", "violin.sf2"],
}


@dataclass(frozen=True)
class ProcessingResult:
    mode: str
    warnings: list[str]


class AudioProcessingError(RuntimeError):
    pass


def validate_audio_file(filename: str) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{extension}'. Supported types: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    return extension


def validate_youtube_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise AudioProcessingError("YouTube URL must start with http:// or https://")
    host = (parsed.netloc or "").lower()
    if "youtube.com" not in host and "youtu.be" not in host:
        raise AudioProcessingError("URL must be a valid YouTube link")
    return url.strip()


def download_youtube_audio(youtube_url: str, output_wav: Path, work_dir: Path) -> None:
    validated_url = validate_youtube_url(youtube_url)
    _run_command(["yt-dlp", "--version"], "yt-dlp is required but not installed")

    work_dir.mkdir(parents=True, exist_ok=True)
    download_template = work_dir / "youtube.%(ext)s"

    _run_command(
        [
            "yt-dlp",
            "--no-playlist",
            "-f",
            "bestaudio",
            "-o",
            str(download_template),
            validated_url,
        ],
        "Failed to download YouTube audio",
    )

    downloaded_files = sorted(
        path for path in work_dir.glob("youtube.*") if path.suffix not in {".part", ".ytdl"}
    )
    if not downloaded_files:
        raise AudioProcessingError("yt-dlp finished without a downloadable audio file")

    _normalize_to_wav(downloaded_files[0], output_wav)


def create_ml_instrument_cover(
    source_path: Path,
    output_path: Path,
    instrument: str,
    job_id: str,
    base_dir: Path,
) -> ProcessingResult:
    if instrument not in ML_SUPPORTED_INSTRUMENTS:
        supported = ", ".join(sorted(ML_SUPPORTED_INSTRUMENTS))
        raise AudioProcessingError(f"ML cover currently supports: {supported}")

    _run_command(["ffmpeg", "-version"], "ffmpeg is required but not installed")
    _run_command(["fluidsynth", "--version"], "fluidsynth is required but not installed")

    work_dir = base_dir / "data" / "work" / job_id
    work_dir.mkdir(parents=True, exist_ok=True)

    normalized_wav = work_dir / f"{job_id}.wav"
    ml_dir = work_dir / "ml"
    midi_path = work_dir / f"{job_id}-ml.mid"
    rendered_wav = work_dir / f"{job_id}-ml-sf2.wav"
    warnings: list[str] = []

    _normalize_to_wav(source_path, normalized_wav)
    note_count = _transcribe_with_basic_pitch(normalized_wav, midi_path, ml_dir)
    if note_count == 0:
        raise AudioProcessingError("basic-pitch generated an empty MIDI transcription")
    if note_count < 8:
        warnings.append("ML cover detected a low note count; output may sound sparse.")

    soundfont_path, path_warning = _resolve_soundfont_path(base_dir, instrument)
    if path_warning:
        warnings.append(path_warning)

    preset = SOUNDFONT_PRESETS[instrument]
    _render_midi_with_fluidsynth(
        soundfont_path=soundfont_path,
        midi_path=midi_path,
        output_wav=rendered_wav,
        bank=preset["bank"],
        program=preset["program"],
    )

    _encode_output(rendered_wav, output_path)
    return ProcessingResult(mode="ml-basic-pitch-cover", warnings=warnings)


def _resolve_soundfont_path(base_dir: Path, instrument: str) -> tuple[Path, str | None]:
    candidates = SOUNDFONT_FALLBACKS.get(instrument, [SOUNDFONT_PRESETS[instrument]["soundfont"]])
    for candidate in candidates:
        candidate_path = base_dir / candidate
        if candidate_path.exists():
            warning = None
            if candidate.startswith(".sf2/"):
                warning = None
            elif candidate.startswith("assets/soundfonts/"):
                warning = (
                    f"SoundFont loaded from legacy location: {candidate}. "
                    "Prefer placing files under .sf2/."
                )
            else:
                warning = (
                    f"SoundFont loaded from project root: {candidate}. "
                    "Prefer placing files under .sf2/."
                )
            return candidate_path, warning

    expected = ", ".join(str(base_dir / path) for path in candidates)
    raise AudioProcessingError(f"Missing SoundFont for '{instrument}'. Expected one of: {expected}")


def _transcribe_with_basic_pitch(
    input_wav: Path,
    output_midi: Path,
    output_dir: Path,
) -> int:
    _run_command(["basic-pitch", "--help"], "basic-pitch is required but not installed")
    output_dir.mkdir(parents=True, exist_ok=True)

    _run_command(
        [
            "basic-pitch",
            "--save-note-events",
            str(output_dir),
            str(input_wav),
        ],
        "basic-pitch transcription failed",
    )

    midi_candidates = sorted(output_dir.glob("*.mid"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not midi_candidates:
        raise AudioProcessingError("basic-pitch completed without generating a MIDI output")

    chosen_midi = midi_candidates[0]
    output_midi.write_bytes(chosen_midi.read_bytes())

    return _count_midi_note_on_events(output_midi)


def _count_midi_note_on_events(midi_path: Path) -> int:
    try:
        midi_data = MidiFile(str(midi_path))
    except (OSError, ValueError) as error:
        raise AudioProcessingError(f"Generated MIDI is unreadable: {error}") from error

    note_on_count = 0
    for track in midi_data.tracks:
        for message in track:
            if message.type == "note_on" and getattr(message, "velocity", 0) > 0:
                note_on_count += 1
    return note_on_count


def _normalize_to_wav(source_path: Path, wav_path: Path) -> None:
    _run_command(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(source_path),
            "-ac",
            "1",
            "-ar",
            "44100",
            str(wav_path),
        ],
        "Failed to decode input audio",
    )


def _encode_output(input_wav: Path, output_path: Path) -> None:
    extension = output_path.suffix.lower()

    codec_map = {
        ".wav": ["-c:a", "pcm_s16le"],
        ".mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
        ".m4a": ["-c:a", "aac", "-b:a", "256k"],
        ".flac": ["-c:a", "flac"],
        ".ogg": ["-c:a", "libvorbis", "-q:a", "5"],
    }

    codec_args = codec_map.get(extension)
    if codec_args is None:
        raise AudioProcessingError(f"Unsupported output extension for encoding: {extension}")

    _run_command(
        ["ffmpeg", "-y", "-i", str(input_wav), *codec_args, str(output_path)],
        "Failed to encode output audio",
    )


def _render_midi_with_fluidsynth(
    soundfont_path: Path,
    midi_path: Path,
    output_wav: Path,
    bank: int,
    program: int,
) -> None:
    _ = bank, program
    _run_command(
        [
            "fluidsynth",
            "-ni",
            "-F",
            str(output_wav),
            "-r",
            "44100",
            str(soundfont_path),
            str(midi_path),
        ],
        "Failed to render MIDI with fluidsynth",
    )


def _run_command(command: list[str], error_message: str) -> None:
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as error:
        raise AudioProcessingError(f"{error_message}: executable not found: {command[0]}") from error

    if completed.returncode != 0:
        stderr = (completed.stderr or "").strip()
        stdout = (completed.stdout or "").strip()
        details = stderr or stdout or "No command output"
        raise AudioProcessingError(f"{error_message}: {details}")
