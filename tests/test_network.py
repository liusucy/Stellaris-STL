"""Regression tests for offline state, HTTP retries and diagnostics."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher.services.diagnostics import check_network
from launcher.services.http import HttpClient, HttpError, NetworkError
from launcher.services.steam import SteamClient


def reply(data):
    return json.dumps(data), {}, 200


class NetworkChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.http = HttpClient(Path(tmp.name))
        self.steam = SteamClient(self.http)
        self.news = reply({"appnews":{"newsitems":[{"title":"Update"}]}})

    def test_news_retry(self):
        with patch.object(self.http, "_request", side_effect=[
            NetworkError("timeout"), self.news
        ]) as request, patch("launcher.services.steam.time.sleep"):
            items, source = self.steam.news_result()
            self.assertEqual(request.call_count, 2)
            self.assertEqual(items[0].title, "Update")
            self.assertEqual(source, "STEAM NEWS")

    def test_no_retry_when_throttled(self):
        with patch.object(self.http, "_request", side_effect=HttpError("rate", 429)) as request:
            with self.assertRaises(HttpError):
                self.steam.news()
            request.assert_called_once()

    def test_force_refresh_and_stale_label(self):
        with patch.object(self.http, "_request", side_effect=[self.news, NetworkError("timeout")]) as request:
            self.steam.news()
            self.assertEqual(self.steam.news_result()[1], "本地缓存")
            items, source = self.steam.news_result(refresh=True)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(items[0].title, "Update")
            self.assertIn("更新失败", source)

    def test_steam_key_not_written_to_http_cache(self):
        with patch.object(self.http, "_request", return_value=reply({"response":{}})):
            SteamClient(self.http, "test-key").workshop_search("UI")
            self.assertEqual(list(self.http.cache_dir.iterdir()), [])

    def test_reachability_is_not_authentication(self):
        def request(client, url, **kwargs):
            if 'api.openai.com' in url:
                raise HttpError("unauthorized", 401)
            if 'GetNewsForApp' in url:
                raise TimeoutError("private details")
            if 'appdetails' in url:
                return reply({"281990":{"success":True,"data":{"name":"Stellaris"}}})
            if '/readme' in url:
                return reply({"content":"SGVsbG8="})
            return reply({"items":[{"full_name":"sample/mod"}]})
        with patch.object(HttpClient, "_request", request):
            report = check_network("", "https://api.openai.com/v1")
            self.assertIn("接口可达，未验证密钥", report)
            self.assertIn("连接超时", report)
            self.assertNotIn("private details", report)
            self.assertEqual(report.count("通过"), 3)
