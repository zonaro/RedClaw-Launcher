"""GTK4 AppImage tests; no Flutter dependency remains."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STRIP = ROOT / "scripts/strip_host_graphics_libs.sh"
LAUNCHER = ROOT / "scripts/AppRun"
SCRCPY = ROOT / "integrations/scrcpy-installer/install.sh"


class NativeAppImageTests(unittest.TestCase):
    def test_strips_host_gpu_libraries_not_gtk(self):
        with tempfile.TemporaryDirectory() as tmp:
            libs = Path(tmp) / "usr/lib"
            libs.mkdir(parents=True)
            for name in ("libEGL.so.1", "libGL.so.1", "libgbm.so.1",
                         "libdrm.so.2", "libwayland-client.so.0"):
                (libs / name).write_bytes(b"host-specific")
            (libs / "libgtk-4.so.1").write_bytes(b"keep")
            (libs / "libadwaita-1.so.0").write_bytes(b"keep")
            subprocess.run(["bash", str(STRIP), tmp], check=True, capture_output=True)
            self.assertEqual(sorted(p.name for p in libs.iterdir()),
                             ["libadwaita-1.so.0", "libgtk-4.so.1"])

    def test_scripts_and_bundled_scrcpy_syntax(self):
        self.assertTrue(SCRCPY.is_file())
        for path in (STRIP, LAUNCHER, SCRCPY,
                     ROOT / "scripts/build-appimage.sh",
                     ROOT / "scripts/smoke-appimage.sh"):
            with self.subTest(path=path):
                subprocess.run(["bash", "-n", str(path)], check=True)

    def test_native_app_run_diagnostics(self):
        response = subprocess.run(["bash", str(LAUNCHER), "--redclaw-diagnostics"],
                                  check=True, capture_output=True, text=True)
        self.assertIn("GTK4 / libadwaita", response.stdout)
        self.assertIn("Backend:", response.stdout)

    def test_bundled_installer_must_fail_closed_if_checksum_missing(self):
        content = SCRCPY.read_text(encoding="utf-8")
        self.assertIn('die "official SHA256SUMS.txt unavailable;', content)
        self.assertNotIn("checksum file unavailable; skipping verification", content)


if __name__ == "__main__":
    unittest.main()
