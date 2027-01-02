"""Build the assets for the browser-only GitHub Pages demo."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "online_demo"
VERSION = "0.29.3"
LICENSES = {
    "Pyodide.txt": f"https://raw.githubusercontent.com/pyodide/pyodide/{VERSION}/LICENSE",
    "CPython.txt": "https://raw.githubusercontent.com/python/cpython/v3.13.2/LICENSE",
    "OpenSSL.txt": "https://raw.githubusercontent.com/openssl/openssl/OpenSSL_1_1_1w/LICENSE",
}

RUNTIME_FILES = (
    "pyodide.js",
    "pyodide.asm.js",
    "pyodide.asm.wasm",
    "pyodide-lock.json",
    "python_stdlib.zip",
)
PYTHON_FILES = (
    *sorted((ROOT / "backend").glob("*.py")),
    *sorted((ROOT / "database").glob("*.sql")),
    ROOT / "scripts" / "__init__.py",
    ROOT / "scripts" / "seed_complaint_examples.py",
)


def copy_runtime(output):
    output.mkdir(exist_ok=True)
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if npm is None:
        raise RuntimeError("npm is required to package the browser runtime.")
    with TemporaryDirectory() as tmp:
        subprocess.run(
            [npm, "pack", f"pyodide@{VERSION}", "--silent", "--pack-destination", tmp],
            check=True,
        )
        with tarfile.open(Path(tmp) / f"pyodide-{VERSION}.tgz") as archive:
            for filename in RUNTIME_FILES:
                source = archive.extractfile(f"package/{filename}")
                with source, (output / filename).open("wb") as target:
                    shutil.copyfileobj(source, target)

    catalog = json.loads((output / "pyodide-lock.json").read_text(encoding="utf-8"))
    for name in ("sqlite3", "hashlib", "libopenssl"):
        package = catalog["packages"][name]
        filename = package["file_name"]
        url = f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/{filename}"
        with urlopen(url, timeout=45) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != package["sha256"]:
            raise RuntimeError(f"Unexpected SHA-256 for {filename}.")
        (output / filename).write_bytes(content)


def build(output):
    shutil.copytree(ROOT / "web", output, dirs_exist_ok=True)
    for filename in ("browser-demo.js", "browser-worker.js", "browser-demo.css"):
        shutil.copyfile(DEMO / filename, output / filename)

    python = output / "python"
    python.mkdir(exist_ok=True)
    inputs = ["browser_api.py"]
    for source in PYTHON_FILES:
        relative = source.relative_to(ROOT)
        target = python / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        inputs.append(relative.as_posix())
    shutil.copyfile(DEMO / "browser_api.py", python / "browser_api.py")
    (python / "manifest.json").write_text(json.dumps(inputs), encoding="utf-8")

    index_path = output / "index.html"
    index = index_path.read_text(encoding="utf-8")
    scripts = '<script src="client.js" defer></script>'
    if scripts not in index:
        raise RuntimeError("The entry point for the service desk changed.")
    index = index.replace(scripts, '<link rel="stylesheet" href="browser-demo.css">\n' + scripts)
    index = index.replace(scripts, '<script src="browser-demo.js" defer></script>\n' + scripts)
    index = index.replace('</head>', '<meta name="robots" content="noindex">\n<link rel="icon" href="data:,">\n</head>')
    index = index.replace('正在加载服务台…', '正在载入在线演示，首次打开可能需要几秒…')
    index_path.write_text(index, encoding="utf-8")
    copy_runtime(output / "runtime")
    licenses = output / "licenses"
    licenses.mkdir(exist_ok=True)
    for filename, url in LICENSES.items():
        with urlopen(url, timeout=45) as response:
            (licenses / filename).write_bytes(response.read())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
