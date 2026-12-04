# Channel Transcript Exporter

A local browser tool to scan a YouTube channel's Videos and Shorts tabs, select one or many videos, and save their transcripts in a single UTF-8 TXT file.

## Setup

1. Install Python 3.10 or newer.
2. Install dependencies: `python -m pip install -r requirements.txt`
3. Run: `python app.py` (or double-click `start.bat` on Windows).
4. Open the printed local URL (default `http://127.0.0.1:8765`).

Paste a channel URL such as `https://www.youtube.com/@channel`. Scan, toggle Shorts and long videos, select the desired videos, then click **Download selected transcripts**. Select visible chooses all currently displayed entries. The TXT file is also saved under `exports/`.

The output has one `Channel Name:-` line, followed by `Title:-`, `Views:-`, and `Transcript:-` for each selected video. Views are fetched at export time. Creator captions are preferred over automatic captions. The language field accepts comma-separated language patterns; `en.*,en` is the default. For Hindi, use `hi.*,hi`.

## Live hosting

GitHub Pages cannot run this Python server. The included `render.yaml` configures a Render Python web service. Connect the GitHub repository in Render and create a Blueprint from the repository. Render installs yt-dlp and sets `PORT` for the service. Files in `exports/` are temporary on Render's free service; download the TXT as soon as it finishes.

YouTube can limit extraction or omit captions. The app tries yt-dlp first and then youtube-transcript-api for captions. On cloud hosts, YouTube may block exact video metadata and all caption requests. `Views:- ~1000000` means the approximate count from the channel listing. The export status shows how many transcripts were actually fetched; when none succeeded, the app does not automatically download the error report. Running locally can work when cloud requests are blocked, but captions still depend on YouTube availability. Channel scanning may take time for large channels. This tool exports text only and does not download video or audio.

## Tests

Run `python -m unittest discover -s tests -v`. These tests verify URL validation, VTT cleaning, scan classification, and TXT layout with mocked YouTube responses.
