#!/usr/bin/env python3
# ============================================================
# IMPORTS
# ============================================================
import sys
import subprocess
import os
import re
from pathlib import Path
from yt_dlp import YoutubeDL
from datetime import datetime
from urllib.parse import (urlparse, parse_qs)
from yt_dlp.utils import DownloadError
# ============================================================
# DEBUG MODE
# ============================================================
def debug_log(*args):
    if DEBUG:
           print("[DEBUG]", *args)
def show_environment():
    try:
           import yt_dlp
           debug_log(
               "yt-dlp:",
               yt_dlp.version.__version__
           )
    except Exception as e:
           debug_log(
               "yt-dlp version error:",
               e
           )
    debug_log(
           "Python:",
           sys.version.split()[0]
    )
    debug_log(
           "Base Dir:",
           BASE_DIR
    )
    debug_log(
           "Base Download Dir:",
           BASE_DOWNLOAD_DIR
    )
    debug_log(
           "FFmpeg Dir:",
           FFMPEG_DIR
    )
# ============================================================
# CONFIG
# ============================================================
DEBUG = "--debug" in sys.argv
def get_base_dir():
    """
    Return project directory when running:
    - source code
    - pyinstaller executable
    """
    if getattr(sys, "frozen", False):
           return Path(sys.executable).parent
    return Path(__file__).resolve().parent
def resource_path(relative):
    """
    Works for:
    source
    pyinstaller
    """
    if hasattr(sys, "_MEIPASS"):
           return Path(sys._MEIPASS) / relative
    return BASE_DIR / relative
BASE_DIR = get_base_dir()
RUN_TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
FFMPEG_DIR = resource_path("yt_tools")
BASE_DOWNLOAD_DIR = (
    Path.home()
    / "Downloads"
    / "vid_downloads"
)
DOWNLOAD_DIR = None
# ============================================================
# GLOBAL VARIABLES FOR PROGRESS DISPLAY
# ============================================================
current_index = 1
total_items = 1
last_percent = -1
# ============================================================
# INPUT HELPERS
# ============================================================
def exit_if_requested(value):
    """
    Exit application when user enters:
    0 / q / quit / exit
    """
    value = value.strip()
    if value.lower() in (
           "0",
           "q",
           "quit",
           "exit"
    ):
           print("\nBye!")
           raise SystemExit
    return value
def ask(prompt):
    """
    Wrapper around input() with built-in quit handling.
    """
    return exit_if_requested(
           input(prompt)
    )
def show_error(message):
    """
    Display error message and wait for user action.
    ENTER = continue
    Q     = quit
    """
    print("\n" + "=" * 60)
    print("ERROR")
    print("=" * 60)
    print(message)
    ask(
           "\nPress ENTER to continue "
           "or Q to quit..."
    )
def normalize_input(user_input):
    """
    Convert user input into a valid YouTube URL.
    Supports:
    - Full URLs
    - Video IDs
    - Playlist IDs
    """
    user_input = user_input.strip()
    if user_input.startswith(("http://", "https://")):
           return user_input
    # Playlist ID
    if (
        user_input.startswith(("PL", "RD", "UU", "OLAK", "LL", "WL", "FL"))
           and len(user_input) > 10
    ):
           return (
               "https://www.youtube.com/playlist?list="
               + user_input
           )
    # Video ID
    if len(user_input) == 11:
           return (
               "https://www.youtube.com/watch?v="
               + user_input
           )
    return user_input
def clean_local_path(value):
    """
    Normalize a path entered directly or dragged into Terminal.
    Supports quoted paths and shell-escaped spaces.
    """
    value = value.strip()

    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in ("'", '"')
    ):
        value = value[1:-1]

    value = value.replace(r"\ ", " ")
    return value.strip()


def is_youtube_id(value):
    """
    Detect bare YouTube video IDs and playlist IDs.
    """
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return True

    return (
        value.startswith(("PL", "RD", "UU", "OLAK", "LL", "WL", "FL"))
        and len(value) > 10
    )


