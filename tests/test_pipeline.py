import tempfile
import unittest
from pathlib import Path

from src.config import AppConfig, StreamSettings
from src.pipeline import FramePipeline, cv2, np


def _make_sample_jpeg(width: int = 320, height: int = 240) -> bytes:
    if cv2 is not None and np is not None:
        img = np.zeros((height, width, 3), dtype=np.uint8)
        img[:, : width // 2] = (255, 0, 0)
        ok, buf = cv2.imencode(".jpg", img)
        assert ok
        return buf.tobytes()
    return b"\xff\xd8\xff\xe0test-jpeg-bytes\xff\xd9"


class TestPipeline(unittest.TestCase):
    def test_snapshot_and_status_without_vcam(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(enable_vcam=False, output_dir=Path(tmp))
            settings = StreamSettings(width=320, height=240)
            pipeline = FramePipeline(cfg, settings)

            with self.assertRaises(RuntimeError):
                pipeline.save_snapshot()

            sample_jpeg = _make_sample_jpeg(320, 240)
            out = pipeline.process_jpeg(sample_jpeg)
            self.assertTrue(len(out) > 0)

            snap_path = pipeline.save_snapshot()
            self.assertTrue(snap_path.is_file())
            self.assertEqual(snap_path.read_bytes(), out)

            if cv2 is not None:
                settings.update({"rotation": 90, "flip_h": True})
                transformed = pipeline.process_jpeg(sample_jpeg)
                self.assertTrue(len(transformed) > 0)
                decoded = cv2.imdecode(np.frombuffer(transformed, dtype=np.uint8), cv2.IMREAD_COLOR)
                self.assertEqual(decoded.shape[:2], (240, 320))
                # Left/right pillarbox columns should be black (aspect ratio preserved, not stretched)
                self.assertEqual(int(decoded[120, 0].sum()), 0)

                rec_path = pipeline.start_recording()
                pipeline.process_jpeg(sample_jpeg)
                stopped = pipeline.stop_recording()
                self.assertEqual(stopped, rec_path)
                self.assertTrue(rec_path.is_file())

            status = pipeline.get_status()
            self.assertTrue(status["connected"])
            self.assertGreaterEqual(status["total_frames"], 1)
            self.assertFalse(status["vcam_enabled"])
            pipeline.close()


if __name__ == "__main__":
    unittest.main()
