import csv
from pathlib import Path
import re
import unicodedata
import subprocess
import json
from rapidfuzz import fuzz, process
import urllib.request
import urllib.error

# Configurable settings
MUSIC_DIR = Path.home() / "Documents" / "MUSIC" / "SPOTIFY OFFLINE"
CSV_FILE = Path("Liked_Songs.csv")
OUTPUT_FILE = Path("to_download.txt")
LOCAL_TRACKS_FILE = Path("local_tracks.txt")
LIKED_TRACKS_FILE = Path("liked_tracks.txt")
OLLAMA_MODEL = "qwen2.5:3b"

DOWNLOADED_URIS_FILE = Path("downloaded_uris.txt")


def load_downloaded_uris(uri_file: Path) -> set[str]:
    """Load previously recorded Spotify Track URIs."""
    if not uri_file.exists():
        return set()
    with open(uri_file, "r", encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip()}


def save_downloaded_uris(uri_file: Path, uris: set[str]):
    """Persist Spotify Track URIs in sorted order."""
    with open(uri_file, "w", encoding="utf-8") as f:
        for uri in sorted(uris):
            f.write(f"{uri}\n")

# Similarity threshold (0-100). 80 captures minor typos/formatting differences 
# without matching completely different songs.
FUZZY_MATCH_THRESHOLD = 80.0

def normalize(text: str) -> str:
    """Strip YouTube video tags, punctuation, and extra whitespace for clean comparison."""
    text = unicodedata.normalize("NFC", text).lower().strip()
    
    # Strip common YouTube noise in parentheses or brackets
    text = re.sub(r'[\(\[\{].*?(official|video|audio|lyric|hd|4k|remix|visualizer).*?[\)\]\}]', '', text, flags=re.IGNORECASE)
    
    # Replace common symbol variations
    text = text.replace("&", " and ")
    
    # Keep only letters, numbers, and spaces
    text = re.sub(r'[^a-z0-9\s]', '', text)
    
    # Collapse multiple spaces into one
    return re.sub(r'\s+', ' ', text).strip()

def get_local_tracks(music_dir: Path) -> tuple[dict, list]:
    """
    Scan local directory for MP3 files.
    Returns:
      - local_map: {normalized_string: raw_filename}
      - raw_local_tracks: list of raw filenames
    """
    local_map = {}
    raw_local_tracks = []
    
    if not music_dir.exists():
        print(f"Warning: Local music directory '{music_dir}' does not exist.")
        return local_map, raw_local_tracks

    for file_path in music_dir.rglob("*.mp3"):
        if file_path.name.startswith("._"):
            continue
        stem = file_path.stem.strip()
        norm = normalize(stem)
        if norm:
            local_map[norm] = stem
            raw_local_tracks.append(stem)
    
    # Save raw sorted local names for sanity checking
    with open(LOCAL_TRACKS_FILE, "w", encoding="utf-8") as f:
        for track in sorted(raw_local_tracks):
            f.write(f"{track}\n")
    
    return local_map, raw_local_tracks