def classify_input(value):
    """
    Classify one input as URL or local path.

    Non-existing path-like values remain local paths so they can
    produce a proper path validation error instead of being treated
    as a URL.
    """
    value = value.strip()

    parsed = urlparse(value)
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return "url"

    # Bare YouTube IDs remain supported.
    if is_youtube_id(value):
        return "url"

    path = Path(value).expanduser()

    if path.exists():
        return "path"

    # Recognize common POSIX/Windows path forms, including paths
    # that do not exist yet.
    if (
        value.startswith(("/", "~/", "./", "../", "\\\\"))
        or re.match(r"^[A-Za-z]:[\\/]", value)
        or "/" in value
        or "\\" in value
        or bool(Path(value).suffix)
    ):
        return "path"

    # Anything else is treated as a local path, then validated.
    return "path"


def get_inputs():
    """
    Read URL(s) or local path(s).

    - URLs: multiple URLs may be separated by spaces or commas.
    - Local paths: one path per line, preserving spaces.
    - Finish with END or ;.
    """
    print(
        "\nEnter URL(s) or Local Path(s)"
        "\n"
        "\nInput rules:"
        "\n- URLs: separate multiple URLs with spaces or commas"
        "\n- Local paths: enter one file/folder path per line"
        "\n- Paths with spaces are supported"
        "\n"
        "\nFinish with END or ;"
        "\n"
    )

    inputs = []

    while True:
        line = ask("> ").strip()

        if line == ";" or line.lower() == "end":
            break

        if not line:
            continue

        # A URL line can contain multiple URLs, matching the old
        # URL input behavior. Local paths are kept as one whole line.
        if line.lower().startswith(("http://", "https://")):
            items = [
                item.strip()
                for item in re.split(r"[\s,]+", line)
                if item.strip()
            ]
            inputs.extend(items)
            continue

        # Keep a path with spaces intact. A line containing several
        # bare YouTube IDs is still accepted as multiple URL inputs.
        tokens = [
            item.strip()
            for item in re.split(r"[\s,]+", line)
            if item.strip()
        ]

        if len(tokens) > 1 and all(is_youtube_id(item) for item in tokens):
            inputs.extend(normalize_input(item) for item in tokens)
        else:
            inputs.append(clean_local_path(line))

    return inputs

# ============================================================
# PLAYLIST HELPERS
# ============================================================
def url_has_playlist(url):
    """
    Detect whether URL contains a playlist parameter.
    """
    try:
           parsed = urlparse(url)
           params = parse_qs(parsed.query)
           return "list" in params
    except:
           return False
def is_mix_playlist(info):
    """
    YouTube Mix playlists always start with RD.
    """
    playlist_id = info.get("id", "")
    return playlist_id.startswith("RD")
def is_playlist(info):
    """
    Check whether extracted info is a playlist.
    """
    return (
           isinstance(info, dict)
           and "entries" in info
    )
# ============================================================
# FILE HELPERS
# ============================================================
def create_download_dir():
    global DOWNLOAD_DIR
    if DOWNLOAD_DIR:
           return DOWNLOAD_DIR
    DOWNLOAD_DIR = (
           BASE_DOWNLOAD_DIR
           / RUN_TIMESTAMP
    )
    DOWNLOAD_DIR.mkdir(
        parents=True,
        exist_ok=True
    )
    return DOWNLOAD_DIR
def open_download_folder():
    subprocess.run([
           "open",
           str(DOWNLOAD_DIR)
    ])
def generate_playlist_reports():
    """
    Generate playlistDownload.txt for every folder containing media files.
    Executed once after download completes.
    """
    for report in DOWNLOAD_DIR.rglob(
           "playlistDownload.txt"
    ):
           report.unlink()
    for file in DOWNLOAD_DIR.rglob("*"):
           if not file.is_file():
               continue
           if file.name == "playlistDownload.txt":
               continue
           report = (
               file.parent
               / "playlistDownload.txt"
           )
           with open(
               report,
               "a",
        encoding="utf-8"
           ) as f:
               f.write(
                   file.name + "\n"
               )
# ============================================================
# DISPLAY HELPERS
# ============================================================
def short_title(title, max_len=50):
    """
    Shorten long Youtube titles for cleaner terminal output.
    """
    if not title:
           return "Unknown"
    if len(title) <= max_len:
           return title
    return title[:max_len - 3] + "..."
