# Build on Windows: python -m PyInstaller packaging/oslayer.spec
from pathlib import Path

source = Path(SPECPATH).parent / "src"
analysis = Analysis(
    [str(Path(SPECPATH) / "launcher.py")],
    pathex=[str(source)],
    hiddenimports=["pystray._win32"],
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="OSLayerAI", console=False)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, name="OSLayerAI")
