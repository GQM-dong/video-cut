"""Tiled image restoration and bounded temporal inference."""
from itertools import islice
import sys

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from spandrel import ModelLoader

from .temporal import Temporal
from .weights import checked


def device_for(request):
    if request == "auto":
        request = "cuda" if sys.platform == "win32" or torch.cuda.is_available() else "mps"
    if request == "cuda":
        if not torch.cuda.is_available():
            raise ValueError("未检测到 CUDA，请检查 NVIDIA 驱动并重新运行 setup-windows.cmd")
        try:
            torch.ones(1, device="cuda").add_(1).item()
        except RuntimeError as exc:
            raise ValueError("CUDA 自检失败，请更新 NVIDIA 驱动并检查 PyTorch 安装") from exc
        print(f"GPU · {torch.cuda.get_device_name()} · CUDA {torch.version.cuda}", flush=True)
    elif request == "mps" and not torch.backends.mps.is_available():
        raise ValueError("未检测到可用 GPU。仅测试小片段时可显式指定 --device cpu")
    return torch.device(request)


def windows(iterator, size, overlap):
    """Yield buffered context, followed by the range of previously unexported frames."""
    buffer, first = [], 0
    source = iter(iterator)
    while True:
        buffer.extend(islice(source, size + overlap + first - len(buffer)))
        if len(buffer) <= first:
            break
        end = min(len(buffer), first + size)
        yield buffer, first, end
        cut = max(0, end - overlap)
        buffer, first = buffer[cut:], end - cut


def tiles(height, width, size, halo=24):
    for y in range(0, height, size):
        for x in range(0, width, size):
            x2, y2 = min(width, x + size), min(height, y + size)
            yield (x, y, x2, y2), (max(0, x - halo), max(0, y - halo),
                                   min(width, x2 + halo), min(height, y2 + halo))


def weights(name):
    return torch.load(checked(name), weights_only=True, map_location="cpu")


def image_model(name, device, dtype):
    net = ModelLoader().load_from_state_dict(weights(name)).model
    return net.eval().requires_grad_(False).to(device, dtype)


class Engine:
    def __init__(self, mode, device="auto", tile=320):
        self.device = device_for(device)
        self.dtype = torch.float32 if self.device.type == "cpu" else torch.float16
        self.tile = min(tile, 192) if self.device.type == "mps" else tile
        self.mode = mode
        if mode == "fast":
            self.general = image_model("general", self.device, self.dtype)
        else:
            from spandrel_extra_arches import install
            from .portrait import Portrait
            install(ignore_duplicates=True)
            self.na = image_model("nafnet", self.device, torch.float32)
            self.rrdb = image_model("realesrgan", self.device, self.dtype)
            self.face = image_model("codeformer", self.device, torch.float32)
            self.vsr = Temporal(weights("realbasicvsr"), self.device, self.dtype)
            self.portrait = Portrait(self.device.type)

    def tensor(self, rgb, dtype=None, multiple=1):
        x = torch.from_numpy(np.ascontiguousarray(rgb)).permute(2, 0, 1)[None]
        x = x.to(self.device, dtype or self.dtype) / 255
        h, w = rgb.shape[:2]
        if h % multiple or w % multiple:
            x = F.pad(x, (0, -w % multiple, 0, -h % multiple), mode="replicate")
        return x

    @staticmethod
    def rgb(x):
        a = x[0].permute(1, 2, 0).float().cpu().numpy()
        if not np.isfinite(a).all():
            raise ValueError("模型数值异常，请减小 --tile 或使用快速模式重试")
        return np.rint(np.clip(a, 0, 1) * 255).astype(np.uint8)

    def image(self, rgb, model, scale=2):
        h, w = rgb.shape[:2]
        out = np.empty((scale * h, scale * w, 3), np.uint8)
        for (x, y, r, b), (l, t, u, v) in tiles(h, w, self.tile):
            patch = rgb[t:v, l:u]
            if scale == 1:
                result = model(self.tensor(patch, torch.float32, 16))
            else:
                result = F.avg_pool2d(model(self.tensor(patch)), 2)
            out[y*scale:b*scale, x*scale:r*scale] = self.rgb(
                result[:, :, (y-t)*scale:(b-t)*scale, (x-l)*scale:(r-l)*scale])
        return out

    def restore_face(self, crop):
        x = self.tensor(crop, torch.float32)
        out = self.face(2 * x - 1, weight=.85)[0]
        return self.rgb((out + 1) * .5)

    def temporal(self, crops, first, end):
        h, w = crops[0].shape[:2]
        result = [np.empty((2*h, 2*w, 3), np.uint8) for _ in range(first, end)]
        for (x, y, r, b), (l, t, u, v) in tiles(h, w, self.tile, 32):
            inputs = [self.tensor(c[t:v, l:u], multiple=32) for c in crops]
            for output, piece in zip(result, self.vsr.infer(inputs, first, end), strict=True):
                output[2*y:2*b, 2*x:2*r] = self.rgb(piece[:, :, 2*(y-t):2*(b-t), 2*(x-l):2*(r-l)])
        return result

    def frames(self, source):
        # Inference mode must not remain active while the consumer is encoding.
        if self.mode == "fast":
            for pts, raw in source:
                with torch.inference_mode():
                    restored = self.image(raw, self.general)
                yield pts, restored
            return
        self.portrait.reset()
        def prepare():
            for pts, raw in source:
                with torch.inference_mode():
                    clean = cv2.addWeighted(raw, .32, self.image(raw, self.na, 1), .68, 0)
                    pose = self.portrait.locate(raw)
                yield pts, raw, clean, pose

        core, overlap = (8, 3) if self.device.type == "cuda" else (4, 2)
        for batch, first, end in windows(prepare(), core, overlap):
            with torch.inference_mode():
                box = self.portrait.region(batch)
                l, t, r, b = box
                bodies = self.temporal([f[2][t:b, l:r] for f in batch], first, end)
            for i, body in enumerate(bodies, first):
                with torch.inference_mode():
                    result = self.portrait.composite(self, batch, i, box, body)
                yield batch[i][0], result
            del bodies, body
            if self.device.type == "mps":
                torch.mps.empty_cache()
