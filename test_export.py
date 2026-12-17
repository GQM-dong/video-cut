"""Exercise the actual MP4 muxer without committing video fixtures."""
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from analysis import probe
from export import export


def packets(source):
    data = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-of', 'json', '-select_streams', 'V:0',
        '-show_entries', 'packet=pts,dts:stream=time_base', source]))
    scale = Fraction(data['streams'][0]['time_base'])
    return (sorted(p['pts'] * scale for p in data['packets']),
            [p['dts'] for p in data['packets']])


class ExportTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requires FFmpeg')
    def test_preserves_irregular_timestamps_in_multiple_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'phone.mp4'
            # Two nearby timestamps straddle a nominal frame boundary. Rounding
            # both to the nearest 1/60 second would lose the distinction.
            subprocess.run([
                'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'lavfi',
                '-i', 'testsrc2=s=160x128:r=60:d=1',
                '-vf', "settb=1/600,setpts='10*N+6*between(N,12,23)'",
                '-enc_time_base:v', 'filter', '-fps_mode:v', 'passthrough',
                '-c:v', 'libx264', '-threads', '1', '-video_track_timescale', '600',
                source], check=True)
            expected, _ = packets(source)
            self.assertEqual(len(expected), 60)
            self.assertEqual(expected[24] - expected[23], Fraction(4,600))
            views = [dict(id=i, mode='full', w=96, h=128, xy=[[x, 0]]) for i, x in [(1,0), (2,64)]]
            result = export(source, Path(tmp), probe(source), 8, views, {}, 'x264', 2)
            for person in (1, 2):
                pts, dts = packets(result / '全身' / f'{person:02d}.mp4')
                self.assertEqual(pts, expected)
                self.assertTrue(all(a < b for a, b in zip(dts, dts[1:])))

    def test_failure_reports_cause_and_discards_staging_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'original.mp4'
            source.write_bytes(b'original')
            info = dict(fps=60, duration=1, audio='aac', colors={})
            view = dict(id=1, mode='full', w=96, h=128, xy=[[0, 0]])
            error = subprocess.CalledProcessError(234, ['ffmpeg'], stderr=b'Non-monotonic DTS')
            with patch('export.subprocess.run', side_effect=error):
                with self.assertRaisesRegex(ValueError, '时间戳'):
                    export(source, Path(tmp), info, 8, [view], {}, 'x264', 1)
            self.assertEqual(list(Path(tmp).iterdir()), [source])
            self.assertEqual(source.read_bytes(), b'original')
