"""This Windows PC: the game's process and telemetry switch, addresses, router port and hotkey.

Closing the game sends its window the same message as Alt+F4. Nothing here touches the game's
memory, files (other than the one telemetry line the player asks for) or its anti-cheat.
"""

import ctypes
from ctypes import wintypes as w
import ipaddress
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import threading
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
import winreg
from xml.etree import ElementTree

from .career import Refused, check

STEAM_APP = "3059520"
GAME_EXES = ("f1_25.exe",)
WM_CLOSE = 0x0010

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
iphlpapi = ctypes.WinDLL("iphlpapi")
kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
kernel32.CloseHandle.argtypes = [w.HANDLE]
WindowCallback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user32.EnumWindows.argtypes = [WindowCallback, w.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.IsWindowVisible.argtypes = [w.HWND]


def patient(job, *args, **options):
    """Try again for a moment: a virus scanner can hold a file that was just written."""
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return job(*args, **options)
        except PermissionError:
            time.sleep(wait)
    return job(*args, **options)


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("usage", w.DWORD),
        ("pid", w.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", w.DWORD),
        ("threads", w.DWORD),
        ("parent", w.DWORD),
        ("priority", w.LONG),
        ("flags", w.DWORD),
        ("name", w.WCHAR * 260),
    ]


kernel32.Process32FirstW.argtypes = [w.HANDLE, ctypes.POINTER(ProcessEntry)]
kernel32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(ProcessEntry)]


# ---------------------------------------------------------------- the game's process


def processes(names):
    """IDs of the running programs with one of these file names."""
    return [pid for pid, name in programs() if name.lower() in names]


def programs():
    """(ID, file name) of every running program."""
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)
    if snap == w.HANDLE(-1).value:
        return []
    entry = ProcessEntry(size=ctypes.sizeof(ProcessEntry))
    found = []
    try:
        more = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            found.append((entry.pid, entry.name))
            more = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return found


def game_running(names=GAME_EXES):
    return bool(processes(names))


def game_build():
    """Which build of the game is installed, or None. The shops have different ones."""
    shop, folder = "steam", steam_game()
    if not folder:
        shop, folder = "ea", ea_game()
    if not folder:
        return None
    try:
        with open(folder / "F1_25.exe", "rb") as exe:
            head = exe.read(4096)
        at = int.from_bytes(head[60:64], "little")
        stamp = head[at + 8 : at + 12]
        return [shop, int.from_bytes(stamp, "little")] if len(stamp) == 4 else None
    except OSError:
        return None


def udp_rivals(port):
    """Other programs that listen on this UDP port. Windows lets them, without any data."""
    size = w.DWORD(0)
    table = None
    for _ in range(4):  # the table can grow between asking for its size and reading it
        code = iphlpapi.GetExtendedUdpTable(table, ctypes.byref(size), False, 2, 1, 0)
        if code != 122:
            break
        table = ctypes.create_string_buffer(size.value)
    if code or table is None:
        return []
    count = int.from_bytes(table.raw[:4], "little")
    pids = {
        pid
        for _, number, pid in struct.iter_unpack("<III", table.raw[4 : 4 + 12 * count])
        if socket.ntohs(number & 0xFFFF) == port and pid != os.getpid()
    }
    return sorted({name for pid, name in programs() if pid in pids}) if pids else []


def windows_of(pids):
    found = []

    @WindowCallback
    def visit(hwnd, _):
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found


def close_game(names=GAME_EXES, timeout=60):
    """Close the game like Alt+F4 does and wait until it is really gone."""
    end = time.monotonic() + timeout
    asked = 0.0
    while pids := processes(names):
        if time.monotonic() > end:
            raise Refused("F1 25 didn't close. Press Alt+F4 in the game")
        if time.monotonic() - asked > 5:
            asked = time.monotonic()
            for hwnd in windows_of(pids):
                if not user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
                    check(
                        ctypes.get_last_error() != 5,
                        "F1 25 runs as administrator, so F1 Co-op can't close it. Press Alt+F4 "
                        "in the game, and turn off Run as administrator for Steam and the game",
                    )
        time.sleep(0.25)


