# Receta de PyInstaller para Windows, macOS y Linux:  pyinstaller EstudioVideoIA.spec
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [("static", "static")]
binaries = []
if __import__("os").path.isdir("bin"):
    datas.append(("bin", "bin"))  # ffmpeg incluido
hidden = collect_submodules("uvicorn") + collect_submodules("core") + ["multipart", "python_multipart"]
for pkg in ("edge_tts", "anthropic", "webview"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass

a = Analysis(["desktop.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "pytest", "imageio_ffmpeg"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EstudioVideoIA",
          console=False, icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="EstudioVideoIA", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="EstudioVideoIA.app", bundle_identifier="app.estudiovideoia",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "2.0.0"})
