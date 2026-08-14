# Telegram TV & Movie Downloader

A collection of lightweight Python and Bash automation tools designed to download, organize, and stream media files from Telegram channels.

I built this project for personal home use to solve a specific infrastructure problem: mobile data in Ghana is expensive during daytime hours, but telecom providers offer cheap off-peak midnight data bundles (between midnight and 5:00 AM). Manually staying awake every night to queue and verify episode downloads was not practical, so I automated the whole cycle.

---

## What It Does

The system runs scheduled download jobs during cheap night data windows and moves completed files into a structured media library.

Key features:

- **Parallel MTProto downloads**: Uses `Telethon` alongside `FastTelethonhelper` and `tgcrypto` to open parallel chunk streams, increasing download speeds from ~300 KB/s up to 4+ MB/s.
- **Library-aware deduplication**: Parses filenames for show title, season, and episode number (`S01E02` and alternative title formats). If an episode already exists anywhere in your library, the downloader skips it automatically.
- **Quality preference**: Prioritizes 1080p and x265 releases over 720p files when multiple encodes are posted in a channel.
- **Strict file-size verification**: Telegram transfers can drop mid-stream if mobile networks flicker. The script compares local byte count against the Telegram document metadata before marking any download as complete. If a file is incomplete, it removes the partial file and retries.
- **Wi-Fi SSID guardrail**: Checks the active network SSID before and between downloads. If the machine disconnects from the night hotspot or drops back onto expensive primary data, the script aborts immediately.
- **Automatic library organization**: Automatically sorts downloaded episodes into `Show Name/Season NN/` and movies into `Movies/Movie Title/`.

---

## Project Structure

```
telegram-tv-downloader/
├── telegram_series_downloader.py  # Main downloader engine with dedupe and network guardrails
├── dl_progress_check.sh           # Terminal progress viewer with speed and bundle countdown
├── tv_series_media_server.py      # HTTP streaming server with Byte-Range support for VLC
├── wifi-watchdog.sh               # Connection watchdog with auto-recovery ladder and Telegram alerts
├── jellyfin_scan_12h.sh           # Automated media library refresh script
├── test_downloader_dedupe.py      # Parsing and deduplication test suite
├── config.example.json            # Template configuration file
├── requirements.txt               # Python dependencies
├── .gitignore                     # Git ignore rules
└── LICENSE                        # MIT License
```

---

## Companion Utilities

In addition to the main downloader script, this repository includes several companion scripts that keep the media server running reliably:

1. **`dl_progress_check.sh`**: A quick terminal script that reads the active process output and reports staging folder volume, current file name, live transfer speed, and remaining time before the data window cutoff.
2. **`tv_series_media_server.py`**: A minimal HTTP server supporting `HTTP 206 Partial Content` (Byte-Range requests). This allows mobile video players like VLC on phones or tablets to seek smoothly through multi-gigabyte video files without buffering the whole file first.
3. **`wifi-watchdog.sh`**: Runs via cron to monitor wireless connectivity. If Wi-Fi drops, it runs through an escalation ladder (reconnect device, toggle radio, rfkill unblock, restart service) and sends a status update through a Telegram bot webhook.
4. **`jellyfin_scan_12h.sh`**: Triggers a library refresh against a local Jellyfin media server after new files are organized.

---

## Installation

### Prerequisites

- Linux system (tested on Ubuntu / Debian / Fedora) with `nmcli` for Wi-Fi management
- Python 3.9+
- Telegram API credentials (`api_id` and `api_hash` from https://my.telegram.org)

### Setup

1. Clone or download the repository:
   ```bash
   git clone https://github.com/your-username/telegram-tv-downloader.git
   cd telegram-tv-downloader
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Create your configuration file:
   ```bash
   cp config.example.json config.json
   ```

4. Edit `config.json` with your real settings:
   ```json
   {
     "api_id": 12345678,
     "api_hash": "your_api_hash_here",
     "channel": -1001234567890,
     "hotspot_ssid": "MyMobileHotspot",
     "hotspot_ssids": ["MyMobileHotspot", "Backup_Hotspot"],
     "target_dir": "./downloads/staging",
     "tv_root": "./media/TV Series",
     "movies_root": "./media/Movies",
     "session_path": "telegram_session",
     "history_path": "download_history.json"
   }
   ```

---

## Usage

### Running the Downloader

Run a standard download pass:
```bash
python3 telegram_series_downloader.py
```

Optional flags:
- `--skip-hotspot-check`: Run downloads regardless of current Wi-Fi SSID (useful on uncapped connections).
- `--query "House of the Dragon"`: Download only files matching a specific title or keyword.
- `--limit 3`: Download at most 3 new files in the current run.
- `--config /path/to/custom_config.json`: Specify an alternative configuration path.

### Checking Progress

To see current download activity and time remaining in the bundle window:
```bash
./dl_progress_check.sh
```

### Running the Streaming Server

To serve your organized media folder to local mobile devices:
```bash
python3 tv_series_media_server.py --dir "./media/TV Series" --port 8090
```

Open `http://<server-ip>:8090` in your mobile browser or open media links directly in VLC.

### Running Tests

To verify filename parsing and deduplication rules:
```bash
python3 test_downloader_dedupe.py
```

---

## Notes on Personal Use

This tool was designed for personal media archival and home streaming setups. Always ensure you respect Telegram terms of service and content distribution guidelines in your jurisdiction.

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
