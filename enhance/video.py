"""Timestamp-preserving decode, direct crop from the original, encode and audio mux."""
from contextlib import ExitStack
import heapq
import json
from pathlib import Path
import subprocess
import tempfile

import av
import cv2
import numpy as np
import torch

from analysis import FFMPEG
from export import LABEL, publish
from .engine import Engine


def target(view):
    w, h = view["w"], view["h"]
    if view["mode"] == "full" and w < 540:
        return 1080, 1440
    if view["mode"] == "close" and w < 360:
        return 720, 1280
    return 2 * w, 2 * h


def crop(frame, view, at):
    w, h = view["w"], view["h"]
    if view["mode"] == "single":
        if frame.shape[:2] != (h, w):
            raise ValueError("视频尺寸或旋转在片中发生变化")
        return frame
    path = view["xy"]
    at = min(max(0, at), len(path) - 1)
    i = int(at)
    x, y = [round(a + (b-a)*(at-i)) for a, b in zip(path[i], path[min(i+1, len(path)-1)])]
    if min(x, y) < 0 or x+w > frame.shape[1] or y+h > frame.shape[0]:
        raise ValueError("取景超出原片范围，请检查原片旋转方向")
    return frame[y:y+h, x:x+w].copy()


def decode(movie, video, view, rate, timestamps, matrix):
    for frame in movie.decode(video):
        if frame.pts is None or timestamps and frame.pts <= timestamps[-1]:
            raise ValueError("原片时间戳缺失或未递增，请先修复视频")
        timestamps.append(frame.pts)
        if frame.rotation % 90:
            raise ValueError("请先将视频旋转到正常方向")
        rgb = frame.to_ndarray(format="rgb24", src_colorspace=matrix)
        if frame.rotation:
            rgb = np.rot90(rgb, frame.rotation // 90)
        at = float((frame.pts - timestamps[0]) * video.time_base) * rate
        yield frame.pts, crop(rgb, view, at)


def audio_packets(handle, output):
    for packet in handle.demux(handle.streams.audio[0]):
        if packet.dts is not None:
            packet.stream = output
            yield packet


def encode(video, stream, frames, size, matrix, pts, update):
    count = 0
    for stamp, restored in frames:
        if stamp != pts[count]:
            raise ValueError("超分帧顺序异常，已停止导出")
        if restored.shape[:2] != size[::-1]:
            restored = cv2.resize(restored, size, interpolation=cv2.INTER_LANCZOS4)
        frame = av.VideoFrame.from_ndarray(restored, format="rgb24").reformat(
            format="yuv420p", dst_colorspace=matrix,
            dst_color_range="JPEG" if stream.codec_context.color_range == 2 else "MPEG")
        frame.pts, frame.time_base = stamp, video.time_base
        yield from stream.encode(frame)
        count += 1
        update(count, video.frames)
    yield from stream.encode(None)
    if not count or count != len(pts) or (video.frames and count != video.frames):
        raise ValueError("解码或增强帧数不完整，已停止导出")


def timed_packets(packets, pts, video):
    # No B frames. One packet of lookahead preserves every VFR interval, even
    # when a phone marks each packet as one tick or the final sample is short.
    previous = None
    for packet in packets:
        if previous is not None:
            previous.duration = packet.pts - previous.pts
            yield previous
        previous = packet
    if previous is None:
        raise ValueError("无法编码视频")
    last = (video.duration or 0) - (pts[-1] - pts[0])
    if last <= 0:
        last = max(1, round(1 / (video.time_base * (video.average_rate or video.guessed_rate))))
    previous.duration = last
    yield previous


def write_video(source, dest, audio_path, view, rate, engine, update):
    """Mux AAC with the encoded frames directly. Do not retime through nominal FPS."""
    pts = []
    size = target(view)
    with ExitStack() as stack:
        movie = stack.enter_context(av.open(str(source)))
        video = next(s for s in movie.streams.video if not (s.disposition & s.disposition.attached_pic))
        clock, duration = video.time_base, video.duration
        options = {"movflags": "+faststart", "movie_timescale": str(clock.denominator),
                   "video_track_timescale": str(clock.denominator)}
        sink = stack.enter_context(av.open(str(dest), "w", format="mp4", options=options))
        stream = sink.add_stream("libx264", rate=video.average_rate or video.guessed_rate)
        stream.width, stream.height = size
        stream.pix_fmt = "yuv420p"
        encoder = stream.codec_context
        encoder.time_base = stream.time_base = clock
        encoder.max_b_frames = 0
        encoder.thread_count = 3
        encoder.options = {"preset": "fast", "crf": "13", "tune": "zerolatency"}
        for tag in ("color_primaries", "color_range", "color_trc", "colorspace"):
            setattr(encoder, tag, getattr(video.codec_context, tag))
        matrix = "ITU709" if encoder.colorspace == 1 else "ITU601"
        decoded = decode(movie, video, view, rate, pts, matrix)
        packets = encode(video, stream, engine.frames(decoded), size, matrix, pts, update)
        tracks = [timed_packets(packets, pts, video)]
        if audio_path:
            audio = stack.enter_context(av.open(str(audio_path)))
            out = sink.add_stream_from_template(audio.streams.audio[0])
            tracks.append(audio_packets(audio, out))
        for packet in heapq.merge(*tracks, key=lambda p: p.dts * p.time_base):
            sink.mux(packet)
    with av.open(str(dest)) as check:
        video = check.streams.video[0]
        out_pts = [p.pts for p in check.demux(video) if p.pts is not None]
        if len(out_pts) != len(pts) or any(a * video.time_base != b * clock for a, b in zip(out_pts, pts)):
            raise ValueError("输出时间戳与原片不一致，已停止导出")
        if duration and duration > pts[-1] - pts[0] and video.duration * video.time_base != duration * clock:
            raise ValueError("输出视频时长与原片不一致，已停止导出")
        if bool(audio_path) != bool(check.streams.audio):
            raise ValueError("音轨校验失败，已停止导出")


def export_ai(source, parent, info, rate, views, manifest, quality, device, tile, report):
    if info["colors"].get("color_transfer") in {"arib-std-b67", "smpte2084"}:
        raise ValueError("AI 增强仅支持 SDR。请关闭增强保留 HDR，或先转换为 SDR")
    parent.mkdir(parents=True, exist_ok=True)
    if report:
        report("正在校验并加载 AI 模型")
    with tempfile.TemporaryDirectory(prefix=".dance-ai-", dir=parent) as stage:
        tmp = Path(stage)
        try:
            engine = Engine(quality, device, tile)
            metadata = dict(**manifest, views=views, enhancement=quality, device=engine.device.type,
                            sizes=[target(v) for v in views])
            (tmp / "镜头.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
            audio_path = source if info["audio"] else None
            if audio_path and info["audio"] != "aac":
                audio_path = tmp / "audio.m4a"
                subprocess.run([*FFMPEG, "-copyts", "-i", source, "-map", "0:a:0", "-c:a", "aac",
                                "-map_metadata", "-1", audio_path], check=True)
            for n, view in enumerate(views):
                label = "增强" if view["mode"] == "single" else LABEL[view["mode"]]
                dest = tmp / label / f"{view['id']:02d}.mp4"
                dest.parent.mkdir(exist_ok=True)
                def update(frame, count):
                    message = f"AI 增强 {n+1}/{len(views)} · 第 {frame} 帧"
                    if report:
                        percent = int(100*(n + frame/count)/len(views)) if count else None
                        report(message, percent)
                    if frame == 1 or frame % 30 == 0 or frame == count:
                        print(message, f"/ {count}" if count else "", flush=True)
                update(0, 0)
                write_video(source, dest, audio_path, view, rate, engine, update)
            if audio_path and audio_path != source:
                audio_path.unlink()
        except torch.OutOfMemoryError as exc:
            raise ValueError("显存不足，请关闭其他 GPU 程序并用 --tile 160 重试") from exc
        except RuntimeError as exc:
            raise ValueError(f"AI 处理失败 · {str(exc)[:220]}") from exc
        folder = publish(tmp, parent)
    print(f"输出目录 {folder}", flush=True)
    return folder
