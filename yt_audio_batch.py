#!/usr/bin/env python3
"""
yt_audio_batch.py

Reads a list of YouTube (or any yt-dlp supported) URLs from a text file
(one per line), downloads the best audio (format 251 / m4a) for each,
and uses ffmpeg to attach a thumbnail as cover art on the m4a file.

Two modes:
  Mode 1 (default): use ONE thumbnail image for every video.
  Mode 2: use SERIAL thumbnails (pic1.ext, pic2.ext, pic3.ext, ...) matched
          to each URL by its line number in the links file.

Usage:
    # Mode 1: single thumbnail for all videos
    python yt_audio_batch.py links.txt
    python yt_audio_batch.py links.txt -p pic.webp -o "Downloads"

    # Mode 2: serial thumbnails, one per video (pic1.webp, pic2.jpg, ...)
    python yt_audio_batch.py links.txt -m 2
    python yt_audio_batch.py links.txt -m 2 --pic-dir thumbnails --pic-prefix pic

Requirements (must be installed and on PATH):
    - yt-dlp
    - ffmpeg
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def check_dependencies():
    missing = [tool for tool in ("yt-dlp", "ffmpeg") if shutil.which(tool) is None]
    if missing:
        print(f"Error: missing required tool(s): {', '.join(missing)}")
        print("Install them and make sure they're on your PATH, then try again.")
        sys.exit(1)


def run(cmd, **kwargs):
    """Run a subprocess command, raising on failure."""
    result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(cmd)}\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
        )
    return result


def sanitize_filename(name: str) -> str:
    invalid = '<>:"/\\|?*'
    for ch in invalid:
        name = name.replace(ch, "_")
    return name.strip()


def get_title(url: str) -> str:
    result = run(["yt-dlp", "--get-title", url])
    return result.stdout.strip()


def download_audio(url: str, dest: Path) -> Path:
    """Download format 251 audio as m4a into dest, return path to the file."""
    out_template = str(dest / "song.%(ext)s")
    run([
        "yt-dlp",
        "-f", "251",
        "-x", "--audio-format", "m4a",
        "-o", out_template,
        url,
    ])
    audio_file = dest / "song.m4a"
    if not audio_file.exists():
        # fallback: find whatever was produced
        candidates = list(dest.glob("song.*"))
        if not candidates:
            raise RuntimeError("Audio download did not produce a file.")
        audio_file = candidates[0]
    return audio_file


def find_serial_pic(pic_dir: Path, prefix: str, index: int) -> Path:
    """Find a file like pic1.webp, pic1.jpg, etc. for the given 1-based index."""
    matches = list(pic_dir.glob(f"{prefix}{index}.*"))
    if not matches:
        raise RuntimeError(
            f"No thumbnail found for index {index} (expected a file like '{prefix}{index}.<ext>' in {pic_dir})."
        )
    if len(matches) > 1:
        print(f"Warning: multiple files match '{prefix}{index}.*', using {matches[0].name}")
    return matches[0]


def attach_thumbnail(audio_file: Path, pic_file: Path, output_file: Path):
    run([
        "ffmpeg", "-y",
        "-i", str(audio_file),
        "-i", str(pic_file),
        "-c:a", "copy",
        "-c:v", "mjpeg",
        "-disposition:v", "attached_pic",
        str(output_file),
    ])


def process_url(url: str, index: int, out_dir: Path, args):
    url = url.strip()
    if not url:
        return
    print(f"\n=== Processing #{index}: {url} ===")

    # Resolve which thumbnail to use, depending on mode
    try:
        if args.mode == 1:
            pic_file = Path(args.pic)
        else:
            pic_file = find_serial_pic(Path(args.pic_dir), args.pic_prefix, index)
    except RuntimeError as e:
        print(f"Failed to resolve thumbnail, skipping URL.\n{e}")
        return

    try:
        title = get_title(url)
    except RuntimeError as e:
        print(f"Failed to get title, skipping URL.\n{e}")
        return

    safe_title = sanitize_filename(title) or "output"
    final_path = out_dir / f"{safe_title}.m4a"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        try:
            print("Downloading audio...")
            audio_file = download_audio(url, tmp_dir)

            print(f"Attaching thumbnail ({pic_file.name}) with ffmpeg...")
            attach_thumbnail(audio_file, pic_file, final_path)

            print(f"Done -> {final_path}")
        except RuntimeError as e:
            print(f"Failed processing {url}:\n{e}")


def main():
    parser = argparse.ArgumentParser(description="Batch download audio + attach thumbnail via yt-dlp/ffmpeg")
    parser.add_argument("links_file", help="Text file with one URL per line")
    parser.add_argument("-o", "--output", default="output", help="Output directory (default: ./output)")
    parser.add_argument(
        "-m", "--mode", type=int, choices=[1, 2], default=1,
        help="Mode 1: use a single thumbnail (--pic) for all videos. "
             "Mode 2: use serial thumbnails (pic1.ext, pic2.ext, ...) matched to each URL's line number."
    )
    parser.add_argument("-p", "--pic", default="pic.webp", help="[Mode 1] Path to the single thumbnail image (default: pic.webp)")
    parser.add_argument("--pic-dir", default=".", help="[Mode 2] Directory containing pic1.ext, pic2.ext, ... (default: current dir)")
    parser.add_argument("--pic-prefix", default="pic", help="[Mode 2] Filename prefix before the number (default: 'pic')")
    args = parser.parse_args()

    check_dependencies()

    links_path = Path(args.links_file)
    if not links_path.exists():
        print(f"Error: file not found: {links_path}")
        sys.exit(1)

    if args.mode == 1:
        pic_file = Path(args.pic)
        if not pic_file.exists():
            print(f"Error: thumbnail file not found: {pic_file}")
            sys.exit(1)
    else:
        pic_dir = Path(args.pic_dir)
        if not pic_dir.is_dir():
            print(f"Error: thumbnail directory not found: {pic_dir}")
            sys.exit(1)

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    urls = [line.strip() for line in links_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not urls:
        print("No URLs found in the file.")
        sys.exit(1)

    if args.mode == 1:
        print(f"Mode 1: single thumbnail. Found {len(urls)} URL(s). Output dir: {out_dir.resolve()}. Thumbnail: {Path(args.pic).resolve()}")
    else:
        print(f"Mode 2: serial thumbnails. Found {len(urls)} URL(s). Output dir: {out_dir.resolve()}. Pic dir: {Path(args.pic_dir).resolve()} (prefix '{args.pic_prefix}')")

    for i, url in enumerate(urls, start=1):
        process_url(url, i, out_dir, args)

    print("\nAll done.")


if __name__ == "__main__":
    main()