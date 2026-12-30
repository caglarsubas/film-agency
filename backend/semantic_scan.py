"""Optional CPU-only YOLOX-s scan. A detector hit is an observation, never a role."""

from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys

from fastapi import HTTPException

from backend import library
from backend.after_cut import scan as scan_gray
from backend.cut_review import Analysis
from backend.semantic_regions import Probe, measure

# COCO indices. Keep an explicit small vocabulary. No guesses for other classes.
CLASSES = {
    0: "person",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
    8: "boat",
    24: "backpack",
    25: "umbrella",
    26: "handbag",
    28: "suitcase",
    39: "bottle",
    40: "glass",
    41: "cup",
    56: "chair",
    67: "phone",
    73: "book",
}


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def windows(edit, analysis):
    cuts = {m.frame for m in edit.markers}
    if analysis:
        cuts.update(c.frame for c in analysis.cues if c.kind == "change")
    starts = sorted(cuts | {0})
    return starts, sample_indexes(starts, edit.frames)


def sample_indexes(starts, total):
    frames = set()
    for a, b in zip(starts, starts[1:] + [total], strict=True):
        if not 0 <= a < b <= total:
            raise ValueError("Invalid boundary")
        frames.update(n for n in (a, a + 4, a + 9, (a + b - 1) // 2, b - 10, b - 5, b - 1) if a <= n < b)
    return sorted(frames)


def detector(model):
    import numpy as np
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
    (image,) = session.get_inputs()
    (output,) = session.get_outputs()
    if image.shape != [1, 3, 640, 640] or output.shape != [1, 8400, 85]:
        raise ValueError("Expected raw YOLOX-s output")
    grids, strides = [], []
    for stride in (8, 16, 32):
        size = 640 // stride
        grids.append(np.indices((size, size))[::-1].reshape(2, -1).T)
        strides.extend([stride] * size**2)
    grid = np.vstack(grids)
    scale = np.array(strides)[:, None]

    def run(frame, width, height):
        data = np.full((1, 3, 640, 640), 114, dtype=np.float32)
        data[0, :, :height, :width] = (
            np.frombuffer(frame, np.uint8).reshape(height, width, 3).transpose(2, 0, 1)
        )
        raw = session.run(None, {image.name: data})[0][0]
        if not np.isfinite(raw).all():
            raise ValueError("Invalid model output")
        labels = raw[:, 5:].argmax(axis=1)
        score = raw[:, 4] * raw[np.arange(len(raw)), 5 + labels]
        found = np.flatnonzero(score >= 0.25)
        centers = (raw[found, :2] + grid[found]) * scale[found]
        half = np.exp(raw[found, 2:4]) * scale[found] / 2
        rects = np.clip(np.hstack((centers - half, centers + half)) / [width, height, width, height], 0, 1)
        rows = []
        for j in score[found].argsort()[::-1]:
            i = found[j]
            label = CLASSES.get(labels[i])
            x, y, r, b = rects[j].round(4).tolist()
            if label and r - x >= 0.01 and b - y >= 0.01:
                rows.append(dict(label=label, score=round(float(score[i]), 3), box=[x, y, r, b]))
        return suppress(rows)

    return run


def suppress(rows):
    """Class-specific NMS. A person and the bag in their hand may overlap."""
    keep = []
    for row in rows:
        x, y, r, b = row["box"]
        for item in keep:
            if row["label"] != item["label"]:
                continue
            u, v, s, t = item["box"]
            overlap = max(0, min(r, s) - max(x, u)) * max(0, min(b, t) - max(y, v))
            if overlap > 0.5 * ((r - x) * (b - y) + (s - u) * (t - v) - overlap):
                break
        else:
            keep.append(row)
        if len(keep) >= 40:
            break
    return keep


def sample(path, edit, indexes, run):
    if (
        path.suffix.lower() != ".mp4"
        or path.stat().st_size != edit.source.size
        or digest(path) != edit.source.sha256
    ):
        raise ValueError("Wrong footage")
    size = 640 / max(edit.width, edit.height)
    w, h = round(edit.width * size), round(edit.height * size)
    wanted = set(indexes)
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        f"scale={w}:{h}:flags=area,format=bgr24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    ]
    result = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            for n in range(edit.frames):
                raw = proc.stdout.read(w * h * 3)
                if len(raw) != w * h * 3:
                    raise ValueError("Short decode")
                if n in wanted:
                    result.append(dict(frame=n, detections=run(raw, w, h)))
            if proc.stdout.read(1):
                raise ValueError("Extra frames")
        finally:
            proc.stdout.close()
    if proc.returncode or digest(path) != edit.source.sha256 or len(result) != len(indexes):
        raise ValueError("Unverified decode")
    return result


def view_matches(path, edit, starts):
    """Measure textured blocks across a cut. Dark borders are not landmarks."""
    import numpy as np

    cuts = set(starts[1:])

    def blocks(raw):
        return (
            np.frombuffer(raw, np.uint8)
            .reshape(9, 10, 16, 10)
            .transpose(0, 2, 1, 3)
            .reshape(144, 100)
            .astype(float)
        )

    def compare(stream, clip):
        previous = None
        views = []
        count = 0
        for n, raw in enumerate(stream):
            count += 1
            if n in cuts:
                a, b = blocks(previous), blocks(raw)
                textured = (a.std(1) >= 8) & (b.std(1) >= 8)
                same = (np.abs(a - b).mean(1) <= 10) & textured
                views.append(dict(frame=n, textured=int(textured.sum()), matching=int(same.sum())))
            previous = raw
        if count != clip.frames or len(views) != len(cuts):
            raise ValueError("Incomplete view scan")
        return views

    return scan_gray(path, edit, observer=compare)


def scan(spec):
    catalog = library.Catalog.model_validate_json(Path(spec["catalog"]).read_bytes())
    project = library.select(catalog.projects, spec["project"])
    work = library.select(project.works, spec["work"])
    clip = library.select(work.clips, spec["clip"])
    key = library.review_key(project.id, work, clip)
    if spec["review_key"] != key or len(clip.markers) < 2:
        raise ValueError("Stale edit")
    analysis = None
    if spec.get("analysis"):
        analysis = Analysis.model_validate_json(Path(spec["analysis"]).read_bytes())
        if analysis.review_key != key or analysis.frames != clip.frames:
            raise ValueError("Stale cut map")
    starts, indexes = windows(clip, analysis)
    model = Path(spec["model"]).resolve(strict=True)
    if not model.is_file() or model.suffix != ".onnx" or digest(model) != spec["model_sha256"]:
        raise ValueError("Different detector")
    video = Path(spec["video"]).resolve(strict=True)
    samples = sample(video, clip, indexes, detector(model))
    views = view_matches(video, clip, starts)
    traces = [measure(video, clip, Probe.model_validate(r)).model_dump() for r in spec.get("probes", [])]
    if traces and digest(video) != clip.source.sha256:
        raise ValueError("Source changed")
    return dict(
        version=1,
        review_key=key,
        frames=clip.frames,
        detector=spec["model_sha256"],
        starts=starts,
        samples=samples,
        views=views,
        traces=traces,
        cases=spec.get("cases", []),
    )


if __name__ == "__main__":
    try:
        from backend.semantic import Evidence, evaluate

        evidence = Evidence.model_validate(scan(json.load(sys.stdin)))
        evaluate(evidence)
        print(evidence.model_dump_json())
    except (
        ImportError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        RuntimeError,
        HTTPException,
        subprocess.SubprocessError,
    ):
        sys.exit("No report. Verify local inputs, detector runtime and edition.")