def get_liked_tracks(csv_path: Path) -> list[dict[str, str]]:
    """Extract Track URI and formatted Artist - Title from Exportify CSV."""
    liked_tracks = []
    if not csv_path.exists():
        print(f"Error: CSV file '{csv_path}' not found in the current folder.")
        return []

    with open(csv_path, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            uri = row.get("Track URI", "").strip()
            artist = row.get("Artist Name(s)", "").strip()
            track = row.get("Track Name", "").strip()

            if artist and track:
                # Replace Exportify semicolons with commas + space
                formatted_artist = ", ".join([a.strip() for a in artist.split(";") if a.strip()])

                # Strip out soundtrack metadata like (From "...") or [From "..."]
                clean_track = re.sub(r'[\(\[\{]\s*From\s+.*[\)\]\}]', '', track, flags=re.IGNORECASE).strip()

                liked_tracks.append({
                    "uri": uri,
                    "query": f"{formatted_artist} - {clean_track}",
                })

    # Save extracted Spotify tracks for sanity checking
    with open(LIKED_TRACKS_FILE, "w", encoding="utf-8") as f:
        for item in liked_tracks:
            f.write(f"{item['query']}\n")

    return liked_tracks

def classify_track_api(track_name: str, timeout: int = 10) -> str:
    """
    Query Ollama's local HTTP API endpoint for binary classification ('Hindi' or 'English').
    Defaults to 'English' if no clear Hindi/Indian signals are present.
    """
    url = "http://localhost:11434/api/generate"
    
    # 1. Clean Unicode encoding artifacts
    clean_name = unicodedata.normalize("NFKD", track_name).encode("ascii", "ignore").decode("utf-8")
    
    # 2. Aggressively strip parentheses, bracketed metadata, and remix/soundtrack noise
    clean_name = re.sub(r'[\(\[\{].*?[\)\]\}]', '', clean_name)
    clean_name = re.sub(r'\s+-\s+(lofi|remix|cover|edit|version|official|full song|lyric).*$', '', clean_name, flags=re.IGNORECASE).strip()

    # 3. Truncate long multi-artist lists to just the first 2 artists
    if " - " in clean_name:
        artists_part, title_part = clean_name.split(" - ", 1)
        artist_list = [a.strip() for a in artists_part.split(",")]
        if len(artist_list) > 2:
            clean_name = f"{', '.join(artist_list[:2])} - {title_part}"
    
    prompt = (
        f"Track: '{clean_name}'\n"
        "Classify this music track strictly into ONE of two languages: 'Hindi' or 'English'.\n\n"
        "Rules:\n"
        "1. 'Hindi': Select ONLY if the artist or track is Hindi, Indian, Bollywood, Punjabi, or contains transliterated Hindi words/names (e.g., Arijit Singh, Aditya Bhardwaj, Dev Negi, Anuv Jain, Imran Khan, Arjun Kanungo, Zaeden, Iktara, Titli, Mauhalle, Fursat).\n"
        "2. 'English': Select for ALL other tracks, Western artists, Pop, Rock, Country, EDM, K-Pop, instrumental, or global hits (e.g., Astrid S, Lady Gaga, Maroon 5, Marshmello, Shaboozey, Tate McRae, BTS).\n\n"
        "Respond ONLY with one single word: 'Hindi' or 'English'."
    )
    
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.0
        }
    }
    
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            res_body = json.loads(response.read().decode("utf-8"))
            raw_text = res_body.get("response", "").strip().title()
            
            # Explicit check for Hindi, otherwise fall back to English
            if "Hindi" in raw_text:
                return "Hindi"
            else:
                return "English"
                
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        print(f"     [Warning] Ollama API error for '{track_name}': {e}")
        return "English"

def organize_tracks_with_ollama(base_dir: Path):
    """
    Scans the base directory for root-level MP3 files,
    classifies each track individually via Ollama's local HTTP API, and moves it to a subfolder.
    """
    unsorted_files = [
        f for f in base_dir.glob("*.mp3") 
        if not f.name.startswith("._") and f.is_file()
    ]

    if not unsorted_files:
        print("\nStep 5: No new unsorted tracks found to classify.")
        return

    total = len(unsorted_files)
    print(f"\nStep 5: Classifying & Sorting {total} track(s) via Ollama Local API ({OLLAMA_MODEL})...")

    for idx, mp3_file in enumerate(unsorted_files, 1):
        track_name = mp3_file.stem
        
        # 1. Direct HTTP call per track
        lang = classify_track_api(track_name)
        print(f"  [{idx}/{total}] '{track_name}' -> {lang}")

        # 2. Target subfolder (e.g., MUSIC/SPOTIFY OFFLINE/Hindi)
        target_dir = base_dir / lang
        target_dir.mkdir(parents=True, exist_ok=True)

        # 3. Move the file
        destination = target_dir / mp3_file.name
        mp3_file.rename(destination)

def run_ytdlp_downloads(download_file: Path, output_dir: Path):
    """Execute yt-dlp command without aborting the batch if individual tracks fail."""
    cmd = [
        "yt-dlp",
        "--no-progress",
        "--ignore-errors",
        "-a", str(download_file),
        "--default-search", "ytsearch",
        "-x",
        "--audio-format", "mp3",
        "--audio-quality", "0",
        "--embed-thumbnail",
        "--add-metadata",
        "--sleep-interval", "10",
        "--max-sleep-interval", "20",
        "-o", f"{output_dir}/%(artist,uploader)s - %(title)s.%(ext)s"
    ]

    try:
        subprocess.run(cmd)
        print("\nyt-dlp batch execution finished.")
    except FileNotFoundError:
        print("\nError: yt-dlp is not installed or not in PATH. Install with 'brew install yt-dlp ffmpeg'.")