def format_speed(speed):
    """
    Convert bytes/sec -> MB/sec
    """
    if not speed:
           return "-- MB/s"
    return f"{speed / 1024 / 1024:.1f} MB/s"
def format_eta(eta):
    """
    Convert seconds -> MM:SS
    """
    if eta is None:
           return "--:--"
    mins = eta // 60
    secs = eta % 60
    return f"{mins:02d}:{secs:02d}"
# ============================================================
# PROGRESS CALLBACK
# ============================================================
def progress_hook(d):
    global current_index
    global total_items
    global last_percent
    status = d.get("status")
    # --------------------------------------------------------
    # DOWNLOADING
    # --------------------------------------------------------
    if status == "downloading":
           try:
               percent_str = d.get("_percent_str")
               if not percent_str:
                   return
               clean_percent = re.sub(
                   r"\x1b\[[0-9;]*m",
                   "",
                   percent_str
               )
               percent = int(
                   float(
                       clean_percent
                       .replace("%", "")
                       .strip()
                   )
               )
               if percent == last_percent:
                   return
               last_percent = percent
               title = short_title(
            d.get("info_dict", {}).get("title", "Unknown")
               )
               speed = format_speed(
            d.get("speed")
               )
               eta = format_eta(
            d.get("eta")
               )
               sys.stdout.write(
                   f"\r[{current_index:02d}/{total_items:02d}] "
                   f"{percent:3d}% "
                   f"{title} "
                   f"({speed}, ETA {eta})"
               )
               sys.stdout.flush()
           except Exception as e:
               debug_log(
                   "progress_hook error:",
                   repr(e)
               )
    # --------------------------------------------------------
    # FINISHED CURRENT VIDEO
    # --------------------------------------------------------
    elif status == "finished":
           title = short_title(
            d.get("info_dict", {}).get("title", "Unknown")
           )
           sys.stdout.write(
               f"\r[{current_index:02d}/{total_items:02d}] "
               f"100% "
               f"{title}\n"
           )
           sys.stdout.flush()
           # current_index += 1
           last_percent = -1
# ============================================================
# YT-DLP HELPERS
# ============================================================
def get_info(url, playlist_limit=None):
    """
    Retrieve metadata without downloading.
    """
    debug_log(
           "get_info()",
            url,
            playlist_limit
    )
    opts = {
           "quiet": not DEBUG,
           "extract_flat": True,
           "remote_components": [
               "ejs:github"
           ]
    }
    if playlist_limit:
           opts["playlist_items"] = (
            playlist_limit
           )
    with YoutubeDL(opts) as ydl:
           return ydl.extract_info(
            url,
            download=False
           )
def get_base_opts(download_dir):
    """
    Build common yt-dlp options
    shared by all download modes.
    """
    return {
           "ffmpeg_location": str(FFMPEG_DIR),
           "ignoreerrors": True,
           "quiet": not DEBUG,
           "no_warnings": not DEBUG,
           "progress_hooks": [
               progress_hook
           ],
           "remote_components": [
               "ejs:github"
           ],
           "socket_timeout": 30,
           "retries": 10,
           "fragment_retries": 10,
           "outtmpl": str(
        download_dir /
               "%(playlist_title|Single Video)s" /
               "%(playlist_index|)s%(playlist_index& - )s%(id)s - %(title).80s.%(ext)s"
           ),
    }
def get_mode_opts(mode):
    """
    Return mode-specific yt-dlp options.
    """
    if mode == "1":
           return {
               "format": "bestvideo+bestaudio/best",
               "merge_output_format": "mp4"
           }
    elif mode == "2":
           return {
               "format": "bestvideo[height<=1080]+bestaudio/best",
               "merge_output_format": "mp4"
           }
    elif mode == "3":
           return {
               "format": "bestvideo[height<=720]+bestaudio/best",
               "merge_output_format": "mp4"
           }
    elif mode == "4":
           return {
               "format": "bestaudio/best",
               "postprocessors": [
                   {
                       "key": "FFmpegExtractAudio",
                       "preferredcodec": "mp3",
                       "preferredquality": "0",
                   }
               ]
           }
    elif mode == "5":
           return {
               "format": "bestaudio[ext=m4a]/bestaudio",
               "postprocessors": [
                   {
                       "key": "FFmpegExtractAudio",
                       "preferredcodec": "m4a",
                   }
               ]
           }
    elif mode == "6":
           return {
               "format": "bestaudio"
           }
    raise ValueError(
           f"Invalid mode: {mode}"
    )