def steam_folder():
    """Where Steam itself is installed, or None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except OSError:
        return None


def steam_game():
    """The game folder from Steam's own library list, or None."""
    steam = steam_folder()
    try:
        text = (steam / "steamapps/libraryfolders.vdf").read_text("utf-8", "replace")
    except (OSError, TypeError):
        return None
    for raw in re.findall(r'"path"\s+"([^"]+)"', text):
        root = Path(raw.replace("\\\\", "\\")) / "steamapps"
        if (root / f"appmanifest_{STEAM_APP}.acf").is_file():
            folder = root / "common/F1 25"
            return folder if folder.is_dir() else None
    return None


def ea_game():
    """The game folder when it came from the EA app, or None."""
    for path in (r"SOFTWARE\EA Games\F1 25", r"SOFTWARE\WOW6432Node\EA Games\F1 25"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                folder = Path(winreg.QueryValueEx(key, "Install Dir")[0])
        except OSError:
            continue
        if (folder / "F1_25.exe").is_file():
            return folder
    return None


def game_folder():
    return steam_game() or ea_game()


def start_program(target):
    """target is "steam" for the game itself, or the path of a program the player chose."""
    if target == "steam":
        if steam_game():
            os.startfile(f"steam://rungameid/{STEAM_APP}")
            return
        folder = ea_game()
        check(folder, "F1 25 wasn't found. Choose its .exe under Settings, This PC")
        target = folder / "F1_25.exe"
    path = Path(target)
    check(path.is_file() and path.suffix.lower() == ".exe", f"{path.name} isn't there")
    os.startfile(path, cwd=path.parent)


def show_file(path):
    subprocess.Popen(f'explorer /select,"{path}"')


def make_shortcut(folder):
    """F1 Co-op on the desktop. `folder` is where it was unzipped."""
    program = folder / "runtime/pythonw.exe"
    if not program.is_file():
        return False
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:COOP_LINK); "
        "$s.TargetPath = $env:COOP_EXE; $s.Arguments = '-X utf8 -m coop'; "
        "$s.WorkingDirectory = $env:COOP_DIR; $s.Save()"
    )
    link = desktop() / "F1 Co-op.lnk"
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=os.environ | dict(COOP_LINK=str(link), COOP_EXE=str(program), COOP_DIR=str(folder)),
        creationflags=subprocess.CREATE_NO_WINDOW,
        capture_output=True,
        timeout=60,
    )
    return done.returncode == 0 and link.is_file()


# ---------------------------------------------------------------- the telemetry switch


def _folder(number):
    buffer = ctypes.create_unicode_buffer(260)
    shell32.SHGetFolderPathW(None, number, None, 0, buffer)
    return Path(buffer.value)


def documents():
    return _folder(5)


def desktop():
    return _folder(0x10)


def telemetry_file():
    return documents() / "My Games/F1 25/hardwaresettings/hardware_settings_config.xml"


LOCKED = (
    "Windows can't open F1 25's settings file. If your Documents folder is in OneDrive, "
    "right-click My Games there and choose Always keep on this device"
)
UDP_LINE = re.compile(rb"<udp\b[^>]*/>")


def telemetry(path=None):
    """The game's telemetry settings, or None when the game has never run on this PC."""
    try:
        line = UDP_LINE.search((path or telemetry_file()).read_bytes())
    except FileNotFoundError:
        return None
    except OSError:
        return dict(line="", on=False, port=0, format="", local=False, locked=True)
    if not line:
        return None
    found = dict(re.findall(r'(\w+)="([^"]*)"', line[0].decode("utf-8", "replace")))
    return dict(
        line=line[0].decode("utf-8"),
        on=found.get("enabled") == "true",
        port=int(found.get("port", "0") or 0),
        format=found.get("format", ""),
        local=found.get("ip") == "127.0.0.1" and found.get("broadcast") != "true",
        locked=False,
    )


