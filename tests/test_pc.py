"""This PC: closing the game, the telemetry switch, the router and the hotkey. Uses stand-ins only."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import subprocess
import sys
import threading
import unittest
from unittest import mock

from coop import career, packs, pc
from coop.career import Refused

from .helpers import Folder, until

XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>
<hardware_settings_config version="1">\r
  <motion><udp enabled="false" broadcast="false" ip="127.0.0.1" port="20777" sendRate="20" format="2026" yourTelemetry="restricted" onlineNames="off" /></motion>\r
  <other name="é" />\r
</hardware_settings_config>
"""


class CloseGame(unittest.TestCase):
    def window(self, buttons):
        code = f"import ctypes; ctypes.windll.user32.MessageBoxW(0, 'F1 Co-op test', 'Test', {buttons})"
        job = subprocess.Popen([sys.executable, "-c", code])
        self.addCleanup(job.wait)
        self.addCleanup(job.kill)
        until(lambda: pc.windows_of([job.pid]))
        return job, mock.patch.object(pc, "processes", lambda names: [] if job.poll() is not None else [job.pid])

    def test_closes_like_alt_f4(self):
        job, only_this = self.window(0)
        with only_this:
            pc.close_game(timeout=10)
        self.assertIsNotNone(job.poll())

    def test_a_game_that_will_not_close_is_left_alone(self):
        job, only_this = self.window(4)  # Yes/No boxes ignore the close message
        with only_this, self.assertRaisesRegex(Refused, "didn't close"):
            pc.close_game(timeout=1)
        self.assertIsNone(job.poll())

    def test_finds_programs_by_name(self):
        name = sys.executable.replace("/", "\\").rsplit("\\", 1)[1].lower()
        self.assertTrue(pc.processes((name,)))
        self.assertFalse(pc.game_running(("no-such-game.exe",)))
        pc.close_game(("no-such-game.exe",))


class Administrator(unittest.TestCase):
    def test_a_game_run_as_administrator_is_explained(self):
        def refuse(*_):
            pc.ctypes.set_last_error(5)
            return 0

        with (
            mock.patch.object(pc, "processes", lambda names: [1]),
            mock.patch.object(pc, "windows_of", lambda pids: [1]),
            mock.patch.object(pc.user32, "PostMessageW", refuse),
            self.assertRaisesRegex(Refused, "administrator"),
        ):
            pc.close_game(timeout=5)


class Telemetry(Folder):
    def setUp(self):
        super().setUp()
        self.file = self.folder / "settings.xml"
        self.file.write_bytes(XML.encode())

    def test_on_and_back_without_a_trace(self):
        self.assertFalse(pc.telemetry(self.file)["on"])
        before = pc.enable_telemetry(20777, self.file, running=False)
        now = pc.telemetry(self.file)
        self.assertTrue(now["on"] and now["local"])
        self.assertIn('yourTelemetry="restricted"', now["line"])
        pc.write_telemetry(before, self.file, running=False)
        self.assertEqual(self.file.read_bytes(), XML.encode())

    def test_other_programs_settings_are_changed_back_too(self):
        custom = XML.replace('ip="127.0.0.1"', 'ip="192.168.1.9"').replace('format="2026"', 'format="2023"')
        self.file.write_bytes(custom.encode())
        before = pc.enable_telemetry(20888, self.file, running=False)
        self.assertEqual(pc.telemetry(self.file)["port"], 20888)
        pc.write_telemetry(before, self.file, running=False)
        self.assertEqual(self.file.read_bytes(), custom.encode())

    def test_never_while_the_game_runs(self):
        with self.assertRaises(Refused):
            pc.enable_telemetry(20777, self.file, running=True)
        self.assertEqual(self.file.read_bytes(), XML.encode())

    def test_a_locked_file_is_not_a_missing_one(self):
        self.assertTrue(pc.telemetry(self.folder)["locked"])  # a folder can't be read as a file
        with self.assertRaisesRegex(Refused, "OneDrive"):
            pc.enable_telemetry(20777, self.folder, running=False)

    def test_strange_files_are_left_alone(self):
        for text in ("", "<a/>", XML.replace("<motion>", '<motion><udp enabled="true" />'), XML.replace("</motion>", "")):
            self.file.write_bytes(text.encode())
            with self.subTest(text=text[:20]), self.assertRaises((Refused, SyntaxError)):
                pc.enable_telemetry(20777, self.file, running=False)
            self.assertEqual(self.file.read_bytes(), text.encode())
        self.assertIsNone(pc.telemetry(self.folder / "missing.xml"))


