"""Local YouTube channel transcript exporter. Requires the yt-dlp executable."""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
EXPORTS = ROOT / "exports"
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


def channel_url(raw: str) -> str:
    parsed = urlparse(raw.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("https", "http") or host not in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        raise ValueError("A valid youtube.com channel URL is required.")
    path = parsed.path.rstrip("/")
    if not (path.startswith("/@") or path.startswith("/channel/") or path.startswith("/c/") or path.startswith("/user/")):
        raise ValueError("Use a channel URL, such as https://www.youtube.com/@name")
    return "https://www.youtube.com" + path.split("/videos")[0].split("/shorts")[0]


def ytdlp(*args: str) -> dict:
    command = ["yt-dlp", "--no-warnings", "--dump-single-json", *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError("yt-dlp is missing. Install it with: pip install yt-dlp") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("YouTube request timed out.") from exc
    if result.returncode or result.stdout.strip() in ("", "null"):
        raise RuntimeError((result.stderr or result.stdout).strip()[-700:])
    return json.loads(result.stdout)


def video_entries(base: str, tab: str) -> tuple[str, list[dict]]:
    data = ytdlp("--flat-playlist", "--yes-playlist", f"{base}/{tab}")
    return data.get("channel") or data.get("uploader") or data.get("title") or "Unknown channel", data.get("entries") or []


def scan(raw: str, update) -> dict:
    base = channel_url(raw)
    videos: dict[str, dict] = {}
    name = "Unknown channel"
    for tab, kind in (("videos", "long"), ("shorts", "short")):
        update(f"Scanning {tab}…")
        try:
            found_name, entries = video_entries(base, tab)
        except RuntimeError as exc:
            if f"does not have a {tab} tab" in str(exc).lower():
                continue
            raise
        if found_name != "Unknown channel":
            name = found_name
        for item in entries:
            if not item:
                continue
            vid = item.get("id")
            if not vid:
                continue
            videos[vid] = {"id": vid, "title": item.get("title") or vid,
                           "duration": item.get("duration"), "view_count": item.get("view_count"), "kind": kind,
                           "url": f"https://www.youtube.com/watch?v={vid}"}
    if not videos:
        raise RuntimeError("No public videos or Shorts found on this channel.")
    return {"channel": name, "url": base, "videos": list(videos.values())}


def clean_vtt(content: str) -> str:
    lines = []
    previous = ""
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION")) or "-->" in line or re.fullmatch(r"\d+", line):
            continue
        line = re.sub(r"<[^>]*>", "", line)
        line = html.unescape(line).strip()
        if line and line != previous:
            lines.append(line)
            previous = line
    return "\n".join(lines)


def fetch_transcript(vid: str, languages: str) -> str:
    from youtube_transcript_api import YouTubeTranscriptApi
    transcripts = list(YouTubeTranscriptApi().list(vid))
    preferences = [x.strip() for x in languages.split(",") if x.strip()]
    for generated in (False, True):
        for preferred in preferences:
            for track in transcripts:
                if track.is_generated == generated and re.fullmatch(preferred, track.language_code, re.I):
                    lines = [html.unescape(segment.text).strip() for segment in track.fetch()]
                    return "\n".join(x for x in lines if x) or "[Transcript empty]"
    return "[Transcript unavailable in selected language]"


def caption_error(exc: Exception) -> str:
    message = str(exc)
    if "403" in message or "RequestBlocked" in message or "Sign in to confirm" in message:
        return "[Transcript unavailable: YouTube blocked requests from this server]"
    return f"[Could not fetch transcript: {message.splitlines()[0][:200]}]"


def get_video(vid: str, languages: str = "en.*,en") -> tuple[dict, str]:
    url = f"https://www.youtube.com/watch?v={vid}"
    try:
        meta = ytdlp("--skip-download", url)
    except RuntimeError as exc:
        if "Failed to extract any player response" not in str(exc):
            raise
        meta = ytdlp("--extractor-args", "youtube:player_client=web_embedded", "--skip-download", url)
    tracks = meta.get("subtitles") or {}
    automatic = meta.get("automatic_captions") or {}
    choices = [x.strip() for x in languages.split(",") if x.strip()]
    selected = None
    for source in (tracks, automatic):
        for preferred in choices:
            for lang, formats in source.items():
                if re.fullmatch(preferred, lang, re.I):
                    selected = next((f for f in formats if f.get("ext") == "vtt" and f.get("url")), None)
                    if selected:
                        break
            if selected:
                break
        if selected:
            break
    if not selected:
        try:
            return meta, fetch_transcript(vid, languages)
        except Exception as exc:
            return meta, caption_error(exc)
    from urllib.request import Request, urlopen
    request = Request(selected["url"], headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(request, timeout=90) as response:
            return meta, clean_vtt(response.read().decode("utf-8", errors="replace")) or "[Transcript empty]"
    except Exception:
        try:
            return meta, fetch_transcript(vid, languages)
        except Exception as exc:
            return meta, caption_error(exc)


def safe_name(value: str) -> str:
    return re.sub(r"[^\w.-]+", "_", value, flags=re.UNICODE).strip("._")[:80] or "channel"


def export(scan_data: dict, ids: list[str], language: str, update) -> dict:
    lookup = {v["id"]: v for v in scan_data["videos"]}
    chosen = list(dict.fromkeys(ids))
    if not chosen or any(v not in lookup for v in chosen):
        raise ValueError("Select one or more detected videos.")
    if len(chosen) > 10000:
        raise ValueError("Too many videos selected.")
    EXPORTS.mkdir(exist_ok=True)
    filename = safe_name(scan_data["channel"]) + "_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6] + ".txt"
    output = EXPORTS / filename
    available = 0
    with output.open("w", encoding="utf-8") as file:
        file.write(f"Channel Name:- {scan_data['channel']}\n\n")
        for index, vid in enumerate(chosen, 1):
            video = lookup[vid]
            update(f"Fetching transcript {index}/{len(chosen)}: {video['title']}")
            try:
                meta, transcript = get_video(vid, language)
                title = meta.get("title") or video["title"]
                views = meta.get("view_count")
            except Exception:
                title = video["title"]
                scan_views = video.get("view_count")
                views = f"~{scan_views}" if scan_views is not None else None
                try:
                    transcript = fetch_transcript(vid, language)
                except Exception as fallback_exc:
                    transcript = caption_error(fallback_exc)
            if not transcript.startswith(("[Transcript unavailable", "[Transcript empty]", "[Could not fetch transcript")):
                available += 1
            file.write(f"Title:- {title}\nViews:- {views if views is not None else 'Unavailable'}\nTranscript:-\n{transcript}\n\n")
            file.flush()
    return {"filename": filename, "count": len(chosen), "available": available}


def start_job(kind: str, payload: dict) -> str:
    job_id = uuid.uuid4().hex
    with LOCK:
        JOBS[job_id] = {"status": "running", "message": "Starting…", "created": time.time()}
    def update(message):
        with LOCK:
            JOBS[job_id]["message"] = message
    def run():
        try:
            if kind == "scan":
                result = scan(payload["url"], update)
            else:
                result = export(payload["scan"], payload["ids"], payload.get("language", "en.*,en"), update)
            with LOCK:
                JOBS[job_id].update(status="done", result=result, message="Complete")
        except Exception as exc:
            with LOCK:
                JOBS[job_id].update(status="error", message=str(exc))
    threading.Thread(target=run, daemon=True).start()
    return job_id


class Handler(BaseHTTPRequestHandler):
    def send_json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith("/api/job/"):
            with LOCK:
                job = JOBS.get(path.rsplit("/", 1)[-1])
            self.send_json(job or {"error": "Unknown job"}, 200 if job else 404)
        elif path.startswith("/download/"):
            name = path.rsplit("/", 1)[-1]
            file = EXPORTS / name
            if name != file.name or not re.fullmatch(r"[\w.-]+\.txt", name) or not file.is_file():
                self.send_error(404)
                return
            body = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path not in ("/api/scan", "/api/export"):
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 2_000_000:
                raise ValueError("Request too large")
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/scan":
                channel_url(data["url"])
            else:
                if not isinstance(data["ids"], list):
                    raise ValueError("Invalid selection")
            self.send_json({"job": start_job("scan" if self.path.endswith("scan") else "export", data)})
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            self.send_json({"error": str(exc)}, 400)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    args = parser.parse_args()
    host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    server = ThreadingHTTPServer((host, args.port), Handler)
    print(f"Serving on {host}:{args.port}", flush=True)
    server.serve_forever()
