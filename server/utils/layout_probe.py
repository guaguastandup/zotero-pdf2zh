"""Offline probe, invoked by the managed pdf2zh_next interpreter in isolation."""
import faulthandler
import sys
import tempfile
from pathlib import Path


def stage(name):
    print("PDF2ZH_PROBE " + name, flush=True)


def main():
    if sys.platform == "win32":
        import os
        import sysconfig
        print(f"PDF2ZH_PROCESS {os.getpid()} {sysconfig.get_platform()}", flush=True)
    stage("temp")
    with tempfile.TemporaryDirectory() as root:
        (Path(root) / "probe").write_bytes(b"test")
    stage("opencv")
    import cv2
    import numpy as np
    stage("onnx")
    import onnx
    stage("runtime")
    import onnxruntime as ort
    stage("babeldoc")
    from babeldoc.const import CACHE_FOLDER
    from babeldoc.docvision.doclayout import OnnxModel

    print(f"cv2={cv2.__version__} onnx={onnx.__version__} ort={ort.__version__}")
    stage("model")
    # Do not call from_pretrained here. Warmup already verified the cache.
    model = OnnxModel(str(CACHE_FOLDER / "models" / "doclayout_yolo_docstructbench_imgsz1024.onnx"))
    stage("predict")
    page = np.full((512, 384, 3), 255, dtype=np.uint8)
    cv2.putText(page, "Layout test", (20, 75), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    if len(model.predict(page)) != 1:
        raise RuntimeError("Invalid layout result")
    stage("ready")


if __name__ == "__main__":
    faulthandler.enable()
    faulthandler.dump_traceback_later(90)
    try:
        main()
    except Exception as exc:
        # Never serialize environmental variables, absolute paths or exception values.
        print(f"failure={type(exc).__name__} errno={getattr(exc, 'errno', None)} "
              f"winerror={getattr(exc, 'winerror', None)}", flush=True)
        sys.exit(1)
    finally:
        faulthandler.cancel_dump_traceback_later()