def main():
    print("Step 1: Scanning local MP3 library...")
    local_map, raw_local = get_local_tracks(MUSIC_DIR)
    print(f"  -> Found {len(raw_local)} local tracks (saved to '{LOCAL_TRACKS_FILE}').")

    print("\nStep 2: Parsing Exportify CSV...")
    liked_list = get_liked_tracks(CSV_FILE)
    if not liked_list:
        print("  -> No tracks found or CSV missing. Aborting process.")
        return
    print(f"  -> Found {len(liked_list)} tracks in Spotify CSV (saved to '{LIKED_TRACKS_FILE}').")

    print(f"\nStep 3: Diffing tracks using URI ledger & Fuzzy Matching (Threshold: {FUZZY_MATCH_THRESHOLD}%)...")

    downloaded_uris = load_downloaded_uris(DOWNLOADED_URIS_FILE)
    local_normalized_keys = list(local_map.keys())
    missing_tracks = []
    matched_count = 0

    for item in liked_list:
        uri = item["uri"]
        raw_track = item["query"]

        # 1. Exact match via previously recorded Spotify Track URI
        if uri and uri in downloaded_uris:
            matched_count += 1
            continue

        # 2. Fallback fuzzy match against local files (and backfill URI)
        norm_track = normalize(raw_track)
        match = process.extractOne(
            norm_track,
            local_normalized_keys,
            scorer=fuzz.token_set_ratio
        )

        # match structure: (matched_string, score, index)
        if match and match[1] >= FUZZY_MATCH_THRESHOLD:
            matched_count += 1
            if uri:
                downloaded_uris.add(uri)
        else:
            missing_tracks.append(item)

    save_downloaded_uris(DOWNLOADED_URIS_FILE, downloaded_uris)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for item in missing_tracks:
            f.write(f"{item['query']}\n")

    print(f"\nDone! Matched {matched_count} existing songs.")
    print(f"Found {len(missing_tracks)} missing tracks to download.")
    print(f"Download list saved to '{OUTPUT_FILE}'.")

    print("\nStep 4: Downloading missing tracks via yt-dlp...")
    if not missing_tracks:
        print("  -> Local library is up to date! No downloads needed.")
        organize_tracks_with_ollama(MUSIC_DIR)
        return

    print(f"  -> Starting automated batch download for {len(missing_tracks)} tracks.")
    before_files = {
        f.name for f in MUSIC_DIR.glob("*.mp3")
        if not f.name.startswith("._") and f.is_file()
    }

    run_ytdlp_downloads(OUTPUT_FILE, MUSIC_DIR)

    after_files = {
        f.name for f in MUSIC_DIR.glob("*.mp3")
        if not f.name.startswith("._") and f.is_file()
    }
    new_files = after_files - before_files
    remaining_stems = [normalize(Path(fname).stem) for fname in new_files if normalize(Path(fname).stem)]

    verified_count = 0
    if remaining_stems:
        for item in missing_tracks:
            uri = item["uri"]
            if not uri or not remaining_stems:
                continue

            norm_query = normalize(item["query"])
            match = process.extractOne(
                norm_query,
                remaining_stems,
                scorer=fuzz.token_set_ratio
            )

            if match and match[1] >= 75.0:
                downloaded_uris.add(uri)
                verified_count += 1
                remaining_stems.remove(match[0])
            else:
                print(f"  [Warning] Could not verify download on disk for: '{item['query']}' (URI not saved)")
    else:
        for item in missing_tracks:
            print(f"  [Warning] Could not verify download on disk for: '{item['query']}' (URI not saved)")

    save_downloaded_uris(DOWNLOADED_URIS_FILE, downloaded_uris)
    print(f"  -> Verified {verified_count}/{len(missing_tracks)} downloads on disk and saved their URIs.")

    # Step 5: Ollama Classification & File Sorting
    organize_tracks_with_ollama(MUSIC_DIR)

if __name__ == "__main__":
    main()
