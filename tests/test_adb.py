import unittest

from src.adb import build_scrcpy_camera_cmd, parse_adb_devices


class TestAdb(unittest.TestCase):
    def test_parse_adb_devices(self):
        sample = (
            "List of devices attached\n"
            "* daemon started successfully\n"
            "R5CR1234567\tdevice usb:1-2 product:panther model:Pixel_7 device:panther transport_id:1\n"
            "emulator-5554\toffline\n"
        )
        devices = parse_adb_devices(sample)
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0].serial, "R5CR1234567")
        self.assertEqual(devices[0].state, "device")
        self.assertEqual(devices[0].model, "Pixel_7")
        self.assertEqual(devices[0].product, "panther")
        self.assertEqual(devices[1].state, "offline")

    def test_build_scrcpy_camera_cmd(self):
        cmd = build_scrcpy_camera_cmd(
            "scrcpy",
            facing="front",
            size="1920x1080",
            fps=30,
            v4l2_sink="/dev/video2",
            serial="ABC123",
        )
        self.assertEqual(
            cmd,
            [
                "scrcpy",
                "--video-source=camera",
                "--camera-facing=front",
                "--camera-size=1920x1080",
                "--camera-fps=30",
                "--no-audio",
                "-s",
                "ABC123",
                "--v4l2-sink=/dev/video2",
            ],
        )


if __name__ == "__main__":
    unittest.main()