class FakeRouter(BaseHTTPRequestHandler):
    public = "8.8.8.8"
    calls = []

    def log_message(self, *args):
        pass

    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.answer(
            b'<root xmlns="urn:schemas-upnp-org:device-1-0"><device><serviceList><service>'
            b"<serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType>"
            b"<controlURL>/control</controlURL></service></serviceList></device></root>"
        )

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.calls.append(self.headers["SOAPAction"].split("#")[1].strip('"'))
        self.answer(f"<a><NewExternalIPAddress>{self.public}</NewExternalIPAddress></a>".encode())


class RouterPort(unittest.TestCase):
    def setUp(self):
        FakeRouter.calls = []
        web = HTTPServer(("127.0.0.1", 0), FakeRouter)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind(("127.0.0.1", 0))
        self.addCleanup(udp.close)

        def discover():
            try:
                while True:
                    _, sender = udp.recvfrom(2000)
                    udp.sendto(f"HTTP/1.1 200 OK\r\nLOCATION: http://127.0.0.1:{web.server_port}/d.xml\r\n\r\n".encode(), sender)
            except OSError:
                pass

        threading.Thread(target=discover, daemon=True).start()
        self.at = udp.getsockname()

    def test_opens_and_closes_one_port(self):
        router = pc.Router(self.at, wait=2)
        self.assertEqual(router.map(28516), "8.8.8.8")
        router.unmap()
        router.unmap()
        self.assertEqual(FakeRouter.calls, ["GetExternalIPAddress", "AddPortMapping", "DeletePortMapping"])

    def test_shared_addresses_are_explained(self):
        with mock.patch.object(FakeRouter, "public", "100.70.1.1"), self.assertRaisesRegex(Refused, "shares one address"):
            pc.Router(self.at, wait=2).map(28516)

    def test_no_router(self):
        with self.assertRaisesRegex(Refused, "Tailscale"):
            pc.Router(("127.0.0.1", 9), wait=0.2)


class Rest(Folder):
    def test_hotkey(self):
        hit = threading.Event()
        key = pc.Hotkey(hit.set, "K")
        key.start()
        self.assertTrue(key.ready.wait(5))
        self.addCleanup(key.stop)
        if not key.works:
            self.skipTest("Another program has Ctrl+Alt+K")
        pc.user32.PostThreadMessageW(key.thread, 0x0312, 1, 0)
        self.assertTrue(hit.wait(5))

    def test_programs(self):
        with self.assertRaises(Refused):
            pc.start_program(str(self.folder / "missing.exe"))
        with mock.patch.object(pc, "steam_game", lambda: None), mock.patch.object(pc, "ea_game", lambda: None):
            with self.assertRaises(Refused):
                pc.start_program("steam")

    def test_game_build(self):
        exe = bytearray(4096)
        exe[60:64] = (128).to_bytes(4, "little")
        exe[136:140] = (1794312636).to_bytes(4, "little")
        (self.folder / "F1_25.exe").write_bytes(exe)
        with mock.patch.object(pc, "steam_game", lambda: self.folder):
            self.assertEqual(pc.game_build(), ["steam", 1794312636])
        with mock.patch.object(pc, "steam_game", lambda: self.folder / "gone"):
            self.assertIsNone(pc.game_build())

    def test_addresses_are_usable_by_a_friend(self):
        for a in pc.addresses():
            self.assertFalse(a.startswith(("127.", "169.254.", "fe80")))

    def test_installed_packs(self):
        for name, text in (("a", '{"id": "swofty.swofty-seasons-2016", "version": "1.0.18"}'), ("b", "broken")):
            (self.folder / "addons" / name).mkdir(parents=True)
            (self.folder / "addons" / name / "swofty.json").write_text(text)
        have = packs.installed(self.folder)
        self.assertTrue(packs.for_year(2016, have)["ready"])
        self.assertFalse(packs.for_year(2017, have)["ready"])
        self.assertTrue(packs.for_year(2026, {})["ready"])
        self.assertEqual(career.PLAYERS, ("host", "guest"))


if __name__ == "__main__":
    unittest.main()
