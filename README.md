
<img width="1089" height="697" alt="Screenshot 2026-02-25 at 2 57 36 in the afternoon" src="https://github.com/user-attachments/assets/6db4cbc4-1346-4e80-8676-9eacc989f1ba" />

# Pied-Piper
Web MVP for one focused workflow:

`Input audio -> Basic Pitch transcription (MIDI) -> SF2 instrument render -> output audio`

## What it does
- Accepts either:
  - direct audio upload (`.mp3`, `.wav`, `.m4a`, `.flac`, `.ogg`), or
  - YouTube URL input
- Runs `basic-pitch` locally to transcribe notes to MIDI
- Renders MIDI with selected `.sf2` instrument (`piano`, `pianica`, `guitar`, `harmonica`, `harp`, `violin`)

## Prerequisites
- Python 3.11 recommended
- `ffmpeg` in PATH
- `fluidsynth` in PATH (`brew install fluid-synth`)
- `yt-dlp` in PATH (`brew install yt-dlp`) for YouTube URL input

## Install
```bash
cd /Users/lykuong/PycharmProjects/Pied-Piper
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Run
```bash
uvicorn app.main:app --reload
```

Open: `http://127.0.0.1:8000`

## SoundFont setup
Place soundfonts in:
- `.sf2/piano.sf2`
- `.sf2/pianica.sf2`
- `.sf2/guitar.sf2`
- `.sf2/harmonica.sf2`
- `.sf2/violin.sf2`

Harp can stay in legacy location:
- `assets/soundfonts/harp.sf2`

The app checks `.sf2/` first, then fallback paths with warnings.

## Troubleshooting ML deps
If `basic-pitch` setup fails due dependency mismatch, run:

```bash
python -m pip uninstall -y basic-pitch scikit-learn setuptools resampy
python -m pip install -r requirements.txt
```

## Storage
- Inputs: `data/uploads`
- Outputs and metadata: `data/outputs`
- Temporary processing files: `data/work`