def build_opts(mode, download_dir):
    """
    Merge base options and mode options
    into final yt-dlp configuration.
    """
    opts = get_base_opts(
        download_dir
    )
    opts.update(
           get_mode_opts(mode)
    )
    debug_log(
           "Download mode:",
        mode
    )
    debug_log(
           "Format:",
           opts.get("format")
    )
    debug_log(
           "Postprocessors:",
           opts.get("postprocessors")
    )
    return opts
def show_formats(url):
    """
    Display all formats supported by YouTube.
    """
    print("\nAvailable formats:\n")
    subprocess.run([
           str(BASE_DIR / ".ytenv" / "bin" / "yt-dlp"),
           "-F",
url
    ])
# ============================================================
# MENU FUNCTIONS
# ============================================================
def get_download_mode():
    """
    Main format selection menu.
    """
    print("""
=================================================
1. MP4 Best Quality
2. MP4 1080p
3. MP4 720p
4. MP3
5. M4A (Recommended)
6. Original Audio (Best Quality)
7. Show Available Formats
0. Quit
=================================================
""")
    return ask("Choose: ").strip()
def get_playlist_download_limit(allow_all=True):
    """
    Playlist selection menu.
    Returns:
           None      -> ALL
           "1"       -> first video
           "1:20"    -> first 20 videos
           "2,4,9"   -> selected videos
    """
    print("\nPlaylist Download Options")
    print("1. First video only")
    if allow_all:
           print("2. Download ALL")
           print("3. First N videos")
           print("4. Select specific videos/ranges (2,4,5-10,20)")
           print("0. Quit")
    else:
           print("2. First N videos")
           print("3. Select specific videos/ranges (2,4,5-10,20)")
           print("0. Quit")
    choice = ask("\nChoose: ").strip()
    if allow_all:
           if choice == "1":
               return "1"
           elif choice == "2":
               return None
           elif choice == "3":
               n = ask(
                   "First N videos (max 50): "
               ).strip()
               if n.isdigit():
                   return f"1:{min(int(n),50)}"
           elif choice == "4":
               return ask(
                   "Video numbers: "
               ).strip()
    else:
           if choice == "1":
               return "1"
           elif choice == "2":
               n = ask(
                   "First N videos (max 50): "
               ).strip()
               if n.isdigit():
                   return f"1:{min(int(n),50)}"
           elif choice == "3":
               items = ask("Video numbers: ").strip()
               if not allow_all:
                   count = len(
                       [x for x in items.split(",") if x.strip()]
                   )
                   if count > 50:
                       print("\nMix playlist: maximum 50 videos.")
                       return None
               return items
           elif choice == "0":
               return None
    return None
def process_multi_video(urls):
    global total_items
    global current_index
    global last_percent
    total_items = len(urls)
    current_index = 1
    last_percent = -1
    print(f"\nDetected {total_items} videos")
    mode = get_download_mode()
    if mode == "7":
           show_formats(urls[0])
           return
    download_dir = create_download_dir()
    opts = build_opts(
           mode,
           download_dir
    )
    try:
           with YoutubeDL(opts) as ydl:
               for url in urls:
                   ydl.download([url])
                   current_index += 1
           generate_playlist_reports()
    except Exception as e:
           show_error(f"DOWNLOAD FAILED\n\n{e}")

# ============================================================
# LOCAL VIDEO -> MP3 CONVERSION
# ============================================================

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv",
    ".wmv", ".m4v", ".mpeg", ".mpg", ".3gp", ".ts",
    ".mts", ".m2ts", ".ogv", ".vob"
}


def get_ffmpeg_executable():
    """
    Resolve the FFmpeg executable from the bundled yt_tools folder.
    """
    executable_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    executable = FFMPEG_DIR / executable_name

    if not executable.is_file():
        raise FileNotFoundError(
            f"FFmpeg executable not found: {executable}"
        )

    return executable


