"""Keep the central dancer's identity, with conservative face and wrist corrections."""
import cv2
import numpy as np

from analysis import detect, pose_model
from .weights import checked


def patch(cx, cy, width, height, w, h):
    width, height = min(w, round(width)), min(h, round(height))
    x = max(0, min(w - width, round(cx - width / 2)))
    y = max(0, min(h - height, round(cy - height / 2)))
    return x, y, x + width, y + height


def blend(base, detail, alpha):
    result = base.astype(np.float32) + alpha[..., None] * (detail.astype(np.float32) - base)
    return np.rint(np.clip(result, 0, 255)).astype(np.uint8)


def feather(image, border=32):
    h, w = image.shape[:2]
    y, x = np.ogrid[:h, :w]
    return np.clip(np.minimum(np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)) /
                   max(1, min(border, h // 4, w // 4)), 0, 1).astype(np.float32)


def hand_detail(batch, i, output, pose, height):
    """Favor the real wrist and palm. Use neighbors only for consistent local motion."""
    raw, clean = batch[i][1:3]
    h, w = raw.shape[:2]
    for wrist in (9, 10):
        pt, elbow = pose[wrist], pose[wrist - 2]
        if min(pt[2], elbow[2]) < .50:
            continue
        direction = pt[:2] - elbow[:2]
        center = pt[:2] + .24 * direction
        radius = max(10, min(64, .085 * height))
        x, y, r, b = patch(*center, 4 * radius, 4 * radius, w, h)
        current = cv2.cvtColor(raw[y:b, x:r], cv2.COLOR_RGB2GRAY)
        src = cv2.addWeighted(clean[y:b, x:r], .64, raw[y:b, x:r], .36, 0)
        gray = cv2.cvtColor(src, cv2.COLOR_RGB2GRAY).astype(np.float32)
        yy, xx = np.indices(gray.shape, dtype=np.float32)
        grid = np.stack([xx, yy], axis=-1)
        # Reject inconsistent forward/backward flow, occlusions and non-matching skin.
        accum, norm = gray.copy(), np.ones_like(gray)
        for j in (i - 1, i + 1):
            if not 0 <= j < len(batch):
                continue
            other = cv2.cvtColor(batch[j][1][y:b, x:r], cv2.COLOR_RGB2GRAY)
            flow = cv2.calcOpticalFlowFarneback(current, other, None, .5, 3, 15, 3, 5, 1.2, 0)
            back = cv2.calcOpticalFlowFarneback(other, current, None, .5, 3, 15, 3, 5, 1.2, 0)
            loc = grid + flow
            error = np.linalg.norm(flow + cv2.remap(back, loc, None, cv2.INTER_LINEAR), axis=2)
            match = cv2.remap(other, loc, None, cv2.INTER_LINEAR).astype(np.float32)
            weight = .24 * np.clip(1 - error, 0, 1) * np.clip(1 - abs(match - gray) / 15, 0, 1)
            accum += weight * match
            norm += weight
        stable = accum / norm
        # Bounded luminance sharpening. Do not synthesize finger shapes.
        delta = stable - gray + .65 * (stable - cv2.GaussianBlur(stable, (0, 0), 1.15))
        detail = np.clip(src + np.clip(delta, -10, 10)[..., None], 0, 255).astype(np.uint8)
        mask = np.clip(1.6 - np.hypot(xx + x - center[0], yy + y - center[1]) / radius, 0, 1)
        area = output[2*y:2*b, 2*x:2*r]
        area[:] = blend(area, cv2.resize(detail, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC),
                        .78 * cv2.resize(mask, None, fx=2, fy=2))


class Portrait:
    def __init__(self, device):
        checked("rtmo")
        self.net = pose_model(device == "cuda")
        self.input_name = self.net.get_inputs()[0].name
        self.reset()

    def reset(self):
        self.last = None
        self.previous_eyes = None

    def locate(self, frame):
        h, w = frame.shape[:2]
        scale = 640 / max(h, w)
        sw, sh = max(1, round(w * scale)), max(1, round(h * scale))
        image = np.full((640, 640, 3), 114, np.uint8)
        image[:sh, :sw] = cv2.resize(frame, (sw, sh))[:, :, ::-1]
        people = detect(image, self.net, self.input_name, scale, w, h)
        def score(p):
            point = np.array(p["center"])
            distance = abs(point[0] / w - .5) + .25 * abs(point[1] / h - .48)
            if self.last is not None:
                distance += np.linalg.norm((point - self.last) / [w, h])
            return distance - .15 * p["score"]
        people.sort(key=score)
        if (not people or score(people[0]) > .39 or
                (len(people) > 1 and score(people[1]) - score(people[0]) < .09)):
            self.last = None
            return None
        chosen = people[0]
        self.last = np.array(chosen["center"])
        return chosen

    @staticmethod
    def region(batch):
        h, w = batch[0][1].shape[:2]
        boxes = np.array([p["box"] for _, _, _, p in batch if p])
        if not len(boxes):
            return 0, 0, w, h
        x, y = boxes[:, :2].min(0)
        r, b = boxes[:, 2:].max(0)
        margin = .10 * (b - y)
        return (max(0, int(x - margin)), max(0, int(y - margin)),
                min(w, round(r + margin)), min(h, round(b + margin)))

    def face(self, engine, src, output, pose):
        # COCO left/right refer to the subject; orient by screen order.
        eyes = pose[[2, 1], :2].copy()
        d = np.linalg.norm(eyes[1] - eyes[0])
        if (min(pose[:3, 2]) < .62 or d < 9 or eyes[1, 0] - eyes[0, 0] < .65*d
                or np.linalg.norm(pose[0, :2] - eyes.mean(0)) > d):
            self.previous_eyes = None
            return
        if self.previous_eyes is not None and np.max(abs(eyes - self.previous_eyes)) < .24*d:
            eyes = eyes * .8 + self.previous_eyes * .2
        self.previous_eyes = eyes
        vector = eyes[1] - eyes[0]
        points = np.float32([*eyes, eyes[0] + [-vector[1], vector[0]]])
        matrix = cv2.getAffineTransform(points, np.float32([[193, 240], [319, 240], [193, 366]]))
        aligned = cv2.warpAffine(src, matrix, (512, 512), flags=cv2.INTER_CUBIC,
                                 borderMode=cv2.BORDER_REFLECT)
        face = engine.restore_face(aligned)
        # Limit correction to the upper face. Protect masks, mouths and other dancers.
        yy, xx = np.ogrid[:512, :512]
        mask = np.clip((1 - ((xx-256)/152)**2 - ((yy-213)/96)**2)*2, 0, 1).astype(np.float32)
        x, y, r, b = patch(*eyes.mean(0), 4*d, 4*d, src.shape[1], src.shape[0])
        roi = output[2*y:2*b, 2*x:2*r]
        inverse = 2 * cv2.invertAffineTransform(matrix)
        inverse[:, 2] -= [2*x, 2*y]
        size = (roi.shape[1], roi.shape[0])
        corrected = cv2.warpAffine(face, inverse, size)
        alpha = cv2.warpAffine(mask, inverse, size)
        # A strong change relative to the input often indicates drift or an occlusion.
        error = np.abs(corrected.astype(np.float32) - roi).mean(2)
        roi[:] = blend(roi, corrected, .46 * alpha * np.clip(1 - error / 90, 0, 1))

    def composite(self, engine, batch, i, box, body):
        _, raw, clean, person = batch[i]
        h, w = raw.shape[:2]
        output = cv2.resize(clean, (2*w, 2*h), interpolation=cv2.INTER_CUBIC)
        l, t, r, b = box
        region = output[2*t:2*b, 2*l:2*r]
        region[:] = blend(region, body, .74 * feather(body))
        if person is None:
            self.previous_eyes = None
            return output
        pose = np.array(person["pose"])
        height = person["box"][3] - person["box"][1]
        cx, cy = person["center"]
        l, t, r, b = patch(cx, cy - .135 * height, min(256, .48*height),
                           min(352, .67*height), w, h)
        detail = engine.image(clean[t:b, l:r], engine.rrdb)
        region = output[2*t:2*b, 2*l:2*r]
        region[:] = blend(region, detail, .32 * feather(detail, 60))
        self.face(engine, clean, output, pose)
        hand_detail(batch, i, output, pose, height)
        return output
