"""Regression tests for portable systemd group handling in install.sh."""

import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "scripts" / "install.sh"


class InstallerGroupTests(unittest.TestCase):
    def stage_service(self, serial_group, port_exists=True, override=None, ok=True):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bindir = tmp / "bin"
            bindir.mkdir()
            for name in ("btattach", "btmgmt"):
                helper = bindir / name
                helper.write_text("#!/bin/sh\nexit 0\n")
                helper.chmod(0o755)
            escape = bindir / "systemd-escape"
            escape.write_text("#!/bin/sh\necho dev-test.device\n")
            escape.chmod(0o755)
            # Simulate the tty's owning group, not the symlink's owning group.
            stat = bindir / "stat"
            stat.write_text(
                '#!/bin/sh\n'
                'if [ "$1" = "-Lc" ] && [ "$2" = "%G" ] && [ "$3" = "--" ]; then\n'
                f'    echo {serial_group}\n'
                'else\n'
                '    exit 2\n'
                'fi\n'
            )
            stat.chmod(0o755)
            target = tmp / "ttyUSB-test"
            port = tmp / "by-id" / "esp32"
            port.parent.mkdir()
            if port_exists:
                target.touch()
                port.symlink_to(target)
            env = dict(os.environ)
            env.update(
                DESTDIR=str(tmp / "stage"),
                AIRBRIDGE_USER="testuser",
                PATH=f"{bindir}:{env['PATH']}",
            )
            if override is not None:
                env["AIRBRIDGE_SERIAL_GROUP"] = override
            else:
                env.pop("AIRBRIDGE_SERIAL_GROUP", None)
            result = subprocess.run(
                ["bash", str(INSTALL), str(port)],
                env=env, capture_output=True, text=True, check=False,
            )
            if not ok:
                self.assertNotEqual(result.returncode, 0, result.stdout)
                return result.stderr
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            unit = tmp / "stage/etc/systemd/system/esp32-airbridge.service"
            return unit.read_text()

    def assert_service_group(self, unit, expected_group):
        self.assertIn("User=testuser\n", unit)
        self.assertIn(f"SupplementaryGroups={expected_group}\n", unit)
        self.assertNotRegex(unit, re.compile(r"^Group=", re.MULTILINE))
        self.assertNotIn("@SERIAL_GROUP@", unit)

    def test_arch_uses_device_uucp_group(self):
        self.assert_service_group(self.stage_service("uucp"), "uucp")

    def test_debian_uses_device_dialout_group(self):
        self.assert_service_group(self.stage_service("dialout"), "dialout")

    def test_offline_staging_supports_group_override(self):
        self.assert_service_group(
            self.stage_service("uucp", port_exists=False, override="uucp"), "uucp"
        )

    def test_offline_staging_preserves_dialout_default(self):
        self.assert_service_group(
            self.stage_service("uucp", port_exists=False), "dialout"
        )

    def test_root_owned_port_is_refused(self):
        self.assertIn("AIRBRIDGE_SERIAL_GROUP", self.stage_service("root", ok=False))

    def test_odd_group_name_is_refused(self):
        self.assertIn("invalid serial group",
                      self.stage_service("dialout", override="a|b", ok=False))


if __name__ == "__main__":
    unittest.main()
