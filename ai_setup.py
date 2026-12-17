"""Explicit, isolated installation. No downloads during inference."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
ENV = Path.home() / ".venv" / "video-cut-ai"
WIN = sys.platform == "win32"
PYTHON = ENV / ("Scripts/python.exe" if WIN else "bin/python")


def dependencies():
    if sys.version_info[:2] not in ((3, 12), (3, 13)) or sys.maxsize <= 2**32:
        sys.exit("请使用 64 位 Python 3.12 或 3.13")
    if not PYTHON.exists():
        venv.create(ENV, with_pip=True)
    if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").exists():
        os.environ.setdefault("PIP_CERT", "/etc/ssl/cert.pem")
    pip = [str(PYTHON), "-m", "pip", "install", "--only-binary=:all:", "--disable-pip-version-check"]
    index = ["--index-url", "https://download.pytorch.org/whl/cu128"] if WIN else []
    variant = "+cu128" if WIN else ""
    subprocess.run([*pip, "torch==2.8.0" + variant, "torchvision==0.23.0" + variant, *index], check=True)
    subprocess.run([*pip, "-r", ROOT / "requirements-ai.txt"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument("--setup", action="store_true")
    commands.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for tool in ("ffmpeg", "ffprobe", "curl"):
        if not shutil.which(tool):
            sys.exit(f"未找到 {tool}。请安装 FFmpeg 7 或更高版本和 curl，重开窗口后再试")
    encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"])
    if b"libx264 " not in encoders:
        sys.exit("请安装包含 libx264 的 FFmpeg 完整版")
    if args.setup:
        dependencies()
    if not PYTHON.is_file():
        sys.exit("请先运行 AI 安装")
    subprocess.run([str(PYTHON), "-B", "-X", "utf8", "-m", "enhance.check",
                    "--setup" if args.setup else "--check"], check=True, cwd=ROOT)
    if args.setup:
        (ENV / ".ready").touch()
    print("AI 超分环境自检通过")
