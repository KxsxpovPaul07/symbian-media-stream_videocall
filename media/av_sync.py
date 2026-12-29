"""Lightweight A/V synchronization helper for PyS60 and Python 3."""


class AVSyncTracker:
    """Tracks PTS timestamps across audio/video streams and evaluates drift."""

    def __init__(self, ref_stream=1, max_drift_ms=120, drop_drift_ms=400):
        self.ref_stream = int(ref_stream)
        self.max_drift_ms = int(max_drift_ms)
        self.drop_drift_ms = int(drop_drift_ms)
        self.last_pts = {}
        self.last_fid = {}

    def update(self, stream_id, frame_id=None, pts_ms=None):
        sid = int(stream_id)
        if pts_ms is None:
            if frame_id is not None:
                self.last_fid[sid] = int(frame_id)
            return {
                "stream_id": sid,
                "action": "ok",
                "mode": "raw",
                "drift_ms": 0,
                "ref_pts_ms": self.last_pts.get(self.ref_stream),
            }

        pts = int(pts_ms)
        ref_pts = self.last_pts.get(self.ref_stream)

        if sid == self.ref_stream:
            drift = 0
            action = "ok"
        elif ref_pts is None:
            drift = 0
            action = "ok"
        else:
            drift = pts - ref_pts
            if drift < -self.drop_drift_ms:
                action = "drop_late"
            elif drift > self.max_drift_ms:
                action = "hold"
            else:
                action = "ok"

        self.last_pts[sid] = pts
        if frame_id is not None:
            self.last_fid[sid] = int(frame_id)

        return {
            "stream_id": sid,
            "action": action,
            "mode": "pts",
            "drift_ms": drift,
            "ref_pts_ms": ref_pts,
        }
