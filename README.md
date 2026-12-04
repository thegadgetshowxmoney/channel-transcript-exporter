# Channel Transcript Exporter

A local browser tool to scan a YouTube channel's Videos and Shorts tabs, select one or many videos, and save their transcripts in a single UTF-8 TXT file.

## Setup

1. Install Python 3.10 or newer.
2. Install yt-dlp: `python -m pip install -U yt-dlp`
3. Run: `python app.py` (or double-click `start.bat` on Windows).
4. Open the printed local URL (default `http://127.0.0.1:8765`).

Paste a channel URL such as `https://www.youtube.com/@channel`. Scan, toggle Shorts and long videos, select the desired videos, then click **Download selected transcripts**. Select visible chooses all currently displayed entries. The TXT file is also saved under `exports/`.

The output has one `Channel Name:-` line, followed by `Title:-`, `Views:-`, and `Transcript:-` for each selected video. Views are fetched at export time. Creator captions are preferred over automatic captions. The language field accepts comma-separated language patterns; `en.*,en` is the default. For Hindi, use `hi.*,hi`.

## Live hosting

GitHub Pages cannot run this Python server. The included `render.yaml` configures a Render Python web service. Connect the GitHub repository in Render and create a Blueprint from the repository. Render installs yt-dlp and sets `PORT` for the service. Files in `exports/` are temporary on Render's free service; download the TXT as soon as it finishes.

YouTube can limit extraction or omit captions. In those cases, the file marks the unavailable transcript or failed video, and continues with the rest. Channel scanning may take time for large channels. This tool exports text only and does not download video or audio.

## Tests

Run `python -m unittest discover -s tests -v`. These tests verify URL validation, VTT cleaning, scan classification, and TXT layout with mocked YouTube responses.
