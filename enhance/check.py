"""Offline device and actual network smoke test, also run at install time."""
import argparse
import gc

import av
import numpy as np
import torch

from .engine import Engine, device_for
from .weights import install


@torch.inference_mode()
def check(setup):
    av.codec.Codec("libx264", "w")
    device = device_for("auto")
    if setup:
        install()
    print(f"正在测试 {device.type} 上的快速和精细模式", flush=True)
    image = np.random.default_rng(1).integers(0, 255, (80, 64, 3), dtype=np.uint8)
    for mode in ("fast", "detail"):
        engine = Engine(mode, str(device))
        results = list(engine.frames([(0, image), (1, image)]))
        if len(results) != 2 or any(frame.shape != (160, 128, 3) for _, frame in results):
            raise ValueError("超分模型输出尺寸异常")
        if mode == "detail":
            engine.image(image, engine.rrdb)
            engine.restore_face(np.full((512, 512, 3), 128, np.uint8))
            print("RTMO ·", engine.portrait.net.get_providers(), flush=True)
        del engine
        gc.collect()
        print(f"{mode} 通过", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", action="store_true")
    parser.add_argument("--check", action="store_true")
    check(parser.parse_args().setup)
