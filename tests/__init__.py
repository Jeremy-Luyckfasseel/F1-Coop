"""Nothing in the tests may reach the internet, the real game's settings or the desktop."""

from pathlib import Path

from coop import meet, pc

meet.NTFY, meet.MQTT, meet.STUN = None, None, ()
pc.telemetry_file = lambda: Path("no-such-folder/none.xml")
pc.desktop = lambda: Path("no-such-folder")
