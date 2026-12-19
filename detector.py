"""Person counting with ONNX Runtime (replaces Ultralytics/PyTorch).

Runs the same yolov8n weights, exported to ONNX at Docker build time
(see Dockerfile), with the same defaults the old code used via
``model(file_path, verbose=False)``: confidence threshold 0.25,
NMS IoU threshold 0.7, input size 640, class 0 = person.
"""
import logging
import os

import numpy as np
import onnxruntime as ort
from PIL import Image

logger = logging.getLogger(__name__)

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yolov8n.onnx")
INPUT_SIZE = 640
CONF_THRESHOLD = 0.25
IOU_THRESHOLD = 0.7
PERSON_CLASS = 0

_session = None


def _get_session():
    global _session
    if _session is None:
        options = ort.SessionOptions()
        # Single-threaded is plenty for one photo at a time and keeps
        # memory/CPU use predictable on a small container.
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        _session = ort.InferenceSession(
            MODEL_PATH, sess_options=options, providers=["CPUExecutionProvider"]
        )
    return _session


def _letterbox(image, size=INPUT_SIZE):
    """Resize keeping aspect ratio, pad with grey (114) like YOLO does."""
    width, height = image.size
    scale = min(size / width, size / height)
    new_width = int(round(width * scale))
    new_height = int(round(height * scale))
    resized = image.resize((new_width, new_height), Image.BILINEAR)
    canvas = Image.new("RGB", (size, size), (114, 114, 114))
    canvas.paste(resized, ((size - new_width) // 2, (size - new_height) // 2))
    return canvas


def _nms(boxes, scores, iou_threshold):
    """Greedy non-maximum suppression. Returns kept indices."""
    order = scores.argsort()[::-1]
    keep = []
    while order.size > 0:
        current = order[0]
        keep.append(current)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(boxes[current, 0], boxes[rest, 0])
        yy1 = np.maximum(boxes[current, 1], boxes[rest, 1])
        xx2 = np.minimum(boxes[current, 2], boxes[rest, 2])
        yy2 = np.minimum(boxes[current, 3], boxes[rest, 3])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        area_current = (boxes[current, 2] - boxes[current, 0]) * (
            boxes[current, 3] - boxes[current, 1]
        )
        area_rest = (boxes[rest, 2] - boxes[rest, 0]) * (
            boxes[rest, 3] - boxes[rest, 1]
        )
        iou = inter / (area_current + area_rest - inter + 1e-9)
        order = rest[iou <= iou_threshold]
    return keep


def count_persons(image_path):
    """Return the number of persons detected in the image at image_path."""
    with Image.open(image_path) as image:
        image = image.convert("RGB")
        canvas = _letterbox(image)

    tensor = np.asarray(canvas, dtype=np.float32) / 255.0
    tensor = tensor.transpose(2, 0, 1)[np.newaxis]  # NCHW

    session = _get_session()
    input_name = session.get_inputs()[0].name
    output = session.run(None, {input_name: tensor})[0]

    # YOLOv8 output shape: (1, 84, 8400) = cx, cy, w, h + 80 class scores.
    predictions = np.squeeze(output, axis=0).T  # (8400, 84)
    person_scores = predictions[:, 4 + PERSON_CLASS]
    mask = person_scores >= CONF_THRESHOLD
    if not np.any(mask):
        return 0

    candidates = predictions[mask]
    scores = person_scores[mask]
    cx, cy, w, h = (
        candidates[:, 0],
        candidates[:, 1],
        candidates[:, 2],
        candidates[:, 3],
    )
    boxes = np.stack(
        [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1
    )
    keep = _nms(boxes, scores, IOU_THRESHOLD)
    return len(keep)
