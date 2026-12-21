from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import start_server as launcher


class EntryPointTests(unittest.TestCase):
    def test_active_app_reuses_session_without_starting_another_server(self):
        with (patch.object(launcher, "occupied", return_value=True),
              patch.object(launcher, "health", return_value={"lifecycle_protocol": "tabs-v1"}),
              patch.object(launcher, "open_page") as page,
              patch.object(launcher.subprocess, "Popen") as spawn):
            launcher.start()
            page.assert_called_once()
            spawn.assert_not_called()

    def test_unrelated_listener_is_never_stopped(self):
        with (patch.object(launcher, "occupied", return_value=True),
              patch.object(launcher, "health", return_value=None),
              patch.object(launcher.subprocess, "Popen") as spawn,
              patch.object(launcher, "stop_attempt") as stop):
            with self.assertRaises(RuntimeError):
                launcher.start()
            spawn.assert_not_called()
            stop.assert_not_called()

    def test_recently_closed_connection_is_not_an_active_listener(self):
        row = Mock(status="TIME_WAIT", laddr=Mock(ip="127.0.0.1", port=8765))
        with (patch.object(launcher.socket, "socket", side_effect=OSError),
              patch.object(launcher.psutil, "net_connections", return_value=[row])):
            self.assertFalse(launcher.occupied())
            row.status = "LISTEN"
            self.assertTrue(launcher.occupied())

    def test_dead_server_never_opens_page(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(launcher, "LOGS", Path(tmp)),
              patch.object(launcher, "occupied", return_value=False),
              patch.object(launcher.subprocess, "run", return_value=Mock(returncode=0)),
              patch.dict(launcher.os.environ),
              patch.object(launcher.subprocess, "Popen") as spawn,
              patch.object(launcher, "open_page") as page):
            spawn.return_value.poll.return_value = 2
            with self.assertRaises(RuntimeError):
                launcher.start()
            page.assert_not_called()
            spawn.return_value.terminate.assert_not_called()
