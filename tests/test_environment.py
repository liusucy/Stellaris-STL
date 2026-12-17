"""No real tokens, registry writes or live model requests."""
import os
import sys
import unittest
from unittest.mock import Mock, patch

from launcher.services import ai_env
from launcher.services.ai import AIClient, AIError
from launcher.services.http import HttpError, FetchResult

URL = ai_env.OPENAI_URL
VAR = ai_env.APP_KEY


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        local = patch.object(ai_env, "_user_value", return_value=None)
        self.registry = local.start()
        self.addCleanup(local.stop)
        override = patch.dict(os.environ, {VAR:"demo", "OPENAI_API_KEY":"shared"})
        override.start()
        self.addCleanup(override.stop)

    def test_updated_user_key_before_stale_generic(self):
        del os.environ[VAR]
        self.registry.side_effect = lambda name=VAR: ("latest", 1) if name == "OPENAI_API_KEY" else None
        self.assertEqual(ai_env.lookup("openai", URL), ("latest", "OPENAI_API_KEY"))

    def test_local_diagnostic_never_prints_key(self):
        import check_ai
        with patch.object(check_ai, "ConfigStore") as store, patch("builtins.print") as output, \
                patch.object(check_ai, "lookup", return_value=("FAKEVALUE", VAR)), \
                patch.object(AIClient, "test", return_value=(False, "error FAKEVALUE")):
            config = store.return_value.settings
            config.ai_provider, config.ai_endpoint, config.proxy = "openai", URL, ""
            config.ai_model = "model"
            self.assertFalse(check_ai.check())
            self.assertNotIn("FAKEVALUE", str(output.call_args_list))

    def test_no_key_diagnostic_does_not_send(self):
        import check_ai
        with patch.object(check_ai, "ConfigStore") as store, patch("builtins.print"), \
                patch.object(check_ai, "lookup", return_value=("", "")), \
                patch.object(AIClient, "test") as test:
            config = store.return_value.settings
            config.ai_provider, config.ai_endpoint = "openai", URL
            self.assertFalse(check_ai.check())
            test.assert_not_called()

    def test_deepseek_model_alias_is_scoped(self):
        from launcher.services.config import Settings
        data = dict(ai_provider="deepseek", ai_endpoint="https://api.deepseek.com/v1",
                    ai_model="deepseek-v4.1-flash")
        self.assertEqual(Settings.from_dict(data).ai_model, "deepseek-flash")
        data["ai_endpoint"] = "https://other.invalid/v1"
        self.assertEqual(Settings.from_dict(data).ai_model, data["ai_model"])

    def test_deepseek_errors_are_sanitized(self):
        http = Mock()
        http.post_json.side_effect = HttpError("sensitive", 400)
        client = AIClient(http, provider="deepseek", endpoint="https://api.deepseek.com/v1",
                          model="deepseek-flash", api_key="fake")
        ok, msg = client.test()
        self.assertFalse(ok)
        self.assertNotIn("sensitive", msg)

    def test_key_priority(self):
        self.assertEqual(ai_env.lookup("openai", URL)[0], "demo")
        self.assertEqual(ai_env.lookup("openai", URL, "manual")[0], "manual")
        del os.environ[VAR]
        self.assertEqual(ai_env.lookup("openai", URL+"/")[0], "shared")
        self.registry.return_value = ("registry", 1)
        self.assertEqual(ai_env.lookup("openai", URL)[0], "registry")

    def test_never_use_environment_for_other_destinations(self):
        for url in ("http://api.openai.com/v1", "https://api.openai.com.example/v1",
                    "https://host/v1", URL + "?other=1", URL + "/other"):
            self.assertEqual(ai_env.lookup("openai", url), ("", ""))
        self.assertEqual(ai_env.lookup("custom", URL), ("", ""))

    def test_auth_failure_is_sanitized(self):
        http = Mock()
        http.post_json.side_effect = HttpError("sensitive-data", 401)
        client = AIClient(http, endpoint=URL, model="gpt-5.4-mini", api_key="test")
        ok, message = client.test()
        self.assertFalse(ok)
        self.assertIn("API Key", message)
        self.assertNotIn("sensitive-data", message)

    def test_model_and_headers(self):
        http = Mock()
        http.post_json.return_value = FetchResult({"choices":[{"message":{"content":"OK"}}]}, "", URL)
        client = AIClient(http, endpoint=URL, model="gpt-5.4-mini", api_key="demo")
        self.assertTrue(client.test()[0])
        args = http.post_json.call_args
        self.assertEqual(args.args[0], URL+"/chat/completions")
        self.assertEqual(args.kwargs["headers"]["Authorization"], "Bearer demo")
        payload = args.kwargs["json_body"]
        self.assertIn("max_completion_tokens", payload)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("max_tokens", payload)

    def test_missing_key(self):
        http = Mock()
        client = AIClient(http, endpoint=URL, model="demo")
        with self.assertRaises(AIError):
            client.ask("测试")
        http.post_json.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_rollback(self):
        self.registry.return_value = ("old",1)
        def change(data):
            self.registry.return_value = data
        with patch.object(ai_env, "_set_user_value", side_effect=change):
            with self.assertRaises(OSError):
                with ai_env.verified_environment("new-demo"):
                    self.assertEqual(ai_env.lookup("openai",URL)[0], "new-demo")
                    raise OSError("disk full")
        self.assertEqual(self.registry.return_value, ("old",1))
        self.assertEqual(os.environ[VAR],"demo")
