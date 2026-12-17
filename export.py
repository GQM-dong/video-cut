"""One ffmpeg decode per batch. Move a separate, fixed-size crop for each view."""
import json
import math
import secrets
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from analysis import FFMPEG

LABEL = {"full": "全身", "close": "近景"}


def commands(views, info, rate):
    fps = info["fps"]
    times = np.arange(math.ceil(info["duration"] * fps)) / fps
    changes = {}
    for j, view in enumerate(views):
        coords = np.array(view["xy"])
        for axis, values in zip("xy", coords.T):
            positions = np.rint(np.interp(times * rate, np.arange(len(values)), values)).astype(int)
            for frame in np.flatnonzero(np.diff(positions)) + 1:
                changes.setdefault(frame, []).append(f"crop@d{j} {axis} {positions[frame]}")
    for frame in sorted(changes):
        # Issue just before the frame timestamp to avoid time-base rounding at e.g. 29.97 fps.
        yield f"{(frame - .25)/fps:.7f} " + ", ".join(changes[frame]) + ";\n"


def render(source, folder, info, rate, batch, encoder):
    with tempfile.TemporaryDirectory(prefix="fancam-") as tmp:
        moves = Path(tmp) / "move.txt"
        with moves.open("w") as out:
            out.writelines(commands(batch, info, rate))
        filters = ["[0:V:0]" + ("sendcmd=f=move.txt," if moves.stat().st_size else "")
                   + f"split={len(batch)}" + "".join(f"[in{i}]" for i in range(len(batch)))]
        outputs = []
        finals = []
        for i, view in enumerate(batch):
            mode = view["mode"]
            w, h = view["w"], view["h"]
            x, y = map(round, view["xy"][0])
            # Use a modest playback size; never reduce high-resolution crops.
            min_w, min_h = (540, 720) if mode == "full" else (360, 640)
            ow, oh = max(w, min_w), max(h, min_h)
            filters.append(f"[in{i}]crop@d{i}=w={w}:h={h}:x={x}:y={y}:exact=1,"
                           f"scale={ow}:{oh}:flags=lanczos,setsar=1,format=yuv420p[out{i}]")
            dest = folder / LABEL[mode] / f"{view['id']:02d}.mp4"
            dest.parent.mkdir(exist_ok=True)
            part = dest.with_suffix(".part.mp4")
            # Keep the timestamp precision of the input through the crop. Using
            # 1 / nominal fps rounds nearby VFR frames to the same encoder tick.
            args = ["-map", f"[out{i}]", "-map", "0:a:0?", "-map_metadata", "-1",
                    "-map_chapters", "-1", "-c:a", "copy" if info["audio"] == "aac" else "aac",
                    "-fps_mode:v", "passthrough", "-enc_time_base:v", "filter",
                    "-movflags", "+faststart"]
            if encoder == "vt":
                args += ["-c:v", "h264_videotoolbox", "-allow_sw", "0",
                         "-b:v", str(max(3000000, int(ow * oh * info["fps"] * .17)))]
            else:
                # Some phone MP4s report a one-tick packet duration even though
                # adjacent frames are many ticks apart. x264 propagates that
                # placeholder to the final sample. Preserve both timestamps.
                duration = (r"setts=pts=PTS:dts=DTS:duration=if(eq(DURATION\,1)\,"
                            rf"max(1\,round(1/({info['fps']}*TB)))\,DURATION)")
                args += ["-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-threads", "2"]
                args += ["-bsf:v", duration]
            flags = dict(color_primaries="-color_primaries", color_transfer="-color_trc",
                         color_space="-colorspace", color_range="-color_range")
            for key, value in info["colors"].items():
                args.extend((flags[key], value))
            outputs.extend([*args, part])
            finals.append((part, dest))
        try:
            subprocess.run([*FFMPEG, "-xerror", "-i", source, "-filter_complex_threads", "3",
                            "-filter_complex", ";".join(filters), *outputs], cwd=tmp,
                           check=True, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as exc:
            log = exc.stderr.decode(errors="replace").strip()
            if "Non-monotonic DTS" in log or "non monotonically increasing dts" in log:
                raise ValueError("导出失败，视频时间戳冲突，无法按原时间轴写入 MP4") from exc
            if "No space left on device" in log:
                raise ValueError("导出时磁盘空间不足，请释放空间后重试") from exc
            detail = log.splitlines()[0][:240] if log else f"退出码 {exc.returncode}"
            raise ValueError(f"FFmpeg 导出失败 · {detail}") from exc
        for part, dest in finals:
            part.rename(dest)


def publish(tmp, parent):
    # Windows cannot replace an existing directory, even an empty one.
    folder = parent / ("群舞直拍-" + secrets.token_hex(8))
    tmp.rename(folder)
    return folder


def export(source, parent, info, rate, views, manifest, encoder, size, progress=None):
    parent.mkdir(parents=True, exist_ok=True)
    # Publish all batches together. A failed job leaves no half-finished clips.
    with tempfile.TemporaryDirectory(prefix=".dance-export-", dir=parent) as staging:
        tmp = Path(staging)
        (tmp / "镜头.json").write_text(json.dumps(dict(**manifest, views=views), ensure_ascii=False))
        for start in range(0, len(views), size):
            batch = views[start:start + size]
            if progress:
                progress(f"正在导出第 {start + 1}–{start + len(batch)} 条，共 {len(views)} 条")
            print(f"导出 {start + 1}–{start + len(batch)} / {len(views)}", flush=True)
            render(source, tmp, info, rate, batch, encoder)
        folder = publish(tmp, parent)
    print(f"输出目录 {folder}", flush=True)
    return folder
