"""No model downloads. Tests run offline with the optional AI dependencies installed."""
import hashlib
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from analysis import probe
from test_export import packets

HAVE_AI = all(find_spec(m) for m in ("torch", "av", "cv2", "spandrel"))
if HAVE_AI:
    from enhance.engine import windows, tiles
    from enhance.video import crop, export_ai, target
    from enhance.weights import checked


class Dummy:
    def __init__(self, *args):
        from types import SimpleNamespace
        self.device = SimpleNamespace(type="cpu")

    def frames(self, source):
        for stamp, rgb in source:
            yield stamp, rgb.repeat(2, axis=0).repeat(2, axis=1)


@unittest.skipUnless(HAVE_AI, "Requires optional AI environment")
class EnhancementTests(unittest.TestCase):
    def test_overlap_and_final_window_keep_every_frame_once(self):
        for length in range(36):
            result = []
            for batch, a, b in windows(iter(range(length)), 8, 3):
                self.assertLessEqual(len(batch), 14)
                self.assertEqual(a, min(3, len(result)))
                self.assertEqual(len(batch)-b, min(3, length - batch[b-1] - 1))
                result.extend(batch[a:b])
            self.assertEqual(result, list(range(length)))

    def test_tiles_cover_every_pixel_once(self):
        mask = np.zeros((696, 522), dtype=int)
        for (x,y,r,b), (l,t,u,v) in tiles(*mask.shape, 160):
            mask[y:b,x:r] += 1
            self.assertTrue(0 <= l <= x < r <= u <= mask.shape[1])
            self.assertTrue(0 <= t <= y < b <= v <= mask.shape[0])
        self.assertTrue((mask == 1).all())

    def test_native_crop_and_single_sizes(self):
        rgb = np.arange(16*16*3).reshape(16,16,3)
        view = dict(w=6,h=8,mode="full",xy=[[0,0],[6,4]])
        np.testing.assert_equal(crop(rgb, view, .5), rgb[2:10,3:9])
        self.assertEqual(target(dict(w=522,h=696,mode="full")), (1080,1440))
        self.assertEqual(target(dict(w=540,h=720,mode="single")), (1080,1440))

    def test_corrupt_model_is_rejected_without_fetch(self):
        with tempfile.TemporaryDirectory() as temp:
            f = Path(temp) / "model"
            f.write_bytes(b"bad")
            with patch.dict("enhance.weights.FILES", {"test": (f, "", hashlib.sha256(b"ok").hexdigest())}):
                with self.assertRaisesRegex(ValueError, "校验失败"):
                    checked("test")

    def test_hdr_rejected_before_loading_weights(self):
        with self.assertRaisesRegex(ValueError, "SDR"):
            export_ai(None, None, {"colors":{"color_transfer":"arib-std-b67"}},
                      1, [], {}, "detail", "cpu", 160, None)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    @patch("enhance.video.Engine", Dummy)
    def test_vfr_audio_colors_duration_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            original = path / "原片 01.mp4"
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi",
                "-i", "testsrc2=s=160x128:r=60:d=1", "-f", "lavfi", "-i", "sine=duration=1",
                "-vf", "settb=1/600,setpts='10*N+6*between(N,12,23)'",
                "-enc_time_base:v", "filter", "-fps_mode:v", "passthrough",
                "-c:v", "libx264", "-threads", "1", "-video_track_timescale", "600",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-c:a", "aac", original], check=True)
            before = original.read_bytes()
            def audio_data(f):
                return subprocess.check_output(["ffmpeg", "-v", "error", "-i", f, "-map", "0:a:0",
                                                "-c:a", "copy", "-f", "adts", "-"])
            info = probe(original)
            def render():
                directory = export_ai(original, path, info, 60, [dict(id=1,mode="single",w=160,h=128)],
                                      {}, "fast", "cpu", 160, None)
                return directory / "增强" / "01.mp4"
            output = render()
            result = probe(output)
            self.assertEqual((result["width"], result["height"]), (320, 256))
            self.assertEqual(packets(original)[0], packets(output)[0])
            self.assertEqual(info["duration"], result["duration"])
            self.assertEqual(info["colors"], result["colors"])
            self.assertEqual(audio_data(original), audio_data(output))
            with patch.object(Dummy, "frames", side_effect=RuntimeError("GPU error")):
                with self.assertRaisesRegex(ValueError, "GPU error"):
                    render()
            self.assertEqual(original.read_bytes(), before)
            self.assertTrue(output.exists())
            self.assertEqual(len(list(path.iterdir())), 2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    @patch("enhance.video.Engine", Dummy)
    def test_rotation_silent_and_pcm(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for pcm in (False, True):
                movie = root / f"input-{pcm}.mov"
                args = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x128:r=24:d=0.25"]
                if pcm:
                    args += ["-f", "lavfi", "-i", "sine=duration=0.25", "-c:a", "pcm_s16le"]
                subprocess.run([*args, "-c:v", "libx264", "-threads", "1", movie], check=True)
                rotated = root / f"turned-{pcm}.mov"
                subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", movie,
                                "-map", "0", "-c", "copy", rotated], check=True)
                info = probe(rotated)
                self.assertEqual((info["width"], info["height"]), (128,160))
                out = export_ai(rotated, root, info, 24, [dict(id=1,mode="single",w=128,h=160)],
                                {}, "fast", "cpu", 160, None)
                video = out / "增强" / "01.mp4"
                result = probe(video)
                self.assertEqual(result["audio"], "aac" if pcm else None)
                self.assertEqual((result["width"],result["height"]), (256,320))
                self.assertEqual(packets(video)[0], packets(rotated)[0])
                self.assertFalse((out/"audio.m4a").exists())