def scan_video_folder(folder, recursive=False):
    """
    Return supported video files from a folder.
    """
    iterator = folder.rglob("*") if recursive else folder.iterdir()

    return sorted(
        (
            item for item in iterator
            if item.is_file()
            and item.suffix.lower() in VIDEO_EXTENSIONS
        ),
        key=lambda item: str(item).lower()
    )


def collect_local_video_files(paths):
    """
    Validate local paths and expand folders into video file lists.
    """
    valid_files = []
    folders = []

    for raw_path in paths:
        path = Path(clean_local_path(raw_path)).expanduser()

        if not path.exists():
            show_error(f"Local path does not exist:\n{path}")
            return None

        if path.is_file():
            if path.suffix.lower() not in VIDEO_EXTENSIONS:
                show_error(
                    "Unsupported video file:\n"
                    f"{path}\n\n"
                    f"Supported extensions: {', '.join(sorted(VIDEO_EXTENSIONS))}"
                )
                return None

            valid_files.append(path.resolve())

        elif path.is_dir():
            folders.append(path.resolve())

        else:
            show_error(f"Unsupported local input:\n{path}")
            return None

    if folders:
        print("\nFolder scan options")
        print("1. Current folder only")
        print("2. Include subfolders")

        choice = ask("\nChoose: ").strip()
        if choice not in ("1", "2"):
            show_error("Invalid folder scan option.")
            return None

        recursive = choice == "2"

        for folder in folders:
            found = scan_video_folder(folder, recursive=recursive)
            debug_log(
                "Folder scan:",
                folder,
                "recursive:",
                recursive,
                "videos:",
                len(found)
            )
            valid_files.extend(found)

    # Deduplicate while preserving order.
    unique_files = []
    seen = set()

    for file in valid_files:
        resolved = file.resolve()
        key = str(resolved).casefold()

        if key not in seen:
            seen.add(key)
            unique_files.append(resolved)

    if not unique_files:
        show_error("No supported video files found.")
        return None

    return unique_files


def get_mp3_bitrate():
    """
    Ask for the target MP3 bitrate.
    """
    print("\nMP3 Bitrate")
    print("1. 128 kbps")
    print("2. 192 kbps")
    print("3. 320 kbps")

    choices = {
        "1": "128k",
        "2": "192k",
        "3": "320k",
    }

    while True:
        choice = ask("\nChoose: ").strip()

        if choice in choices:
            return choices[choice]

        print("Invalid choice. Select 1, 2 or 3.")


def convert_to_mp3(input_file, bitrate, ffmpeg_executable, output_dir):
    """
    Convert one local video file to MP3.
    The source file is never modified.
    Existing output files are not overwritten.
    """
    output_file = output_dir / f"{input_file.stem}.mp3"

    if output_file.exists():
        print(f"\nSKIPPED (output already exists): {output_file.name}")
        debug_log("Conversion skipped; output exists:", output_file)
        return "skipped"

    command = [
        str(ffmpeg_executable),
        "-hide_banner",
        "-loglevel", "error",
        "-stats",
        "-n",
        "-i", str(input_file),
        "-map", "0:a:0",
        "-vn",
        "-codec:a", "libmp3lame",
        "-b:a", bitrate,
        "-map_metadata", "0",
        str(output_file),
    ]

    print(f"\nConverting: {input_file.name}")
    debug_log("FFmpeg command:", command)

    try:
        result = subprocess.run(command, check=False)

        if result.returncode == 0 and output_file.is_file():
            print(f"SUCCESS: {output_file.name}")
            debug_log("Conversion output:", output_file)
            return "success"

        # Remove incomplete output if FFmpeg created one before failing.
        if output_file.exists():
            output_file.unlink()

        print(f"FAILED: {input_file.name}")
        debug_log("FFmpeg return code:", result.returncode)
        return "failed"

    except Exception as e:
        if output_file.exists():
            output_file.unlink()

        print(f"FAILED: {input_file.name}")
        debug_log("Conversion exception:", repr(e))
        return "failed"


