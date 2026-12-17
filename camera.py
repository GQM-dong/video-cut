"""Association and crop planning. All coordinates refer to the displayed source."""
import math
from collections import Counter

import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter
from scipy.optimize import linear_sum_assignment


def associate(samples, rate, count=None):
    """Use one common anchor and a one-to-one assignment in each direction."""
    counts = Counter(sum(p["score"] >= .60 for p in row) for row in samples)
    counts.pop(0, None)
    if not counts:
        raise ValueError("没有找到清晰的舞者，请检查原片")
    n = count or counts.most_common(1)[0][0]
    possible = [i for i, row in enumerate(samples) if len(row) >= n]
    if not possible:
        raise ValueError(f"没有同时识别出 {n} 人的画面，请减少人数或提高采样率")
    # Favor a clear early view, before the formation has changed.
    best = max(possible, key=lambda i: sum(p["score"] for p in samples[i][:n]) / n
               - .16 * min(1, (i - possible[0]) / (rate * 2)))
    initial = sorted(samples[best][:n], key=lambda p: p["center"][0])
    tracks = [[None] * len(samples) for _ in initial]
    for t, det in zip(tracks, initial):
        t[best] = det
    home = np.array([p["center"] for p in initial])
    for step in (1, -1):
        pos = home.copy().astype(float)
        velocity = np.zeros_like(pos)
        height = np.array([p["box"][3] - p["box"][1] for p in initial], float)
        missed = np.zeros(n)
        for k in range(best + step, len(samples) if step > 0 else -1, step):
            row = samples[k]
            missed += 1
            if not row:
                continue
            centers = np.array([p["center"] for p in row])
            sizes = np.array([p["box"][3] - p["box"][1] for p in row])
            estimate = pos + velocity * np.minimum(2, missed[:, None])
            dist = np.linalg.norm(estimate[:, None] - centers, axis=-1) / height[:, None]
            prior = np.linalg.norm(home[:, None] - centers, axis=-1) / height[:, None]
            cost = dist + .05 * prior + .17 * np.abs(np.log(sizes / height[:, None]))
            cost += .18 * (1 - np.array([p["score"] for p in row]))
            cost[dist > np.minimum(.95, .26 + 1.8 * missed[:, None] / rate)] = 10
            # Dummy columns let a missing dancer stay unmatched.
            ids, matches = linear_sum_assignment(np.column_stack([cost, np.full((n, n), .94)]))
            for i, j in zip(ids, matches):
                if j >= len(row):
                    continue
                tracks[i][k] = row[j]
                velocity[i] = .4 * velocity[i] + .6 * (centers[j] - pos[i]) / missed[i]
                pos[i] = centers[j]
                height[i] = .93 * height[i] + .07 * sizes[j]
                missed[i] = 0
    return best, tracks


def observations(track):
    """Interpolate missing observations and extend reliable extremities beyond the detector box."""
    rows, indices = [], []
    for i, det in enumerate(track):
        if det is None:
            continue
        x1, y1, x2, y2 = det["box"]
        h = y2 - y1
        points = np.array(det["pose"])
        face = points[:5][points[:5, 2] > .5, :2]
        cx, cy = det["center"]
        fx, fy = face.mean(axis=0) if len(face) else (cx, cy - .27 * h)
        # The network can return square detection boxes. For the lateral extent
        # prefer the skeleton, with extra room beyond wrists, heels and crown.
        visible = points[:, 2] >= .48
        if visible.sum() >= 6:
            joints = points[visible, :2]
            x1, x2 = joints[:, 0].min() - h * .078, joints[:, 0].max() + h * .078
            y1 = min(y1, fy - .11 * h, joints[:, 1].min() - .072 * h)
            y2 = max(y2, joints[:, 1].max() + h * .085)
        rows.append([x1, y1, x2, y2, cx, cy, fx, fy, h])
        indices.append(i)
    return np.column_stack([np.interp(np.arange(len(track)), indices, a) for a in np.array(rows).T])


def smooth(values, seconds, rate):
    return gaussian_filter1d(values, max(.5, seconds * rate), mode="nearest")


def fit(center, low, high, length, margin, rate, sigma):
    # A fixed shot is preferred if all poses fit and the torso stays near center.
    lower = high + margin - length / 2
    upper = low - margin + length / 2
    if lower.max() <= upper.min() and np.ptp(center) < .22 * length:
        return np.full_like(center, np.clip(np.median(center), lower.max(), upper.min()))
    path = smooth(center, sigma, rate)
    mid = (low + high) / 2
    for radius in (.14, .08, .045):
        bounded = np.clip(path, np.minimum(lower, mid), np.maximum(upper, mid))
        path = smooth(bounded, radius, rate)
    return path


def plan(obs, rate, width, height, mode, zoom=1., dx=0., dy=0.):
    """Choose one crop size per clip. Insets are fractions of the crop size."""
    box = median_filter(obs, size=(3, 1), mode="nearest") if rate >= 12 else obs
    l, t, r, b, cx, cy, fx, fy, bh = box.T
    body = np.percentile(bh, 80)
    if mode == "full":
        uw, uh = 6, 8
        target = max(body / .74, np.percentile(b - t, 99.6) + body * .09,
                     (np.percentile(r - l, 99) + body * .045) * uh / uw)
    else:
        uw, uh = 18, 32
        target = .87 * body
    units = min(width // uw, height // uh, max(1, math.ceil(target / uh / zoom)))
    w, h = units * uw, units * uh
    if mode == "full":
        x = fit(cx, l, r, w, .044 * body, rate, .30)
        y = fit((t + b) / 2, t, b, h, .055 * body, rate, .44)
    else:
        x = fit(.6 * cx + .4 * fx, np.minimum(cx, fx), np.maximum(cx, fx),
                w, .28 * w, rate, .17)
        y = fit(fy + .255 * h, fy - .13 * body, fy + .45 * body,
                h, .045 * body, rate, .24)
    top_left = np.column_stack((x + (dx - .5) * w, y + (dy - .5) * h))
    path = np.clip(top_left, [0, 0], [width - w, height - h])
    return {"w": w, "h": h, "xy": path.round(2).tolist()}
