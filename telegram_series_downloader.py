#!/usr/bin/env python3
"""
Telegram Series & Movie Downloader

Monitors designated Telegram channels for media releases, downloads files
using parallel MTProto connections (FastTelethon + tgcrypto), deduplicates
episodes against existing libraries, and organizes files into season folders.
Includes network-safety guardrails to restrict downloads to specific Wi-Fi SSIDs.
"""

import sys
import os
import json
import re
import time
import asyncio
import subprocess
import shutil
import argparse
from datetime import datetime

# Default configuration paths
DEFAULT_CONFIG_LOCATIONS = [
    "config.json",
    os.path.expanduser("~/.config/telegram-tv-downloader/config.json"),
    os.path.expanduser("~/.config/telegram_series_config.json")
]

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v"}

# Regex patterns for season/episode parsing
EPISODE_RE = re.compile(r"[sS](\d{1,2})[eE](\d{1,3})")
ALT_EPISODE_RE = re.compile(r"^[sS](\d{1,2})\s+(\d{1,3})\s*[-:\u2013\u2014]?\s*(.+)$")


def normalize_key(name):
    """Return lowercase alphanumeric key for fuzzy show name matching."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def show_episode_key(filename):
    """
    Extract (show_key, season, episode) from filename.
    Supports standard S01E02 format and alternative 'S1 01 - Title' formats.
    Returns None for movies or non-episodic files.
    """
    m = EPISODE_RE.search(filename)
    if m:
        show = normalize_key(clean_title_part(filename[:m.start()]))
        return (show, int(m.group(1)), int(m.group(2)))
    m = ALT_EPISODE_RE.match(filename)
    if m:
        show = normalize_key(os.path.splitext(m.group(3))[0])
        return (show, int(m.group(1)), int(m.group(2)))
    return None


def _norm_ssid(s):
    """Normalize SSID string to handle curly vs straight apostrophes and case."""
    return s.lower().replace("\u2019", "'").replace("\u2018", "'")


def clean_title_part(raw):
    """Clean release group tags and channel prefixes from show/movie titles."""
    s = raw
    # Strip channel prefixes: @Channel. or @Uploader.
    s = re.sub(r"^@[^.\s]+\.\s*", "", s)
    # Strip bracketed channel/tag prefixes like [@ChannelName]
    s = re.sub(r"\[@[^\]]*™?\]", "", s)
    # Strip channel identifiers
    s = re.sub(r"^[A-Z0-9_-]+-CHANNEL[\s._]*", "", s, flags=re.IGNORECASE)
    # Strip generic bracketed release tags like [DFBC] or [TGx]
    s = re.sub(r"^\[[^\]]*\]\s*[._-]*\s*", "", s)
    # Replace dots and underscores with spaces
    s = re.sub(r"[._]+", " ", s).strip()
    return " ".join(s.split())


def movie_title(filename):
    """Extract clean movie title by removing year and release tags."""
    base = os.path.splitext(os.path.basename(filename))[0]
    base = re.sub(r"^@[^.]*\.", "", base)
    m = re.search(r"(?:\(\s*(?:19|20)\d{2}\s*\)|\.(?:19|20)\d{2}\b)", base)
    if m:
        base = base[:m.start()]
    return clean_title_part(base)


def library_episode_index(tv_root, movies_root, staging_dir):
    """
    Scan library roots and return:
    1. index: Map of (show_key, season, episode) -> filename
    2. names: Set of all existing video filenames
    """
    index = {}
    names = set()
    roots = [tv_root, movies_root]
    staging_abs = os.path.abspath(staging_dir)

    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, _, files in os.walk(root):
            if os.path.abspath(dirpath).startswith(staging_abs):
                continue
            for fn in files:
                if os.path.splitext(fn)[1].lower() not in VIDEO_EXTENSIONS:
                    continue
                names.add(fn)
                k = show_episode_key(fn)
                if k:
                    index.setdefault(k, fn)
    return index, names


def load_config(custom_path=None):
    """Load configuration from custom path or standard locations."""
    paths = [custom_path] if custom_path else DEFAULT_CONFIG_LOCATIONS
    for p in paths:
        if p and os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


def load_history(history_path):
    """Load download history ledger."""
    if history_path and os.path.exists(history_path):
        try:
            with open(history_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"downloaded_messages": [], "downloaded_files": []}


def save_history(history_path, hist):
    """Persist download history ledger."""
    if not history_path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(history_path)), exist_ok=True)
    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(hist, f, indent=2)


def active_ssid():
    """Query NetworkManager for active Wi-Fi SSID on Linux."""
    try:
        res = subprocess.run(
            ["nmcli", "-t", "-f", "NAME,DEVICE", "con", "show", "--active"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10
        )
        for line in res.stdout.splitlines():
            if ":" in line:
                name, dev = line.rsplit(":", 1)
                if dev.strip() == "wlan0":
                    return name.strip()
    except Exception:
        pass
    return None


def check_and_switch_hotspot(target_ssid, allowed_ssids=None, timeout=15):
    """
    Verify if active Wi-Fi matches allowed SSIDs.
    Attempts to reconnect if profile exists.
    """
    allowed = list(dict.fromkeys([target_ssid] + (allowed_ssids or [])))
    print(f"[*] Checking network: target '{target_ssid}' (allowed: {allowed})...")

    current = active_ssid()
    print(f"[*] Active SSID: '{current}'")
    if current and any(_norm_ssid(current) == _norm_ssid(a) for a in allowed):
        print(f"[✓] Connected to allowed network '{current}'")
        return True

    print(f"[*] Attempting switch to '{target_ssid}' via nmcli...")
    try:
        subprocess.run(
            ["nmcli", "dev", "wifi", "connect", target_ssid],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15
        )
    except Exception as e:
        print(f"[!] nmcli connect error: {e}")

    time.sleep(timeout)
    current = active_ssid()
    if current and any(_norm_ssid(current) == _norm_ssid(a) for a in allowed):
        print(f"[✓] Switched to '{current}'")
        return True

    print(f"[X] Active SSID '{current}' does NOT match allowed network '{target_ssid}'.")
    return False


def organize_downloads(staging_dir, tv_root, movies_root):
    """
    Move completed downloads from staging directory into structured library:
    - TV shows: <tv_root>/<Show Name>/Season <NN>/<filename>
    - Movies: <movies_root>/<Movie Title>/<filename>
    """
    if not os.path.exists(staging_dir):
        return 0

    os.makedirs(tv_root, exist_ok=True)
    os.makedirs(movies_root, exist_ok=True)

    existing = {}
    if os.path.isdir(tv_root):
        for name in os.listdir(tv_root):
            if os.path.isdir(os.path.join(tv_root, name)):
                existing[normalize_key(name)] = name

    moved = 0
    for fn in sorted(os.listdir(staging_dir)):
        src = os.path.join(staging_dir, fn)
        if not os.path.isfile(src) or os.path.splitext(fn)[1].lower() not in VIDEO_EXTENSIONS:
            continue

        key = show_episode_key(fn)
        if key:
            show_norm, season, _ = key
            show_name = next(
                (real for nk, real in existing.items() if nk.startswith(show_norm) or show_norm.startswith(nk)),
                None
            )
            if not show_name:
                m = EPISODE_RE.search(fn)
                if m:
                    show_name = clean_title_part(fn[:m.start()])
                else:
                    am = ALT_EPISODE_RE.match(fn)
                    if am:
                        title = re.sub(r"\[[^\]]*\]", "", am.group(3))
                        show_name = clean_title_part(os.path.splitext(title)[0])
            dest = os.path.join(tv_root, show_name, f"Season {season:02d}")
        else:
            dest = os.path.join(movies_root, movie_title(fn))

        os.makedirs(dest, exist_ok=True)
        if key:
            existing[show_norm] = show_name

        shutil.move(src, os.path.join(dest, fn))
        print(f"[✓] Organized: {fn} -> {dest}")
        moved += 1

    if moved:
        print(f"[*] Organized {moved} file(s) into the library.")
    return moved


async def download_media(cfg, skip_hotspot_check=False, query=None, limit=0):
    hotspot_ssid = cfg.get("hotspot_ssid")
    allowed_ssids = cfg.get("hotspot_ssids") or []

    # Network guardrail check
    if hotspot_ssid and not skip_hotspot_check:
        connected = check_and_switch_hotspot(hotspot_ssid, allowed_ssids=allowed_ssids)
        if not connected:
            print(f"[ABORT] Not connected to allowed network '{hotspot_ssid}'. Aborting download to protect mobile data.")
            sys.exit(1)
    else:
        if skip_hotspot_check:
            print("[*] Skipping network check (--skip-hotspot-check flag used).")
        else:
            print("[*] No hotspot SSID configured; proceeding without network guardrail.")

    # Telethon and acceleration engine setup
    from telethon import TelegramClient
    from telethon.errors import FileReferenceExpiredError

    try:
        from FastTelethonhelper import download_file as fast_download_file
        fast_engine_available = True
        print("[⚡] FastTelethon + tgcrypto multi-connection engine: ENABLED")
    except ImportError:
        fast_engine_available = False
        print("[*] FastTelethonhelper not found. Standard Telethon engine: ENABLED")

    api_id = cfg.get("api_id")
    api_hash = cfg.get("api_hash")
    channel_ref = cfg.get("channel")
    staging_dir = cfg.get("target_dir", os.path.expanduser("./downloads/staging"))
    tv_root = cfg.get("tv_root", os.path.expanduser("./media/TV Series"))
    movies_root = cfg.get("movies_root", os.path.expanduser("./media/Movies"))
    session_path = cfg.get("session_path", "telegram_session")
    history_path = cfg.get("history_path", "download_history.json")

    os.makedirs(staging_dir, exist_ok=True)
    history = load_history(history_path)
    library_eps, library_fnames = library_episode_index(tv_root, movies_root, staging_dir)
    seen_channel_eps = set()

    print("[*] Connecting to Telegram...")
    client = TelegramClient(session_path, api_id, api_hash)
    await client.start()

    try:
        channel = await client.get_entity(channel_ref)
        print(f"[*] Connected to Channel: '{getattr(channel, 'title', channel_ref)}'")
    except Exception as e:
        print(f"[!] Failed to access channel '{channel_ref}': {e}")
        await client.disconnect()
        sys.exit(1)

    print("[*] Scanning channel for new media...")
    new_downloads_count = 0
    total_bytes_downloaded = 0

    channel_messages = [msg async for msg in client.iter_messages(channel, limit=500)]

    # Collect 1080p+ available files to prioritize higher quality over 720p
    channel_1080p_eps = set()
    channel_1080p_movies = set()
    for m in channel_messages:
        if not m.media:
            continue
        doc_m = getattr(m.media, "document", None)
        fn_m = None
        if doc_m:
            for attr in getattr(doc_m, "attributes", []):
                if getattr(attr, "file_name", None):
                    fn_m = attr.file_name
                    break
        if fn_m:
            fn_m_lower = fn_m.lower()
            if any(res in fn_m_lower for res in ["1080p", "1080i", "2160p", "4k", "uhd"]):
                k = show_episode_key(fn_m)
                if k:
                    channel_1080p_eps.add(k)
                else:
                    channel_1080p_movies.add(movie_title(fn_m))

    for msg in channel_messages:
        if limit > 0 and new_downloads_count >= limit:
            print(f"[*] Reached requested download limit ({limit}). Stopping scan.")
            break

        if not msg.media:
            continue

        doc = getattr(msg.media, "document", None)
        filename = None
        if doc:
            for attr in getattr(doc, "attributes", []):
                fn = getattr(attr, "file_name", None)
                if fn:
                    filename = fn
                    break

        if not filename:
            ext = ".mp4"
            filename = f"media_msg_{msg.id}{ext}"

        _, ext = os.path.splitext(filename)
        if ext.lower() not in VIDEO_EXTENSIONS:
            continue

        # Quality preference: 1080p preferred over 720p when 1080p is available
        ep_key = show_episode_key(filename)
        if "720p" in filename.lower():
            has_1080p = False
            if ep_key and ep_key in channel_1080p_eps:
                has_1080p = True
            elif ep_key is None and movie_title(filename) in channel_1080p_movies:
                has_1080p = True

            if has_1080p:
                print(f"[*] Skipping 720p file (1080p version available): {filename}")
                continue

        # Episode-level deduplication
        if ep_key:
            if ep_key in library_eps:
                print(f"[*] Episode already in library ({library_eps[ep_key]}), skipping: {filename}")
                if msg.id not in history["downloaded_messages"]:
                    history["downloaded_messages"].append(msg.id)
                save_history(history_path, history)
                continue
            if ep_key in seen_channel_eps:
                print(f"[*] Newer copy of same episode already queued, skipping: {filename}")
                if msg.id not in history["downloaded_messages"]:
                    history["downloaded_messages"].append(msg.id)
                save_history(history_path, history)
                continue
            seen_channel_eps.add(ep_key)

        # Movie deduplication
        if ep_key is None and filename in library_fnames:
            print(f"[*] File already exists in library, skipping: {filename}")
            if msg.id not in history["downloaded_messages"]:
                history["downloaded_messages"].append(msg.id)
            save_history(history_path, history)
            continue

        # Query filter
        if query:
            msg_text = msg.message or ""
            if query.lower() not in filename.lower() and query.lower() not in msg_text.lower():
                continue

        target_path = os.path.join(staging_dir, filename)
        expected_size = doc.size if doc else 0

        if os.path.exists(target_path):
            local_size = os.path.getsize(target_path)
            if local_size > 0 and expected_size > 0 and local_size >= expected_size:
                print(f"[*] File already complete in staging, logging: {filename}")
                history["downloaded_messages"].append(msg.id)
                save_history(history_path, history)
                continue
            elif local_size > 0:
                print(f"[!] Incomplete file ({local_size / (1024*1024):.1f} MB of {expected_size / (1024*1024):.1f} MB). Removing for fresh download.")
                os.remove(target_path)

        file_size_mb = expected_size / (1024 * 1024)
        print(f"[↓] Downloading: '{filename}' ({file_size_mb:.1f} MB)...")

        start_time = time.time()
        last_pct = [0]

        def progress(current, total):
            pct = int((current / total) * 100) if total else 0
            if pct < last_pct[0] + 5:
                return
            last_pct[0] = pct
            mb = current / (1024 * 1024)
            total_mb = total / (1024 * 1024) if total else 0
            speed = mb / (time.time() - start_time + 0.001)
            print(f"  Speed: {speed:.2f} MB/s | {mb:.1f}/{total_mb:.1f} MB ({pct}%)")

        max_attempts = 5
        base_backoff = 15

        for attempt in range(1, max_attempts + 1):
            try:
                if not client.is_connected():
                    print("[*] Reconnecting client...")
                    await client.connect()

                # Refresh message reference to avoid FileReferenceExpiredError on long runs
                try:
                    fresh = await client.get_messages(channel, ids=msg.id)
                    if fresh and fresh.media:
                        msg = fresh
                        fresh_doc = getattr(fresh.media, "document", None)
                        if fresh_doc:
                            doc = fresh_doc
                except Exception:
                    pass

                try:
                    if fast_engine_available and doc:
                        with open(target_path, "wb") as out_file:
                            await fast_download_file(client, doc, out_file, progress_callback=progress)
                    else:
                        await client.download_media(msg, file=target_path, progress_callback=progress)
                except Exception as e:
                    print(f"\n[!] Fast download notice on msg {msg.id}: {e}. Falling back to standard engine...")
                    await client.download_media(msg, file=target_path, progress_callback=progress)

                print()
                elapsed = time.time() - start_time
                file_size = os.path.getsize(target_path)

                # Strict size verification
                if expected_size > 0 and file_size < expected_size:
                    raise RuntimeError(f"Incomplete file: received {file_size} bytes, expected {expected_size} bytes")

                avg_speed = (file_size / (1024 * 1024)) / (elapsed + 0.001)
                print(f"[✓] Downloaded '{filename}' ({file_size / (1024*1024):.1f} MB) in {elapsed:.1f}s (Avg: {avg_speed:.2f} MB/s)")

                history["downloaded_messages"].append(msg.id)
                history["downloaded_files"].append({
                    "msg_id": msg.id,
                    "filename": filename,
                    "size_bytes": file_size,
                    "downloaded_at": datetime.now().isoformat(),
                    "avg_speed_mbps": round(avg_speed, 2)
                })
                save_history(history_path, history)

                new_downloads_count += 1
                total_bytes_downloaded += file_size

                # Re-verify network guardrail between downloads
                if hotspot_ssid and not skip_hotspot_check:
                    ok = check_and_switch_hotspot(hotspot_ssid, allowed_ssids=allowed_ssids)
                    if not ok:
                        print("[ABORT] Network guardrail tripped mid-run. Aborting to protect mobile data.")
                        await client.disconnect()
                        sys.exit(2)
                break

            except Exception as e:
                if isinstance(e, FileReferenceExpiredError):
                    print("[!] File reference expired. Retrying with fresh reference.")
                if os.path.exists(target_path):
                    try:
                        os.remove(target_path)
                    except OSError:
                        pass
                if attempt < max_attempts:
                    backoff = base_backoff * (2 ** (attempt - 1))
                    print(f"\n[!] Attempt {attempt}/{max_attempts} failed ({e}). Retrying in {backoff}s...")
                    await asyncio.sleep(backoff)
                else:
                    print(f"\n[!] Download failed after {max_attempts} attempts on msg {msg.id}: {e}")

    await client.disconnect()

    # Move staged media into final media directory structure
    try:
        organize_downloads(staging_dir, tv_root, movies_root)
    except Exception as e:
        print(f"[!] Library organize step encountered an error: {e}")

    print("\n" + "=" * 50)
    print(f"SUMMARY: {new_downloads_count} new file(s) downloaded.")
    print(f"TOTAL DATA: {total_bytes_downloaded / (1024*1024):.1f} MB")
    print(f"STAGING DIR: {staging_dir}")
    print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Telegram TV & Movie Downloader")
    parser.add_argument("--config", type=str, default=None, help="Path to config.json file")
    parser.add_argument("--skip-hotspot-check", action="store_true", help="Bypass Wi-Fi SSID network guardrail")
    parser.add_argument("--query", type=str, default=None, help="Filter downloads by keyword")
    parser.add_argument("--limit", type=int, default=0, help="Maximum number of files to download (0 = unlimited)")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if not cfg or not cfg.get("api_id") or not cfg.get("api_hash") or not cfg.get("channel"):
        print("[!] Configuration missing or incomplete.")
        print("    Please create a config.json file using config.example.json as a template.")
        sys.exit(1)

    asyncio.run(download_media(
        cfg,
        skip_hotspot_check=args.skip_hotspot_check,
        query=args.query,
        limit=args.limit
    ))


if __name__ == "__main__":
    main()
