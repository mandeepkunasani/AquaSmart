"""ByteTrack-style multi-object tracker (pure numpy; no deep-learning dependency).

Two-stage association as in ByteTrack: high-confidence detections are matched to existing tracks first (IoU,
Hungarian assignment); remaining tracks are then matched to low-confidence detections. Motion is predicted with a
constant-velocity model. This is a simplified re-implementation for the AquaSmart pipeline, not the reference code.

Tracks are *temporary identities within one video*. They are not individual-fish identities across videos.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0]); iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2]); iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1]); area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / np.maximum(area_a[:, None] + area_b[None, :] - inter, 1e-9)


def _assign(cost: np.ndarray, min_iou: float):
    """Hungarian assignment on 1-IoU; returns matches, unmatched rows, unmatched cols."""
    from scipy.optimize import linear_sum_assignment
    if cost.size == 0:
        return [], list(range(cost.shape[0])), list(range(cost.shape[1]))
    r, c = linear_sum_assignment(1.0 - cost)
    matches = [(i, j) for i, j in zip(r, c) if cost[i, j] >= min_iou]
    mi = {i for i, _ in matches}; mj = {j for _, j in matches}
    return matches, [i for i in range(cost.shape[0]) if i not in mi], [j for j in range(cost.shape[1]) if j not in mj]


@dataclass
class Track:
    no: int
    box: np.ndarray
    vel: np.ndarray = field(default_factory=lambda: np.zeros(4))
    t_first: float = 0.0
    t_last: float = 0.0
    hits: int = 1
    misses: int = 0
    confs: list = field(default_factory=list)
    centres: list = field(default_factory=list)       # (t, cx, cy) normalised
    confirmed: bool = False

    def predict(self) -> np.ndarray:
        return self.box + self.vel

    def update(self, box: np.ndarray, conf: float, t: float):
        self.vel = 0.5 * self.vel + 0.5 * (box - self.box)
        self.box, self.t_last, self.hits, self.misses = box, t, self.hits + 1, 0
        self.confs.append(conf)
        self.centres.append((t, float((box[0] + box[2]) / 2), float((box[1] + box[3]) / 2)))


class ByteTracker:
    def __init__(self, high: float = 0.5, low: float = 0.1, min_iou: float = 0.2, max_missed: int = 3, min_hits: int = 3):
        self.high, self.low, self.min_iou, self.max_missed, self.min_hits = high, low, min_iou, max_missed, min_hits
        self.active: list[Track] = []
        self.finished: list[Track] = []
        self._n = 0

    def update(self, boxes: np.ndarray, confs: np.ndarray, t: float) -> list[int | None]:
        """Returns a track number (or None) per input detection, in input order."""
        n = len(boxes)
        assigned: list[int | None] = [None] * n
        hi = [i for i in range(n) if confs[i] >= self.high]
        lo = [i for i in range(n) if self.low <= confs[i] < self.high]
        preds = np.array([tr.predict() for tr in self.active]) if self.active else np.zeros((0, 4))
        m1, un_t, un_h = _assign(iou_matrix(preds, boxes[hi]) if hi else np.zeros((len(self.active), 0)), self.min_iou)
        for ti, hj in m1:
            self._apply(self.active[ti], hi[hj], boxes, confs, t, assigned)
        rest = [self.active[i] for i in un_t]
        preds2 = np.array([tr.predict() for tr in rest]) if rest else np.zeros((0, 4))
        m2, un_t2, _ = _assign(iou_matrix(preds2, boxes[lo]) if (lo and rest) else np.zeros((len(rest), 0)), self.min_iou)
        for ti, lj in m2:
            self._apply(rest[ti], lo[lj], boxes, confs, t, assigned)
        for ti in un_t2:
            rest[ti].misses += 1
        for hj in un_h:                      # new tracks only from high-confidence detections
            i = hi[hj]
            self._n += 1
            tr = Track(no=self._n, box=boxes[i].astype(float), t_first=t, t_last=t, confs=[float(confs[i])],
                       centres=[(t, float((boxes[i][0] + boxes[i][2]) / 2), float((boxes[i][1] + boxes[i][3]) / 2))])
            self.active.append(tr)
            assigned[i] = tr.no
        for tr in list(self.active):
            if tr.misses > self.max_missed:
                self.active.remove(tr)
                self.finished.append(tr)
        return assigned

    def _apply(self, tr: Track, i: int, boxes, confs, t, assigned):
        tr.update(boxes[i].astype(float), float(confs[i]), t)
        assigned[i] = tr.no

    def all_tracks(self) -> list[Track]:
        return self.finished + self.active
