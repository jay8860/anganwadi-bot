# ---- Build stage: export yolov8n.pt to ONNX ----
# Torch/Ultralytics exist ONLY in this stage, never in the final image.
FROM python:3.10-slim AS model-export

WORKDIR /export
COPY yolov8n.pt .

# OpenCV (an ultralytics dependency) needs these system libs to import
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libxcb1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple \
    && pip install --no-cache-dir ultralytics==8.4.250 onnx \
    && python -c "from ultralytics import YOLO; YOLO('yolov8n.pt').export(format='onnx', imgsz=640, opset=12, simplify=False, dynamic=False)" \
    && ls -lh yolov8n.onnx

# ---- Final stage: lightweight runtime, no torch ----
FROM python:3.10-slim

# Set timezone to IST (Optional: helpful for system logs)
ENV TZ=Asia/Kolkata
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

WORKDIR /app

# Copy requirements
COPY requirements.txt .

# Install dependencies (onnxruntime + Pillow replace torch/ultralytics/opencv)
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY . .

# Copy the exported ONNX model from the build stage
COPY --from=model-export /export/yolov8n.onnx ./yolov8n.onnx

# Run the bot
CMD ["python", "main.py"]