def write_telemetry(line, path=None, running=None):
    check(
        not (game_running() if running is None else running),
        "Close F1 25 first. It overwrites its settings when it exits",
    )
    path = path or telemetry_file()
    data = path.read_bytes()
    check(len(UDP_LINE.findall(data)) == 1, "The game's settings file looks unusual")
    changed = UDP_LINE.sub(lambda _: line.encode("utf-8"), data)
    ElementTree.fromstring(changed)
    part = path.with_suffix(".coop")
    part.write_bytes(changed)
    patient(os.replace, part, path)


def enable_telemetry(port, path=None, running=None):
    """Switch telemetry on for this PC only. Returns the old line so it can be put back."""
    now = telemetry(path)
    check(now is not None, "Start F1 25 once first, so it creates its settings")
    check(not now["locked"], LOCKED)
    line = now["line"]
    for key, value in dict(
        enabled="true", broadcast="false", ip="127.0.0.1", port=port, format="2026"
    ).items():
        attribute = f'{key}="{value}"'
        line, hits = re.subn(rf'\b{key}="[^"]*"', attribute, line)
        if not hits:
            line = line.replace("<udp ", f"<udp {attribute} ")
    write_telemetry(line, path, running)
    return now["line"]


# ---------------------------------------------------------------- how a friend can reach this PC

TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def addresses():
    """This PC's addresses, most useful for a friend elsewhere first."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            found.add(ipaddress.ip_address(info[4][0].split("%")[0]))
    except OSError:
        pass
    usable = [
        a
        for a in found
        if not (a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified)
        and (a.version == 4 or a.is_global)
    ]

    def order(a):
        vpn = a.version == 4 and a in TAILSCALE
        return (0 if vpn else 1 if a.version == 4 else 2, str(a))

    return [str(a) for a in sorted(usable, key=order)]


def has_vpn():
    return any(
        ipaddress.ip_address(a) in TAILSCALE for a in addresses() if ":" not in a
    )


class Router:
    """One port opened through UPnP, only when the host asks, and closed again on exit."""

    KINDS = ("WANIPConnection:1", "WANIPConnection:2", "WANPPPConnection:1")

    def __init__(self, target=("239.255.255.250", 1900), wait=3):
        self.url = self.kind = self.local = None
        self.port = None
        self.open = build_opener(ProxyHandler({})).open
        for location, sender in self._discover(target, wait):
            try:
                self._describe(location, sender)
            except (OSError, ValueError, ElementTree.ParseError):
                continue
            if self.url:
                return
        raise Refused(
            "Your router doesn't open ports by itself. Use Tailscale, or forward the port"
        )

    @staticmethod
    def _discover(target, wait):
        seen = set()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.5)
            for kind in (
                "urn:schemas-upnp-org:device:InternetGatewayDevice:1",
                "urn:schemas-upnp-org:device:InternetGatewayDevice:2",
            ):
                sock.sendto(
                    (
                        "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
                        f'MAN: "ssdp:discover"\r\nMX: 2\r\nST: {kind}\r\n\r\n'
                    ).encode(),
                    target,
                )
            end = time.monotonic() + wait
            while time.monotonic() < end:
                try:
                    reply, sender = sock.recvfrom(4096)
                except TimeoutError:
                    continue
                except OSError:
                    break
                hit = re.search(rb"(?im)^location:\s*(\S+)", reply)
                if hit and hit[1] not in seen:
                    seen.add(hit[1])
                    yield hit[1].decode("ascii", "replace"), sender[0]

    def _describe(self, location, sender):
        parts = urlsplit(location)
        # Only talk to the device that answered, and only inside the home network.
        if parts.scheme != "http" or parts.hostname != sender:
            return
        if not ipaddress.ip_address(sender).is_private:
            return
        with self.open(location, timeout=5) as page:
            tree = ElementTree.fromstring(page.read(500_000))
        for service in tree.iter():
            if not service.tag.endswith("}service"):
                continue
            field = {c.tag.split("}")[1]: (c.text or "").strip() for c in service}
            kind = field.get("serviceType", "")
            if kind.endswith(self.KINDS):
                url = urljoin(location, field["controlURL"])
                if urlsplit(url).hostname != sender:
                    continue
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                    probe.connect((sender, parts.port or 80))
                    self.local = probe.getsockname()[0]
                self.url, self.kind = url, kind
                return

    def _call(self, action, **values):
        body = "".join(f"<{k}>{v}</{k}>" for k, v in values.items())
        envelope = (
            '<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/'
            'envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f'<s:Body><u:{action} xmlns:u="{self.kind}">{body}</u:{action}></s:Body>'
            "</s:Envelope>"
        )
        request = Request(
            self.url,
            envelope.encode(),
            {
                "Content-Type": 'text/xml; charset="utf-8"',
                "SOAPAction": f'"{self.kind}#{action}"',
            },
        )
        with self.open(request, timeout=8) as reply:
            return reply.read(100_000).decode("utf-8", "replace")

    def map(self, port):
        """Open the port and return this home's public address."""
        try:
            hit = re.search(
                r"<NewExternalIPAddress>\s*([0-9.]+)", self._call("GetExternalIPAddress")
            )
            public = ipaddress.ip_address(hit[1]) if hit else None
            check(
                public is not None and public.is_global,
                "Your provider shares one address between homes, so a port can't help. "
                "Use Tailscale",
            )
            self._call(
                "AddPortMapping",
                NewRemoteHost="",
                NewExternalPort=port,
                NewProtocol="TCP",
                NewInternalPort=port,
                NewInternalClient=self.local,
                NewEnabled=1,
                NewPortMappingDescription="F1 Co-op",
                NewLeaseDuration=0,
            )
        except OSError:
            raise Refused("Your router refused to open the port. Use Tailscale") from None
        self.port = port
        return str(public)

    def unmap(self):
        if self.port is None:
            return
        try:
            self._call(
                "DeletePortMapping",
                NewRemoteHost="",
                NewExternalPort=self.port,
                NewProtocol="TCP",
            )
        except OSError:
            pass
        self.port = None


# ---------------------------------------------------------------- hotkey, sound and window


class Hotkey(threading.Thread):
    """Ctrl+Alt+R works while the game has the screen. Windows delivers it to this app only."""

    def __init__(self, action, key="R"):
        super().__init__(daemon=True)
        self.action, self.key = action, ord(key)
        self.ready = threading.Event()
        self.works = False

    def run(self):
        self.thread = kernel32.GetCurrentThreadId()
        self.works = bool(user32.RegisterHotKey(None, 1, 0x4000 | 1 | 2, self.key))
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        self.ready.set()
        if not self.works:
            return
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self.action()
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self.works:
            user32.PostThreadMessageW(self.thread, 0x0012, 0, 0)


def chime(urgent=False):
    """A sound you can hear over the engine when your friend wants something."""
    import winsound

    def play():
        try:
            for tone in (880, 1175, 1568) if urgent else (988,):
                winsound.Beep(tone, 160)
        except RuntimeError:
            pass

    threading.Thread(target=play, daemon=True).start()


def message(text):
    ctypes.windll.user32.MessageBoxW(None, text, "F1 Co-op", 0x40040)  # information, on top


def open_window(url):
    """Show the app in its own Edge window, or in the default browser."""
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.is_file():
            subprocess.Popen(
                [str(edge), f"--app={url}", "--window-size=1320,900"],
                close_fds=True,
            )
            return
    os.startfile(url)
