"""Download free tools and models to .local/ (D:), checking SHA-256 where published.

Usage: python scripts/download_tools.py prometheus|embedding|ollama|kubeconform
Nothing is installed system-wide. Each download unpacks into its own folder.
"""
import hashlib
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".local" / "tools"
TEMP = ROOT / ".local" / "temp"
PROMETHEUS_VERSION = "2.53.3"


def fetch(url: str, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return target
    print(f"Downloading {url}", flush=True)
    partial = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, open(partial, "wb") as out:
        shutil.copyfileobj(response, out, length=1024 * 1024)
    partial.replace(target)
    return target


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_from_list(archive: Path, checksums: str) -> None:
    actual = sha256(archive)
    for line in checksums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*./") == archive.name:
            if parts[0] != actual:
                archive.unlink()
                raise SystemExit(f"Checksum mismatch for {archive.name}; file removed")
            print(f"Checksum OK: {archive.name}")
            return
    raise SystemExit(f"No published checksum found for {archive.name}")


def unpack(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(destination)


def prometheus() -> None:
    name = f"prometheus-{PROMETHEUS_VERSION}.windows-amd64"
    base = f"https://github.com/prometheus/prometheus/releases/download/v{PROMETHEUS_VERSION}"
    archive = fetch(f"{base}/{name}.zip", TEMP / f"{name}.zip")
    with urllib.request.urlopen(f"{base}/sha256sums.txt", timeout=60) as response:
        verify_from_list(archive, response.read().decode())
    unpack(archive, TOOLS / "prometheus")
    print(TOOLS / "prometheus" / name / "prometheus.exe")


def embedding() -> None:
    """Sentence Transformers all-MiniLM-L6-v2 (Apache-2.0), already exported to ONNX by its authors."""
    base = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main"
    target = ROOT / ".local" / "huggingface" / "all-MiniLM-L6-v2"
    fetch(f"{base}/onnx/model.onnx", target / "model.onnx")
    fetch(f"{base}/tokenizer.json", target / "tokenizer.json")
    print(target)


def ollama() -> None:
    with urllib.request.urlopen("https://api.github.com/repos/ollama/ollama/releases/latest", timeout=60) as response:
        release = json.load(response)
    assets = {asset["name"]: asset["browser_download_url"] for asset in release["assets"]}
    name = "ollama-windows-amd64.zip"
    print(f"Ollama {release['tag_name']}, size {next(a['size'] for a in release['assets'] if a['name'] == name)} bytes")
    archive = fetch(assets[name], TEMP / name)
    if "sha256sum.txt" in assets:
        with urllib.request.urlopen(assets["sha256sum.txt"], timeout=60) as response:
            verify_from_list(archive, response.read().decode())
    unpack(archive, TOOLS / "ollama")
    print(TOOLS / "ollama" / "ollama.exe")


def kubeconform() -> None:
    base = "https://github.com/yannh/kubeconform/releases/download/v0.6.7"
    archive = fetch(f"{base}/kubeconform-windows-amd64.zip", TEMP / "kubeconform-windows-amd64.zip")
    with urllib.request.urlopen(f"{base}/CHECKSUMS", timeout=60) as response:
        verify_from_list(archive, response.read().decode())
    unpack(archive, TOOLS / "kubeconform")


if __name__ == "__main__":
    {"prometheus": prometheus, "embedding": embedding, "ollama": ollama, "kubeconform": kubeconform}[sys.argv[1]]()
