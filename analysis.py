"""Read the original locally and cache a single full-scene RTMO pass."""
import hashlib
import json
import os
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

CACHE = Path.home() / ".cache/dance-fancam"
FFMPEG = ["ffmpeg", "-nostdin", "-v", "error"]


def probe(source):
    result = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", source]))
    stream = next((s for s in result["streams"] if s["codec_type"] == "video"
                   and not s["disposition"].get("attached_pic")), None)
    if stream is None:
        raise ValueError("没有可读取的视频轨道")
    width, height = stream["width"], stream["height"]
    if any(abs(s.get("rotation", 0)) % 180 == 90 for s in stream.get("side_data_list", [])):
        width, height = height, width
    duration = float(stream.get("duration") or result["format"].get("duration", 0))
    fps = float(Fraction(stream["avg_frame_rate"] if stream["avg_frame_rate"] != "0/0"
                         else stream["r_frame_rate"]))
    if min(width, height) < 64 or fps <= 0 or duration <= 0:
        raise ValueError("无法确定视频尺寸、时长或帧率")
    audio = next((s["codec_name"] for s in result["streams"] if s["codec_type"] == "audio"), None)
    colors = {key: stream[key] for key in ("color_primaries", "color_transfer", "color_space", "color_range")
              if stream.get(key) not in (None, "unknown", "reserved")}
    return dict(width=width, height=height, duration=duration, fps=fps, audio=audio, colors=colors)


def detect(raw, model, name, scale, width, height):
    image = np.frombuffer(raw, np.uint8).reshape(640, 640, 3)
    tensor = image.transpose(2, 0, 1)[None].astype(np.float32)
    boxes, poses = model.run(None, {name: tensor})
    people = []
    for index in np.argsort(-boxes[0, :, 4]):
        x1, y1, x2, y2, score = boxes[0, index].tolist()
        if score < 0.48:
            break
        box = np.clip(np.array([x1, y1, x2, y2]) / scale, 0, [width, height] * 2)
        if box[3] - box[1] < 0.075 * height or box[2] <= box[0]:
            continue
        pose = poses[0, index].copy()
        pose[:, :2] /= scale
        torso = pose[[5, 6, 11, 12]]
        good = torso[:, 2] > 0.42
        if good.sum() < 2:
            continue
        center = np.mean(torso[good, :2], axis=0)
        # Some RTMO exports retain multiple proposals around the same torso.
        if any(np.linalg.norm(center - p["center"]) < 0.16 * min(box[3] - box[1],
                p["box"][3] - p["box"][1]) for p in people):
            continue
        people.append(dict(box=box.round(2).tolist(), center=center.round(2).tolist(),
                           score=round(score, 4), pose=np.round(pose.astype(float), 3).tolist()))
    return people


def pose_model(cuda=False):
    if cuda:
        import torch  # Load PyTorch's CUDA and cuDNN libraries before ONNX Runtime.
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(os.cpu_count() or 4, 4)
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    providers = ["CPUExecutionProvider"]
    if cuda and "CUDAExecutionProvider" in ort.get_available_providers():
        providers.insert(0, "CUDAExecutionProvider")
    model = ort.InferenceSession(str(CACHE / "rtmo-m.onnx"), options, providers=providers)
    if cuda and "CUDAExecutionProvider" not in model.get_providers():
        print("姿态估计使用 CPU，超分仍使用 CUDA", flush=True)
    return model


def analyze(source, info, rate, refresh=False, progress=None):
    with source.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    folder = CACHE / "analysis"
    folder.mkdir(exist_ok=True, parents=True)
    if rate is None:
        rate = min(8, info["fps"])
        if not refresh:
            for item in folder.glob(f"{digest}-m1-*.json"):
                try:
                    candidate = float(item.stem.split("-")[-1])
                except ValueError:
                    continue
                if rate < candidate <= 60:
                    rate = candidate
    path = folder / f"{digest}-m1-{rate:g}.json"
    if path.exists() and not refresh:
        try:
            saved = json.loads(path.read_text())
            if saved["sha256"] == digest and saved["samples"]:
                print("复用本地分析", path.name, flush=True)
                if progress:
                    progress("正在复用本机分析结果")
                return saved
        except (KeyError, ValueError):
            pass
    model = pose_model(os.name == "nt")
    name = model.get_inputs()[0].name
    w, h = info["width"], info["height"]
    scale = 640 / max(w, h)
    sw, sh = round(w * scale), round(h * scale)
    video_filter = (f"fps={rate}:round=up,scale={sw}:{sh}:flags=bilinear,format=bgr24,"
                    "pad=640:640:0:0:color=0x727272")
    samples = []
    if progress:
        progress("正在识别舞者", 0)
    with subprocess.Popen([*FFMPEG, "-i", source, "-map", "0:V:0", "-vf", video_filter,
                           "-pix_fmt", "bgr24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE) as proc:
        try:
            size = 640 * 640 * 3
            while raw := proc.stdout.read(size):
                if len(raw) != size:
                    raise ValueError("解码中断")
                samples.append(detect(raw, model, name, scale, w, h))
                if progress and len(samples) % max(1, round(rate)) == 0:
                    progress("正在识别舞者", min(100, round(len(samples) / rate / info["duration"] * 100)))
                if len(samples) % max(1, round(rate * 3)) == 0:
                    print(f"分析 {len(samples)/rate:.1f} / {info['duration']:.1f} 秒", flush=True)
        finally:
            proc.stdout.close()
        if proc.wait() or not samples:
            raise ValueError("视频解码失败")
    data = dict(sha256=digest, rate=rate, samples=samples)
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as out:
        json.dump(data, out, separators=(",", ":"))
    Path(out.name).replace(path)
    return data
