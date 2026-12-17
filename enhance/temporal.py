"""Inference for OpenMMLab RealBasicVSR c64b20 (EMA weights).

Adapted from MMagic BasicVSR and RealBasicVSR, Copyright (c) OpenMMLab.
Apache-2.0, see docs/licenses/OpenMMLab.txt. This implementation uses functional
convolutions, no MMCV, bounded windows, FP32 alignment and streaming 2x output.
"""
import torch
import torch.nn.functional as F


def resize(x, factor, corners=False):
    return F.interpolate(x, scale_factor=factor, mode="bilinear", align_corners=corners)


def warp(x, flow, padding="zeros"):
    # Even in mixed precision, avoid rounding subpixel motion on the sampling grid.
    h, w = x.shape[-2:]
    y, u = torch.meshgrid(torch.arange(h, device=x.device, dtype=torch.float32),
                          torch.arange(w, device=x.device, dtype=torch.float32), indexing="ij")
    gx = (u + flow[:, 0]) * (2 / max(1, w - 1)) - 1
    gy = (y + flow[:, 1]) * (2 / max(1, h - 1)) - 1
    grid = torch.stack([gx, gy], -1)
    if padding == "border":
        # MPS lacks border sampling. Clamping normalized coordinates is equivalent.
        grid.clamp_(-1, 1)
    return F.grid_sample(x.float(), grid, padding_mode="zeros",
                         align_corners=True).to(x.dtype)


class Temporal:
    def __init__(self, checkpoint, device, dtype):
        self.weights = {k.removeprefix("generator_ema."): v.to(device, dtype)
                        for k, v in checkpoint["state_dict"].items() if k.startswith("generator_ema.")}

    def conv(self, x, name):
        weight = self.weights[name + ".weight"]
        return F.conv2d(x, weight, self.weights[name + ".bias"], padding=weight.size(-1) // 2)

    def blocks(self, x, name):
        y = F.leaky_relu(self.conv(x, name + ".main.0"), .1)
        for i in range(20):
            base = f"{name}.main.2.{i}"
            y = y + self.conv(F.relu(self.conv(y, base + ".conv1")), base + ".conv2")
        return y

    def clean(self, x):
        for _ in range(3):
            residual = self.conv(self.blocks(x, "image_cleaning.0"), "image_cleaning.1")
            x = x + residual
            if residual.abs().mean().item() < 5 / 255:
                break
        return x

    def pyramid(self, x):
        prefix = "basicvsr.spynet."
        # Input tiles are padded to multiples of 32.
        levels = [(x - self.weights[prefix + "mean"]) / self.weights[prefix + "std"]]
        for _ in range(5):
            levels.append(F.avg_pool2d(levels[-1], 2))
        return levels[::-1]

    def flow(self, current, other):
        flow = None
        for i, (a, b) in enumerate(zip(current, other)):
            if flow is None:
                flow = a.new_zeros(1, 2, *a.shape[-2:])
            else:
                flow = resize(flow, 2, True) * 2
            delta = torch.cat((a, warp(b, flow, "border"), flow), 1)
            for j in range(5):
                delta = self.conv(delta, f"basicvsr.spynet.basic_module.{i}.basic_module.{j}.conv")
                if j < 4:
                    delta = F.relu(delta)
            flow = flow + delta
        return flow

    def infer(self, frames, first, end):
        """Keep only the reverse features for a window, never the whole movie."""
        clean = [self.clean(x) for x in frames]
        levels = [self.pyramid(x) for x in clean]
        zero = frames[0].new_zeros(1, 64, *frames[0].shape[-2:])
        reverse = {}
        feat = zero
        for i in range(len(frames) - 1, first - 1, -1):
            if i + 1 < len(frames):
                feat = warp(feat, self.flow(levels[i], levels[i + 1]))
            feat = self.blocks(torch.cat((clean[i], feat), 1), "basicvsr.backward_resblocks")
            if i < end:
                reverse[i] = feat
        feat = zero
        for i in range(end):
            if i:
                feat = warp(feat, self.flow(levels[i], levels[i - 1]))
            feat = self.blocks(torch.cat((clean[i], feat), 1), "basicvsr.forward_resblocks")
            if i < first:
                continue
            x = self.conv(torch.cat((reverse.pop(i), feat), 1), "basicvsr.fusion")
            for j in (1, 2):
                x = self.conv(F.leaky_relu(x, .1), f"basicvsr.upsample{j}.upsample_conv")
                x = F.pixel_shuffle(x, 2)
            x = self.conv(F.leaky_relu(x, .1), "basicvsr.conv_hr")
            x = self.conv(F.leaky_relu(x, .1), "basicvsr.conv_last") + resize(clean[i], 4)
            yield F.avg_pool2d(x.clamp(0, 1), 2)