def process_video_conversion(paths):
    """
    Convert one or more local video files to MP3.
    Uses the same timestamped DOWNLOAD_DIR as URL downloads.
    """
    global total_items
    global current_index
    global last_percent

    files = collect_local_video_files(paths)
    if not files:
        return

    total_items = len(files)
    current_index = 1
    last_percent = -1

    print(f"\nDetected {total_items} video file(s)")

    bitrate = get_mp3_bitrate()

    try:
        ffmpeg_executable = get_ffmpeg_executable()
    except FileNotFoundError as e:
        show_error(str(e))
        debug_log("FFmpeg resolution error:", repr(e))
        return

    # Reuse the existing timestamped output directory.
    output_dir = create_download_dir()

    debug_log("CONVERT START")
    debug_log("Input files:", files)
    debug_log("Bitrate:", bitrate)
    debug_log("FFmpeg:", ffmpeg_executable)
    debug_log("Output dir:", output_dir)

    results = {
        "success": 0,
        "failed": 0,
        "skipped": 0,
    }

    for index, input_file in enumerate(files, start=1):
        print(f"\n[{index:02d}/{total_items:02d}]")
        result = convert_to_mp3(
            input_file,
            bitrate,
            ffmpeg_executable,
            output_dir
        )
        results[result] += 1

    print("\n" + "=" * 50)
    print("CONVERSION SUMMARY")
    print("=" * 50)
    print(f"Successful : {results['success']}")
    print(f"Failed     : {results['failed']}")
    print(f"Skipped    : {results['skipped']}")
    print(f"Output     : {output_dir}")
    print("=" * 50)

    debug_log("CONVERT END:", results)

# ============================================================
# MAIN
# ============================================================
def classify_urls(urls):
    """
    Phân loại URL / Split URLs into:
    - playlist URLs
    - standalone video URLs
    """
    playlist_urls = []
    video_urls = []
    for url in urls:
           if url_has_playlist(url):
               playlist_urls.append(url)
           else:
               video_urls.append(url)
    return playlist_urls, video_urls
def validate_url_groups(playlist_urls, video_urls):
    """
    Tách validate input / Validate supported URL combinations.
    Rules:
    - 1 playlist only
    - OR multiple standalone videos
    """
    playlist_count = len(
playlist_urls
    )
    video_count = len(
        video_urls
    )
    if playlist_count > 1:
           show_error(
               f"\nDetected:"
               f"\n{playlist_count} playlists"
               f"\n{video_count} videos"
               f"\n\nOnly one playlist can be processed at a time."
           )
           return False
    if playlist_count == 1 and video_count > 0:
           show_error(
               f"\nDetected:"
               f"\n{playlist_count} playlist"
               f"\n{video_count} videos"
               f"\n\nCannot mix playlists and standalone videos."
               f"\nPlease process them separately."
           )
           return False
    return True
def handle_playlist(url):
    """
    Detect playlist type and ask user for download scope.
    Returns:
           playlist_limit
    """
    try:
           temp_info = get_info(
            url,
               "1"
           )
    except DownloadError as e:
           show_error(
               f"Cannot access playlist.\n\n{e}"
           )
           return None
    is_mix = (
           temp_info.get("id", "")
           .startswith("RD")
    )
    print("\nPlaylist detected from URL")
    if not is_mix:
           try:
               full_info = get_info(url)
               print(
                   f"Videos : "
                   f"{len(full_info.get('entries', []))}"
               )
           except Exception as e:
               debug_log(
                   "Failed to get playlist count:",
                   e
               )
    if is_mix:
           print("\nYouTube Mix detected")
           print(
               "Download ALL disabled."
           )
    playlist_limit = (
           get_playlist_download_limit(
            allow_all=not is_mix
           )
    )
    debug_log(
           "Playlist limit:",
           playlist_limit
    )
    return playlist_limit
def get_media_info(url, playlist_limit):
    """
    Retrieve metadata and handle errors.
    """
    try:
           return get_info(
            url,
            playlist_limit
           )
    except DownloadError as e:
           show_error(
               f"Failed to read URL.\n\n{e}"
           )
           return None
