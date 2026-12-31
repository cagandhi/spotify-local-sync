# Spotify Local Sync

A Python utility that compares Spotify liked songs from an Exportify CSV against an existing local MP3 library, downloads missing tracks with `yt-dlp`, and sorts newly downloaded tracks into `Hindi` or `English` folders using a local Ollama model.

## How It Works

1. Scans `~/Documents/MUSIC/SPOTIFY OFFLINE` for MP3 files.
2. Reads liked tracks from `Liked_Songs.csv`.
3. Matches tracks using Spotify URI data and fuzzy filename matching.
4. Downloads unmatched tracks into the configured music folder.
5. Uses Ollama to classify new tracks and moves them into language folders.

The script creates and updates these files in the project directory:

- `Liked_Songs.csv`: Exportify's liked-songs export
- `liked_tracks.txt`: extracted liked-track queries
- `local_tracks.txt`: discovered local MP3 filenames
- `to_download.txt`: tracks missing from the local library
- `downloaded_uris.txt`: verified Spotify track URIs

## Prerequisites

### Required Software

- Python 3.10 or newer
- [Homebrew](https://brew.sh/) on macOS
- `ffmpeg`
- `yt-dlp`
- [Ollama](https://ollama.com/) with the `qwen2.5:3b` model

### Install System Tools

On macOS:

```bash
brew install ffmpeg yt-dlp
```

Install Ollama separately, then download the classification model:

```bash
ollama pull qwen2.5:3b
ollama serve
```

Keep Ollama running while the script is active. The API should be available at `http://localhost:11434`.

## Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
cd spotify-local-sync
```

### 2. Create a Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python Dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Create the Music Directory

Create the default library directory if it does not exist:

```bash
mkdir -p ~/Documents/MUSIC/SPOTIFY\ OFFLINE
```

To use another directory, update `MUSIC_DIR` near the top of `main.py`:

```python
MUSIC_DIR = Path.home() / "Documents" / "MUSIC" / "SPOTIFY OFFLINE"
```

## Export the Spotify Liked Songs

1. Open [Exportify](https://exportify.app/) and sign in.
2. Export your liked songs as a CSV.
3. Save or rename the export as `Liked_Songs.csv`.
4. Place `Liked_Songs.csv` in the project directory.

The CSV must include `Track URI`, `Artist Name(s)`, and `Track Name` columns.

## Run the Script

With the virtual environment active:

```bash
python main.py
```

The script will:

- scan the local MP3 library
- compare liked tracks with local tracks
- write missing tracks to `to_download.txt`
- download missing tracks with `yt-dlp`
- verify successful downloads
- classify root-level MP3 files through Ollama
- move classified tracks into `Hindi` or `English` folders

Existing tracks inside subfolders are also scanned, but only root-level MP3 files are moved during classification.

## Verify Ollama

Before running, confirm that Ollama is reachable:

```bash
ollama list
```

You can also open `http://localhost:11434` in a browser. A running Ollama server should return a service response.

## Configuration

The configurable values are at the top of `main.py`:

- `MUSIC_DIR`: local MP3 library directory
- `CSV_FILE`: Spotify liked-songs export
- `OLLAMA_MODEL`: Ollama model used for language classification
- `FUZZY_MATCH_THRESHOLD`: minimum filename-match score, currently `80`

## Troubleshooting

- `Liked_Songs.csv not found`: place the export in the same directory as `main.py`.
- `yt-dlp` not found: install it with `brew install yt-dlp` or activate the environment where it is available.
- Ollama API errors: start Ollama and verify `qwen2.5:3b` is installed.
- Missing or incorrect music matches: review `liked_tracks.txt`, `local_tracks.txt`, and `to_download.txt`, or adjust `FUZZY_MATCH_THRESHOLD`.

## License

This project is licensed under the [MIT License](LICENSE).
