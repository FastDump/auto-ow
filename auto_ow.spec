# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：单文件、无控制台、去掉 OpenCV 用不到的东西。"""

import os

block_cipher = None
HERE = os.path.abspath(".")

a = Analysis(
    ["run.py"],
    pathex=["vendor"],
    binaries=[(os.path.join(HERE, "vendor", "msdk.dll"), ".")],
    datas=[
        (os.path.join(HERE, "config.yaml"), "."),
        (os.path.join(HERE, "assets"), "assets"),
    ],
    hiddenimports=["main"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "unittest", "pydoc", "doctest", "setuptools", "pkg_resources",
        "numpy.f2py", "numpy.testing", "numpy.distutils",
        "matplotlib", "PIL", "scipy", "pandas",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# OpenCV 自带的视频解码器和示例数据我们不用，去掉能省 20~30MB
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in b[0].lower()]
a.datas = [d for d in a.datas if not d[0].replace("\\", "/").startswith("cv2/data")]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AutoOw",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,          # 不要黑框
    disable_windowed_traceback=False,
    icon=os.path.join(HERE, "assets", "auto_ow.ico"),
)
