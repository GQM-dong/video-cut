"""Content-pinned model files. Only the explicit setup command can fetch them."""
import hashlib
from pathlib import Path
import shutil
import tempfile
import zipfile
import subprocess

from analysis import CACHE

FILES = {
    "rtmo": (CACHE / "rtmo-m.onnx",
             "https://download.openmmlab.com/mmpose/v1/projects/rtmo/onnx_sdk/"
             "rtmo-m_16xb16-600e_body7-640x640-39e78cc4_20231211.zip",
             "750d872151ff4652f02c738efc3a547e112ce9b688fe920bc17f948e8c3afdac"),
    "general": (CACHE / "ai/general.pth",
                "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth",
                "8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292"),
    "nafnet": (CACHE / "ai/nafnet.pth",
               "https://huggingface.co/mikestealth/nafnet-models/resolve/"
               "9526c38b626f6e8ca0c02e4a282859ac84d240a2/NAFNet-GoPro-width32.pth",
               "19394e6155d12ef6371d1d57496f87f0ec88f92bdffa27c0792690722d5d1a5c"),
    "realbasicvsr": (CACHE / "ai/realbasicvsr.pth",
                     "https://download.openmmlab.com/mmediting/restorers/real_basicvsr/"
                     "realbasicvsr_c64b20_1x30x8_lr5e-5_150k_reds_20211104-52f77c2c.pth",
                     "52f77c2c835aaa3fe675b3959b2f85010a6c6f63f77f7e279394646e55a4e376"),
    "realesrgan": (CACHE / "ai/realesrgan.pth",
                   "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
                   "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1"),
    "codeformer": (CACHE / "ai/codeformer.pth",
                   "https://github.com/sczhou/CodeFormer/releases/download/v0.1.0/codeformer.pth",
                   "1009e537e0c2a07d4cabce6355f53cb66767cd4b4297ec7a4a64ca4b8a5684b7"),
}


def valid(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def checked(name):
    path, _, digest = FILES[name]
    if not valid(path, digest):
        raise ValueError(f"{name} 模型缺失或校验失败，请重新执行 AI 安装")
    return path


def install():
    for name, (path, url, digest) in FILES.items():
        if not valid(path, digest):
            print(f"正在下载 {name}", flush=True)
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent) as work:
                dest = Path(work) / "download"
                subprocess.run(["curl", "-q", "-fL", "--proto", "=https", "--connect-timeout", "30",
                                "--retry", "3", "-o", dest, url], check=True)
                if name == "rtmo":
                    with zipfile.ZipFile(dest) as z, z.open("end2end.onnx") as model:
                        dest = Path(work) / "model"
                        with dest.open("wb") as out:
                            shutil.copyfileobj(model, out)
                if not valid(dest, digest):
                    raise ValueError(f"{name} 下载内容校验失败，未安装")
                dest.replace(path)
        print(f"{name} SHA-256 校验通过", flush=True)
