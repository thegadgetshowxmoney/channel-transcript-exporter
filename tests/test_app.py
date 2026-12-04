import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class ToolTests(unittest.TestCase):
    def test_channel_url(self):
        self.assertEqual(app.channel_url('https://www.youtube.com/@example/videos'), 'https://www.youtube.com/@example')
        with self.assertRaises(ValueError):
            app.channel_url('https://youtube.com.evil.example/@example')

    def test_vtt_cleanup(self):
        vtt = 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<c>Hello &amp; welcome</c>\n\n00:00:02.000 --> 00:00:03.000\nHello &amp; welcome\n\n00:00:03.000 --> 00:00:04.000\nNext line'
        self.assertEqual(app.clean_vtt(vtt), 'Hello & welcome\nNext line')

    @patch('app.video_entries')
    def test_scan_tabs(self, entries):
        entries.side_effect = [('Channel', [{'id': 'abc', 'title': 'Long'}]), ('Channel', [{'id': 'xyz', 'title': 'Short'}])]
        data = app.scan('https://www.youtube.com/@example', lambda _: None)
        self.assertEqual([(v['id'], v['kind']) for v in data['videos']], [('abc', 'long'), ('xyz', 'short')])

    @patch('app.video_entries')
    def test_scan_without_shorts_tab(self, entries):
        entries.side_effect = [('Channel', [{'id': 'abc', 'title': 'Long'}]), RuntimeError('This channel does not have a shorts tab')]
        data = app.scan('https://www.youtube.com/@example', lambda _: None)
        self.assertEqual([(v['id'], v['kind']) for v in data['videos']], [('abc', 'long')])

    @patch('app.get_video')
    def test_export_layout(self, get_video):
        get_video.return_value = ({'title': 'A title', 'view_count': 1200}, 'A transcript')
        data = {'channel': 'A channel', 'videos': [{'id': 'abc', 'title': 'A title'}]}
        with tempfile.TemporaryDirectory() as folder, patch.object(app, 'EXPORTS', Path(folder)):
            result = app.export(data, ['abc'], 'en', lambda _: None)
            text = (Path(folder) / result['filename']).read_text(encoding='utf-8')
        self.assertEqual(result['available'], 1)
        self.assertEqual(text, 'Channel Name:- A channel\n\nTitle:- A title\nViews:- 1200\nTranscript:-\nA transcript\n\n')

    @patch('app.fetch_transcript', return_value='[Transcript unavailable in selected language]')
    @patch('app.ytdlp')
    def test_embedded_client_fallback(self, ytdlp, fetch_transcript):
        ytdlp.side_effect = [RuntimeError('Failed to extract any player response'), {'title': 'Video', 'view_count': 10}]
        meta, transcript = app.get_video('abc')
        self.assertEqual(meta['view_count'], 10)
        self.assertEqual(transcript, '[Transcript unavailable in selected language]')
        self.assertIn('youtube:player_client=web_embedded', ytdlp.call_args.args)

    @patch('app.fetch_transcript', return_value='Fallback caption')
    @patch('app.get_video', side_effect=RuntimeError('YouTube blocked metadata'))
    def test_export_with_caption_fallback(self, get_video, fetch_transcript):
        data = {'channel': 'A channel', 'videos': [{'id': 'abc', 'title': 'A title', 'view_count': 1000}]}
        with tempfile.TemporaryDirectory() as folder, patch.object(app, 'EXPORTS', Path(folder)):
            result = app.export(data, ['abc'], 'en', lambda _: None)
            saved = (Path(folder) / result['filename']).read_text(encoding='utf-8')
        self.assertIn('Views:- ~1000\nTranscript:-\nFallback caption', saved)

    @patch('app.fetch_transcript', side_effect=RuntimeError('403 Client Error'))
    @patch('app.get_video', side_effect=RuntimeError('YouTube blocked metadata'))
    def test_blocked_export_is_not_counted(self, get_video, fetch_transcript):
        data = {'channel': 'A channel', 'videos': [{'id': 'abc', 'title': 'A title'}]}
        with tempfile.TemporaryDirectory() as folder, patch.object(app, 'EXPORTS', Path(folder)):
            result = app.export(data, ['abc'], 'en', lambda _: None)
            saved = (Path(folder) / result['filename']).read_text(encoding='utf-8')
        self.assertEqual(result['available'], 0)
        self.assertIn('[Transcript unavailable: YouTube blocked requests from this server]', saved)


if __name__ == '__main__':
    unittest.main()