def download_media(url, mode, playlist_limit):
    """
    Execute download.
    """
    global current_index
    global last_percent
    # reset progress state
    current_index = 1
    last_percent = -1
    download_dir = (
           create_download_dir()
    )
    opts = build_opts(
mode,
           download_dir
    )
    if playlist_limit:
           opts["playlist_items"] = (
            playlist_limit
           )
    print("\nStarting download...\n")
    # --------------------------------------------------------
    # DEBUG DOWNLOAD INFO
    # --------------------------------------------------------
    debug_log(
           "DOWNLOAD START"
    )
    debug_log(
           "URL:",
url
    )
    debug_log(
           "Mode:",
        mode
    )
    debug_log(
           "Playlist Limit:",
            playlist_limit
    )
    debug_log(
           "Download Dir:",
           download_dir
    )
    debug_log(
           "Options:",
           opts
    )
    try:
           with YoutubeDL(opts) as ydl:
               result = ydl.download(
                   [url]
               )
           generate_playlist_reports()
           debug_log(
               "Playlist reports generated"
           )
           debug_log(
               "DOWNLOAD END",
               result
           )
    except Exception as e:
           show_error(
               f"DOWNLOAD FAILED\n\n{e}"
           )
           debug_log(
               "DOWNLOAD EXCEPTION",
               repr(e)
           )
def show_media_info(info):
    """
    Display media information and update total_items.
    """
    global total_items
    # --------------------------------------------------------
    # DEBUG METADATA
    # --------------------------------------------------------
    debug_log(
           "Info type:",
        info.get("_type")
    )
    debug_log(
           "Title:",
        info.get("title")
    )
    debug_log(
           "ID:",
        info.get("id")
    )
    debug_log(
           "Extractor:",
        info.get("extractor")
    )
    debug_log(
           "Extractor Key:",
        info.get("extractor_key")
    )
    debug_log(
           "Webpage URL:",
        info.get("webpage_url")
    )
    # --------------------------------------------------------
    # PLAYLIST
    # --------------------------------------------------------
    if is_playlist(info):
           total_items = len(
            info.get("entries", [])
           )
           print("\nPlaylist detected")
           print(f"Title  : {info.get('title')}")
           print(f"Videos : {total_items}")
           debug_log(
               "Playlist Entries:",
               total_items
           )
    # --------------------------------------------------------
    # SINGLE VIDEO
    # --------------------------------------------------------
    else:
           total_items = 1
           debug_log(
               "Single Media"
           )
def main():
    inputs = get_inputs()

    if not inputs:
        show_error("No URL or Local Path entered.")
        return

    url_inputs = []
    path_inputs = []

    for value in inputs:
        input_type = classify_input(value)

        if input_type == "url":
            url_inputs.append(normalize_input(value))
        else:
            path_inputs.append(value)

    # A single run must contain URLs only OR local paths only.
    # Mixed input is a fatal validation error: do not pause or continue.
    if url_inputs and path_inputs:
        print("\n" + "=" * 60)
        print("ERROR: Mixed input types detected!")
        print("\nDetected:")
        print(f"  - URLs       : {len(url_inputs)}")
        print(f"  - Local Paths: {len(path_inputs)}")
        print("\nDownload and Convert cannot be processed")
        print("in the same session.")
        print("\nPlease restart and enter only one input type.")
        print("=" * 60)
        print("\nExiting VideoDownloader...")
        raise SystemExit(1)

    # Local paths always use the Video -> MP3 conversion workflow.
    if path_inputs:
        process_video_conversion(path_inputs)
        return

    # URL workflow below remains the existing Download workflow.
    urls = url_inputs

    playlist_urls, video_urls = classify_urls(urls)

    if not validate_url_groups(
        playlist_urls,
        video_urls
    ):
        return

    if len(video_urls) > 1:
        process_multi_video(video_urls)
        return

    url = (
        playlist_urls[0]
        if playlist_urls
        else video_urls[0]
    )

    playlist_limit = None

    if url_has_playlist(url):
        playlist_limit = (
            handle_playlist(url)
        )

    info = get_media_info(
        url,
        playlist_limit
    )

    if not info:
        return

    show_media_info(info)

    mode = get_download_mode()

    if mode == "7":
        show_formats(url)
        return

    download_media(
        url,
        mode,
        playlist_limit
    )

    print("\nDone!")

# ============================================================
# ENTRY POINT
# ============================================================
if __name__ == "__main__":
    if DEBUG:
           show_environment()
    while True:
           try:
               main()
           except KeyboardInterrupt:
               print("\n\nBye!")
               break
           print("\n" + "=" * 50)
           print("Ready for next download")
           print("=" * 50 + "\n")
