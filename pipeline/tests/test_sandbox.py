"""Runs a small application in the real sandbox. Needs Docker, sudo and the image alreadybuilt-check, so it only runs with SANDBOX_TESTS=1."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import run_app  # noqa: E402
import recipe as recipes  # noqa: E402
from sandbox import docker  # noqa: E402

APP = '''
import http.server, socket, sys
def reachable(host, port):
    try:
        socket.create_connection((host, port), 3).close()
        return "yes"
    except OSError:
        return "no"
if "--menu" in sys.argv:
    print("1. New booking  2. Quit", sys.stdin.isatty())
    input("Choose: ")
if "--probe" in sys.argv:
    print("internet", reachable("1.1.1.1", 443), "host", reachable("172.17.0.1", 22), "redis", reachable("127.0.0.1", 6379))
    sys.exit()
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(500 if self.path == "/broken" else 200)
        self.end_headers()
        self.wfile.write(b"<h1>Bookings</h1><button>Book</button>")
http.server.HTTPServer(("127.0.0.1", 8000), Page).serve_forever()
'''
FETCH = '''
import sys, urllib.request
for url in sys.argv[1:]:
    try:
        print(urllib.request.urlopen(url, timeout=20).status)
    except Exception as error:
        print(type(error).__name__)
'''
RECIPE = {
    "is_application": True, "runnable": True, "reason": "", "category": "scheduling", "app_type": "web", "verify": "web",
    "image": "python:3.12-bookworm", "packages": [], "php_extensions": [], "node": None, "services": [], "env": [], "config_files": [],
    "setup": [], "build": None, "run": "python app.py", "test": None, "example": None, "port": 8000, "open": "/", "request_body": None,
    "extension_dir": None,
}


@unittest.skipUnless(os.environ.get("SANDBOX_TESTS"), "needs Docker, set SANDBOX_TESTS=1")
class SandboxTest(unittest.TestCase):
    def attempt(self, **changes):
        recipe = {**RECIPE, **changes}
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder.chmod(0o755)
        (folder / "repo").mkdir()
        (folder / "repo" / "app.py").write_text(APP)
        (folder / "repo" / "fetch.py").write_text(FETCH)
        self.assertEqual(recipes.problems(recipe, folder / "repo"), [])
        result = run_app.attempt(folder / "repo", recipe, folder / "box", folder / "out")
        self.screenshot = (folder / "out" / "screenshot.jpg").is_file()
        return result

    def tearDown(self):
        self.assertEqual(docker("ps", "-aq", "--filter", "name=ab-").stdout, "")

    def test_web_application_with_service_and_config_file(self):
        result = self.attempt(services=["redis"], config_files=[{"path": "conf/app.ini", "content": "x=1", "purpose": "Settings"}],
                              setup=["test -f conf/app.ini"], test="python app.py --probe")
        self.assertTrue(result["ok"], json.dumps(result))
        self.assertTrue(self.screenshot)
        self.assertEqual(result["test"]["log"].strip(), "internet no host no redis yes")

    def test_installation_reaches_only_package_sources(self):
        result = self.attempt(setup=["python fetch.py https://example.com/ http://1.1.1.1/", "python fetch.py https://pypi.org/simple/pip/", "false"])
        self.assertEqual(result["step"], "setup")
        self.assertIn("refused example.com", result["network"])
        self.assertIn("refused 1.1.1.1", result["network"])
        self.assertIn("allowed pypi.org", result["network"])

    def test_no_root_and_limited_disk(self):
        result = self.attempt(setup=["test $(id -u) = 10001", "! touch /etc/x", "! head -c 16G /dev/zero > big", "rm -f big"])
        self.assertTrue(result["ok"], json.dumps(result))

    def test_extension_folder_cannot_be_a_link_to_the_host(self):
        self.assertIn("no manifest.json", self.attempt(app_type="extension", verify="extension", run=None, port=None, open=None, extension_dir="dist",
                                                       setup=["ln -s /etc dist"])["detail"])
        extension = "mkdir dist && echo '{\"manifest_version\": 3, \"name\": \"x\", \"version\": \"1\"}' > dist/manifest.json"
        result = self.attempt(app_type="extension", verify="extension", run=None, port=None, open=None, extension_dir="dist", setup=[extension])
        self.assertTrue(result["ok"], json.dumps(result))

    def test_terminal_program(self):
        result = self.attempt(app_type="cli", verify="terminal", run="python app.py --menu", port=None, open=None)
        self.assertTrue(result["ok"], json.dumps(result))
        self.assertIn("2. Quit True", result["facts"]["screen"])
        self.assertIn("exit code 1", self.attempt(app_type="cli", verify="terminal", run="python -c 1/0", port=None, open=None)["detail"])

    def test_failures_are_reported(self):
        self.assertIn("HTTP 500", self.attempt(open="/broken")["detail"])
        self.assertIn("changed source files", self.attempt(setup=["echo pass >> app.py"])["detail"])
        self.assertIn("exit code 3", self.attempt(setup=["exit 3"])["detail"])


if __name__ == "__main__":
    unittest.main()
