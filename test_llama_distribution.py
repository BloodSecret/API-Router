import hashlib
import io
import threading
import zipfile
from pathlib import Path

import pytest

from app.core.assistant import llama_distribution as dist


class FakeResponse:
    def __init__(self, body: bytes, url: str | None = None, chunk_size: int = 7):
        self.body = body
        self.offset = 0
        self.url = url or "https://github.com/ggml-org/llama.cpp/release.asset"
        self.chunk_size = chunk_size
        self.headers = {}

    def read(self, size=-1):
        if self.offset >= len(self.body):
            return b""
        size = self.chunk_size if size < 0 else min(size, self.chunk_size)
        chunk = self.body[self.offset:self.offset + size]
        self.offset += len(chunk)
        return chunk

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        pass


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def open(self, request, timeout=0):
        self.urls.append(request.full_url)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def archive(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, payload in files.items():
            zf.writestr(name, payload)
    return buffer.getvalue()


def asset(url, filename, payload):
    return dist.AssetSpec(url, filename, len(payload), hashlib.sha256(payload).hexdigest())


def patch_assets(monkeypatch, runtime_a, runtime_b, model):
    monkeypatch.setattr(dist, "RUNTIME_ASSETS", (
        asset("https://github.com/ggml-org/llama.cpp/a.zip", "runtime-a.zip", runtime_a),
        asset("https://github.com/ggml-org/llama.cpp/b.zip", "runtime-b.zip", runtime_b),
    ))
    monkeypatch.setattr(dist, "MODEL_ASSET", asset(
        "https://huggingface.co/bartowski/model.gguf", "qwen.gguf", model
    ))


def test_release_pins_are_exact():
    assert dist.RUNTIME_VERSION == "b12833"
    assert dist.RUNTIME_COMMIT == "d9dae03443bd8cae19b2ecd75d5da316b0b238e7"
    assert [(x.size, x.sha256) for x in dist.RUNTIME_ASSETS] == [
        (370263902, "5d077a4a3a990b699c3eeaf9b64e9caaf03f11d3727d08e6f669e1b82bc8b9ce"),
        (391443627, "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"),
    ]
    assert dist.MODEL_ASSET.size == 6169341984
    assert dist.MODEL_ASSET.sha256 == "d784ce9eda1a5a7b51e8f705a9e6310844bf4f173654d115823c775fdea56d43"
    assert dist.MODEL_REVISION == "182be2fd6c7bc44887d88a91cb03ff009cc9f549"
    assert dist.RUNTIME_ASSETS[0].url == (
        "https://github.com/ggml-org/llama.cpp/releases/download/b12833/"
        "llama-b12833-bin-win-cuda-12.4-x64.zip"
    )
    assert dist.RUNTIME_ASSETS[1].url == (
        "https://github.com/ggml-org/llama.cpp/releases/download/b12833/"
        "cudart-llama-bin-win-cuda-12.4-x64.zip"
    )
    assert dist.MODEL_ASSET.url.startswith(
        "https://huggingface.co/bartowski/Qwen_Qwen3.5-9B-GGUF/resolve/"
        "182be2fd6c7bc44887d88a91cb03ff009cc9f549/"
    )


def test_download_streams_progress_and_validates_size_hash(tmp_path, monkeypatch):
    payload = b"verified fixture payload"
    monkeypatch.setattr(dist, "RUNTIME_ASSETS", (asset("https://github.com/ggml-org/llama.cpp/a.zip", "fixture.zip", payload),))
    opener = FakeOpener([FakeResponse(payload)])
    events = []
    installer = dist.LlamaDistribution(tmp_path, opener=opener)
    destination = tmp_path / "download.bin"

    installer._download(dist.RUNTIME_ASSETS[0], destination, progress=events.append)

    assert destination.read_bytes() == payload
    assert events[-1].phase == "download"
    assert events[-1].filename == "fixture.zip"
    assert events[-1].bytes_received == len(payload)
    assert events[-1].total_bytes == len(payload)


def test_cancelled_download_removes_part_file(tmp_path, monkeypatch):
    payload = b"many chunks to trigger progress cancellation"
    spec = asset("https://github.com/ggml-org/llama.cpp/a.zip", "fixture.zip", payload)
    monkeypatch.setattr(dist, "RUNTIME_ASSETS", (spec,))
    cancel = threading.Event()
    opener = FakeOpener([FakeResponse(payload, chunk_size=3)])
    installer = dist.LlamaDistribution(tmp_path, opener=opener)

    def stop(event):
        if event.bytes_received >= 6:
            cancel.set()

    with pytest.raises(dist.InstallCancelled):
        installer._download(spec, tmp_path / "target.bin", cancel=cancel, progress=stop)
    assert not (tmp_path / "target.bin.part").exists()
    assert not (tmp_path / "target.bin").exists()


@pytest.mark.parametrize("bad_payload,expected", [
    (b"different size", dist.IntegrityError),
    (b"bad!", dist.IntegrityError),
])
def test_invalid_download_never_promotes_part(tmp_path, monkeypatch, bad_payload, expected):
    wanted = b"good"
    spec = asset("https://github.com/ggml-org/llama.cpp/a.zip", "fixture.zip", wanted)
    installer = dist.LlamaDistribution(tmp_path, opener=FakeOpener([FakeResponse(bad_payload)]))
    with pytest.raises(expected):
        installer._download(spec, tmp_path / "target.bin")
    assert not (tmp_path / "target.bin").exists()
    assert not (tmp_path / "target.bin.part").exists()


def test_rejects_non_https_redirect_and_cleans_partial(tmp_path):
    payload = b"payload"
    spec = asset("https://github.com/ggml-org/llama.cpp/a.zip", "asset.zip", payload)
    response = FakeResponse(payload, url="http://attacker.invalid/asset.zip")
    installer = dist.LlamaDistribution(tmp_path, opener=FakeOpener([response]))
    with pytest.raises(dist.SecurityError):
        installer._download(spec, tmp_path / "asset.zip")
    assert not (tmp_path / "asset.zip.part").exists()


def test_installs_two_archives_to_pinned_runtime_atomically(tmp_path, monkeypatch):
    server = b"fake executable"
    archive_a = archive({"bin/llama-server.exe": server, "bin/llama.dll": b"dll"})
    archive_b = archive({"cudart64_12.dll": b"cuda"})
    model = b"fake gguf"
    patch_assets(monkeypatch, archive_a, archive_b, model)
    opener = FakeOpener([FakeResponse(archive_a), FakeResponse(archive_b)])
    installer = dist.LlamaDistribution(tmp_path, opener=opener)
    events = []

    result = installer.install_runtime(progress=events.append)

    runtime = tmp_path / "runtime" / "local-llm" / dist.RUNTIME_VERSION
    assert result.path == runtime
    assert (runtime / "bin" / "llama-server.exe").read_bytes() == server
    assert (runtime / "cudart64_12.dll").read_bytes() == b"cuda"
    assert not list((tmp_path / "runtime" / "local-llm").glob("*.staging-*"))
    assert [e.phase for e in events if e.phase == "extract"]


def test_zip_slip_is_rejected_and_not_promoted(tmp_path, monkeypatch):
    archive_a = archive({"../outside.txt": b"escape", "llama-server.exe": b"exe"})
    archive_b = archive({"cuda.dll": b"dll"})
    patch_assets(monkeypatch, archive_a, archive_b, b"model")
    installer = dist.LlamaDistribution(tmp_path, opener=FakeOpener([FakeResponse(archive_a), FakeResponse(archive_b)]))

    with pytest.raises(dist.SecurityError):
        installer.install_runtime()
    assert not (tmp_path / "outside.txt").exists()
    assert not (tmp_path / "runtime" / "local-llm" / dist.RUNTIME_VERSION).exists()


@pytest.mark.parametrize("unsafe_path", ["C:/outside.dll", "dir/file.dll:stream", "//server/share/file"])
def test_rejects_windows_absolute_and_alternate_stream_paths(unsafe_path):
    with pytest.raises(dist.SecurityError):
        dist._safe_relative(unsafe_path)


def test_runtime_install_requires_llama_server(tmp_path, monkeypatch):
    archive_a = archive({"other.exe": b"no server"})
    archive_b = archive({"cuda.dll": b"dll"})
    patch_assets(monkeypatch, archive_a, archive_b, b"model")
    installer = dist.LlamaDistribution(tmp_path, opener=FakeOpener([FakeResponse(archive_a), FakeResponse(archive_b)]))

    with pytest.raises(dist.InstallationError, match="llama-server.exe"):
        installer.install_runtime()
    assert not (tmp_path / "runtime" / "local-llm" / dist.RUNTIME_VERSION).exists()


def test_model_is_installed_under_pinned_revision_and_status_is_safe(tmp_path, monkeypatch):
    model = b"fixture model bytes"
    patch_assets(monkeypatch, b"a", b"b", model)
    installer = dist.LlamaDistribution(tmp_path, opener=FakeOpener([FakeResponse(model, url="https://huggingface.co/bartowski/model.gguf")]))

    result = installer.install_model()
    status = installer.status()

    expected = tmp_path / "runtime" / "models" / dist.MODEL_REVISION / dist.MODEL_ASSET.filename
    assert result.path == expected
    assert expected.read_bytes() == model
    assert status.model.installed is True
    assert status.model.files == (dist.MODEL_ASSET.filename,)
    assert "api_key" not in repr(status).lower()


def test_install_refuses_to_overwrite_existing_unverified_runtime(tmp_path, monkeypatch):
    archive_a = archive({"llama-server.exe": b"exe"})
    archive_b = archive({"cuda.dll": b"dll"})
    patch_assets(monkeypatch, archive_a, archive_b, b"model")
    target = tmp_path / "runtime" / "local-llm" / dist.RUNTIME_VERSION
    target.mkdir(parents=True)
    (target / "user-file.bin").write_bytes(b"preserve")
    installer = dist.LlamaDistribution(tmp_path, opener=FakeOpener([FakeResponse(archive_a), FakeResponse(archive_b)]))

    with pytest.raises(dist.InstallationError, match="runtime"):
        installer.install_runtime()
    assert (target / "user-file.bin").read_bytes() == b"preserve"
    assert installer.opener.urls == []
