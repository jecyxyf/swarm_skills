"""Run with python3 -B -m unittest discover -s .agents/skills/swarm/tests."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import relay as api
    import swarm


class RelayTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / ".cache/swarm-models"
        self.token = "secret-for-testing"
        self.host = "relay.example.test"
        self.url = "https://" + self.host
        api.settings.cache_clear()
        self.addCleanup(api.settings.cache_clear)
        private = patch.object(api, "SKILL", self.root)
        private.start()
        self.addCleanup(private.stop)
        env = patch.dict(os.environ, {"HOME": temp.name, api.KEY_ENV: self.token,
                                      api.URL_ENV: self.url}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.regular = {"data": [dict(id=name, owned_by=owner) for name, owner in [
            ("Writer", "A"), ("writer", "B"), ("GPT-test", "A"), ("vendor/gpT-demo", "B"),
            ("blocked", "OpenAI"), ("codex-auto-review", "B"), ("offline", "B")]]}
        self.rich = {"models": [dict(slug=i["id"], supported_reasoning_levels=[
            dict(effort="low"), dict(effort="high")], default_reasoning_level="low")
                                for i in self.regular["data"]]}
        self.rich["models"][0].update(supported_reasoning_levels=["low", "xhigh", "high"],
                                     additional_speed_tiers=[{"id": "fast"}])
        self.rich["models"][-1].update(supported_in_api=False)
        self.rich["models"].append(dict(slug="without-owner", supported_reasoning_levels=["xhigh"]))
        self.response = dict(status="completed", output=[dict(
            type="message", content=[dict(type="output_text", text="OK")])])
        self.paths, self.sent = [], []
        self.original = api.request
        stub = patch.object(api, "request", side_effect=self.request)
        stub.start()
        self.addCleanup(stub.stop)

    def request(self, secret, path, payload=None):
        self.paths.append(path)
        if path == "responses":
            self.sent.append(payload)
            return self.response
        if path == "models":
            return self.regular
        self.assertEqual(path, "models?client_version=cpa")
        return self.rich

    def test_exact_catalog_and_effort(self):
        data = api.load()
        self.assertEqual(sorted(data["models"]), ["Writer", "writer"])
        self.assertEqual(api.select(data, "Writer")["reasoning"], "xhigh")
        self.assertEqual(api.select(data, "writer")["reasoning"], "high")
        self.assertEqual(api.select(data, "writer", "low")["reasoning"], "low")
        for name, effort, tier in [("GPT-test", "auto", "default"), ("writer", "xhigh", "default"),
                                   ("writer", "auto", "fast"), ("Writer", "auto", "ultrafast")]:
            with self.assertRaises(api.RelayError):
                api.select(data, name, effort, tier)
        for i, effort in enumerate(api.EFFORTS):
            self.assertEqual(api.preferred(list(reversed(api.EFFORTS[i:]))), effort)
        self.assertIsNone(api.preferred([]))
        self.assertFalse(self.sent)

    def test_ttl_manual_refresh_and_key_isolation(self):
        with patch.object(api.time, "time", return_value=1000) as clock:
            api.load()
            clock.return_value = 1000 + api.TTL - 1
            api.load()
            self.assertEqual(len(self.paths), 2)
            clock.return_value += 1
            api.load()
            self.assertEqual(len(self.paths), 4)
            api.load(refresh=True)
            self.assertEqual(len(self.paths), 6)
            os.environ[api.KEY_ENV] = "second-token"
            api.settings.cache_clear()
            api.load()
            self.assertEqual(len(self.paths), 8)
        files = list(self.folder.glob("*.json"))
        self.assertEqual(len(files), 2)
        for path in files:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(self.token, path.read_text())
            self.assertNotIn("second-token", path.read_text())

    def test_priority_service_tier_is_fast(self):
        self.rich["models"][1].update(service_tiers=[dict(id="priority", name="Fast")])
        self.assertEqual(api.select(api.load(), "writer")["service_tier"], "fast")

    def test_automatic_speed_does_not_change_effort(self):
        data = api.load()
        data["models"]["Writer"]["efforts"].extend(["max", "ultra"])
        for tiers, expected in [(["fast", "ultrafast"], "fast"), (["ultrafast"], "default"),
                                ([], "default")]:
            data["models"]["Writer"]["tiers"] = tiers
            role = api.select(data, "Writer")
            self.assertEqual((role["reasoning"], role["service_tier"]), ("xhigh", expected))
        self.assertEqual(api.select(api.load(), "Writer", tier="default")["service_tier"], "default")

    def test_failed_refresh_keeps_last_good_catalog_for_display_only(self):
        with patch.object(api.time, "time", return_value=10):
            good = api.load()
        self.rich = {}
        old = api.load(allow_stale=True)
        self.assertTrue(old["stale"])
        self.assertEqual(old["models"], good["models"])
        with self.assertRaises(api.RelayError):
            api.load()
        with self.assertRaises(api.RelayError):
            api.ask(api.select(old, "Writer"), "question")
        self.assertFalse(self.sent)

    def test_recheck_filters_changes_and_no_retry_on_bad_reply(self):
        role = api.select(api.load(), "Writer")
        self.response = {"output": [1]}
        with self.assertRaisesRegex(api.RelayError, "已刷新目录"):
            api.ask(role, "problem")
        self.assertEqual(self.paths.count("responses"), 1)
        self.assertEqual(self.paths.count("models"), 2)
        self.regular["data"][0]["owned_by"] = "Changed"
        with self.assertRaisesRegex(api.RelayError, "来源发生变化"):
            api.recheck(role, refresh=True)
        with self.assertRaises(api.RelayError):
            api.ask(dict(role, model="gpt"), "problem")
        self.assertEqual(len(self.sent), 1)

    def test_cli_request_and_cache_privacy(self):
        out, err = io.StringIO(), io.StringIO()
        for args in [["info", "Writer", "--json"], ["test", "Writer"],
                     ["ask", "writer", "--effort", "low"], ["ask", "Writer"], ["test", "Writer", "--no-fast"]]:
            with patch.object(sys, "argv", ["swarm.py", *args]), patch.object(
                    sys, "stdin", io.StringIO("my-private-question")), contextlib.redirect_stdout(
                    out), contextlib.redirect_stderr(err):
                old = os.umask(0o077)
                try:
                    swarm.main()
                finally:
                    os.umask(old)
        self.assertIn('"fast": true', out.getvalue())
        self.assertIn("xhigh", err.getvalue())
        self.assertEqual(len(self.sent), 4)
        self.assertEqual(self.sent[0]["service_tier"], "priority")
        self.assertEqual(self.sent[0]["reasoning"], {"effort": "xhigh"})
        self.assertFalse(self.sent[0]["store"])
        self.assertEqual(self.sent[1]["reasoning"], {"effort": "low"})
        self.assertNotIn("service_tier", self.sent[1])
        self.assertEqual(self.sent[1]["input"], "my-private-question")
        self.assertEqual(self.sent[2]["service_tier"], "priority")
        self.assertEqual(self.sent[2]["reasoning"], {"effort": "xhigh"})
        self.assertNotIn("service_tier", self.sent[3])
        saved = out.getvalue() + err.getvalue() + next(self.folder.glob("*.json")).read_text()
        self.assertNotIn(self.token, saved)
        self.assertNotIn("my-private-question", saved)

    def without_env(self):
        del os.environ[api.URL_ENV], os.environ[api.KEY_ENV]
        api.settings.cache_clear()

    def test_private_config_file_and_environment_isolation(self):
        self.without_env()
        path = self.root / "config.local.json"
        path.write_text(json.dumps({"base_url": self.url, "api_key": self.token}))
        path.chmod(0o644)
        with self.assertRaises(api.RelayError):
            api.settings()
        path.chmod(0o600)
        self.assertEqual(api.settings().secret, self.token)
        self.assertNotIn(self.token, repr(api.settings()))
        api.settings.cache_clear()
        os.environ[api.URL_ENV] = "https://other.example.test"
        with self.assertRaises(api.RelayError):
            api.settings()
        os.environ[api.KEY_ENV] = "new-token"
        self.assertEqual(api.settings().secret, "new-token")
        self.assertEqual(api.settings().host, "other.example.test")
        self.without_env()
        hidden = path.rename(self.root / "other.json")
        path.symlink_to(hidden)
        with self.assertRaises(api.RelayError):
            api.settings()

    def test_temporary_input_only_once_and_no_plaintext_cache(self):
        self.without_env()
        with patch.object(sys.stderr, "isatty", return_value=True), patch.object(
                api, "open", return_value=io.StringIO(self.url + "\n")), patch.object(
                api.getpass, "getpass", return_value=self.token) as prompt:
            data = api.load()
            role = api.select(data, "Writer")
            self.assertEqual(api.ask(role, "question"), "OK")
            prompt.assert_called_once()
        self.assertFalse((self.root / "config.local.json").exists())
        for path in self.root.rglob("*"):
            if path.is_file():
                for secret in [self.host, self.token, "question"]:
                    self.assertNotIn(secret, path.name + path.read_text())
        self.assertNotIn(self.host, json.dumps(role))

    def test_cache_is_scoped_by_endpoint(self):
        api.load()
        os.environ[api.URL_ENV] = "https://other.example.test"
        api.settings.cache_clear()
        api.load()
        self.assertEqual(len(self.paths), 4)
        self.assertEqual(len(list(self.folder.glob("*.json"))), 2)

    def test_validate_endpoint(self):
        for suffix in ["", "/", "/v1", "/v1/"]:
            self.assertEqual(api.parse_host(self.url + suffix), self.host)
        self.assertEqual(api.parse_host(self.url + ":8080/v1"), self.host + ":8080")
        for url in ["", "http://relay.example.test", "https://key@relay.example.test",
                    self.url + ":99999", self.url + "/v1#secret", self.url + "?key",
                    self.url + "/other", self.url + '\n', self.url + '"']:
            with self.assertRaises(api.RelayError):
                api.parse_host(url)

    def test_missing_configuration_fails_without_network(self):
        self.without_env()
        with patch.object(sys.stderr, "isatty", return_value=False), self.assertRaises(api.RelayError):
            api.load()
        self.assertFalse(self.paths)
        self.assertFalse(list(self.root.iterdir()))

    def test_https_uses_configured_host_and_token(self):
        with patch.object(api, "request", self.original), patch.object(
                api.http.client, "HTTPSConnection") as client:
            response = client.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = None
            response.read.return_value = b'{"data":[]}'
            api.request(api.settings().secret, "models")
            self.assertEqual(client.call_args.args[0], self.host)
            method, path, body, headers = client.return_value.request.call_args.args
            self.assertEqual((method, path, body), ("GET", "/v1/models", None))
            self.assertEqual(headers["Authorization"], "Bearer " + self.token)


if __name__ == "__main__":
    unittest.main()
