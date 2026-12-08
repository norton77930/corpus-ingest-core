import json
import sys

import pytest
import requests

from corpus_ingest_core.models import Episode


class FakeResponse:
    def __init__(self, status_code=200, headers=None, chunks=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = chunks or [b"audio", b"-bytes"]
        self.closed = False

    def iter_content(self, chunk_size=1024 * 1024):
        yield from self._chunks

    def close(self):
        self.closed = True


def _episode(audio_url="https://example.com/audio/EP672.mp3", title="EP672 又新高拉"):
    return Episode(
        podcast_id="gooaye",
        episode_ref="EP672",
        title=title,
        audio_url=audio_url,
        link="https://example.com/episode/EP672",
    )


def _use_tmp_audio_dir(monkeypatch, tmp_path):
    from corpus_ingest_core import storage

    audio_dir = tmp_path / "audio"
    monkeypatch.setattr(storage, "AUDIO_DIR", audio_dir)
    return audio_dir


def test_download_audio_uses_episode_audio_url(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    requested_urls = []
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda url, **_kwargs: requested_urls.append(url) or FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )

    asset = downloader.download_audio("gooaye", "EP672")

    assert requested_urls == ["https://example.com/audio/EP672.mp3"]
    assert asset.source_url == "https://example.com/audio/EP672.mp3"


def test_download_audio_raises_when_audio_url_missing(monkeypatch):
    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import AudioUrlMissingError

    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode(audio_url=None))

    with pytest.raises(AudioUrlMissingError, match="EP672"):
        downloader.download_audio("gooaye", "EP672")


def test_download_audio_streams_to_target_and_removes_part(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )

    asset = downloader.download_audio("gooaye", "EP672")

    assert asset.local_path.exists()
    assert asset.local_path.read_bytes() == b"audio-bytes"
    assert not asset.local_path.with_suffix(asset.local_path.suffix + ".part").exists()
    assert asset.downloaded is True
    assert asset.already_exists is False
    assert asset.size_bytes == len(b"audio-bytes")
    assert asset.content_type == "audio/mpeg"


def test_download_audio_skips_existing_target_without_http(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader
    from corpus_ingest_core.storage import audio_asset_path

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    episode = _episode()
    target = audio_asset_path("gooaye", "EP672", episode.title, ".mp3")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"existing")
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: episode)

    def fail_get(*_args, **_kwargs):
        raise AssertionError("HTTP should not be called for existing URL-extension target")

    monkeypatch.setattr(downloader.requests, "get", fail_get)

    asset = downloader.download_audio("gooaye", "EP672")

    assert asset.local_path == target
    assert asset.already_exists is True
    assert asset.downloaded is False
    assert asset.size_bytes == len(b"existing")


def test_download_audio_raises_for_non_2xx(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import DownloadFailedError

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(status_code=404),
    )

    with pytest.raises(DownloadFailedError, match="404"):
        downloader.download_audio("gooaye", "EP672")

    assert list((tmp_path / "audio").rglob("*")) == []


@pytest.mark.parametrize("error_type", [requests.ConnectionError, OSError])
def test_download_audio_wraps_mid_stream_failure_and_removes_part(monkeypatch, tmp_path, error_type):
    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import DownloadFailedError

    audio_dir = _use_tmp_audio_dir(monkeypatch, tmp_path)
    response = FakeResponse(headers={"Content-Type": "audio/mpeg"})

    def broken_iter_content(chunk_size=1024 * 1024):
        yield b"partial"
        raise error_type("connection reset")

    response.iter_content = broken_iter_content
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(downloader.requests, "get", lambda *_args, **_kwargs: response)

    with pytest.raises(DownloadFailedError, match="connection reset"):
        downloader.download_audio("gooaye", "EP672")

    assert list(audio_dir.rglob("*.part")) == []
    assert response.closed is True


def test_download_audio_wraps_final_replace_failure_and_removes_part(monkeypatch, tmp_path):
    from pathlib import Path

    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import DownloadFailedError

    audio_dir = _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )

    def refuse_replace(self, target):
        raise OSError("boom")

    monkeypatch.setattr(Path, "replace", refuse_replace)

    with pytest.raises(DownloadFailedError, match="boom"):
        downloader.download_audio("gooaye", "EP672")

    assert [path for path in audio_dir.rglob("*") if path.is_file()] == []


def _refuse_part_unlink(monkeypatch):
    from pathlib import Path

    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name.endswith(".part"):
            raise PermissionError("part file locked")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)


def test_download_audio_wraps_failure_to_remove_a_stale_part_before_download(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import DownloadFailedError
    from corpus_ingest_core.storage import audio_asset_path

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    episode = _episode()
    target = audio_asset_path("gooaye", "EP672", episode.title, ".mp3")
    target.parent.mkdir(parents=True, exist_ok=True)
    stale_part = target.with_suffix(".mp3.part")
    stale_part.write_bytes(b"stale")
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: episode)
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )
    _refuse_part_unlink(monkeypatch)

    with pytest.raises(DownloadFailedError, match="part file locked"):
        downloader.download_audio("gooaye", "EP672")

    assert stale_part.read_bytes() == b"stale"
    assert not target.exists()


def test_download_audio_keeps_the_stream_failure_when_part_cleanup_fails(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import DownloadFailedError

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    response = FakeResponse(headers={"Content-Type": "audio/mpeg"})

    def broken_iter_content(chunk_size=1024 * 1024):
        yield b"partial"
        raise requests.ConnectionError("connection reset")

    response.iter_content = broken_iter_content
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(downloader.requests, "get", lambda *_args, **_kwargs: response)
    _refuse_part_unlink(monkeypatch)

    with pytest.raises(DownloadFailedError) as raised:
        downloader.download_audio("gooaye", "EP672")

    assert "connection reset" in str(raised.value)
    assert "part file locked" not in str(raised.value)
    assert response.closed is True


def test_download_audio_keeps_the_replace_failure_when_part_cleanup_fails(monkeypatch, tmp_path):
    from pathlib import Path

    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import DownloadFailedError

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )

    def refuse_replace(self, target):
        raise OSError("boom")

    monkeypatch.setattr(Path, "replace", refuse_replace)
    _refuse_part_unlink(monkeypatch)

    with pytest.raises(DownloadFailedError) as raised:
        downloader.download_audio("gooaye", "EP672")

    assert "boom" in str(raised.value)
    assert "part file locked" not in str(raised.value)


def test_audio_filename_removes_windows_illegal_characters(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(
        downloader,
        "get_episode",
        lambda *_args: _episode(title=" bad <title> : / \\\\ | ? * name "),
    )
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )

    asset = downloader.download_audio("gooaye", "EP672")

    assert not any(character in asset.local_path.name for character in '<>:"/\\|?*')
    assert asset.local_path.name == "EP672__bad_title_name.mp3"


def test_url_extension_mp3_wins(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mp4"}),
    )

    asset = downloader.download_audio("gooaye", "EP672")

    assert asset.local_path.suffix == ".mp3"


def test_content_type_mp4_sets_m4a_when_url_has_no_extension(monkeypatch, tmp_path):
    from corpus_ingest_core import downloader

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(
        downloader,
        "get_episode",
        lambda *_args: _episode(audio_url="https://example.com/download?id=EP672"),
    )
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mp4"}),
    )

    asset = downloader.download_audio("gooaye", "EP672")

    assert asset.local_path.suffix == ".m4a"


def test_download_cli_parses_podcast_and_episode(monkeypatch, capsys, tmp_path):
    from scripts import download_episode

    from corpus_ingest_core.models import AudioAsset

    asset = AudioAsset(
        podcast_id="gooaye",
        episode_ref="EP672",
        title="EP672 又新高拉",
        source_url="https://example.com/audio/EP672.mp3",
        local_path=tmp_path / "EP672.mp3",
        content_type="audio/mpeg",
        size_bytes=123,
        downloaded=True,
        already_exists=False,
    )
    monkeypatch.setattr(download_episode, "download_audio", lambda *_args: asset)
    monkeypatch.setattr(
        sys,
        "argv",
        ["download_episode.py", "--podcast", "gooaye", "--episode", "latest"],
    )

    download_episode.main()

    payload = json.loads(capsys.readouterr().out)
    assert payload["podcast_id"] == "gooaye"
    assert payload["episode_ref"] == "EP672"
    assert payload["downloaded"] is True


def test_download_audio_refuses_a_non_rss_source_with_a_source_aware_error():
    """Spec 036: HTTP enclosure download has no meaning for an X video.

    Acquisition for those sources goes through the yt-dlp path instead, and the
    error must point there rather than failing inside the RSS lookup.
    """

    from corpus_ingest_core import downloader
    from corpus_ingest_core.errors import UnsupportedSourceTypeError

    with pytest.raises(UnsupportedSourceTypeError, match="x-video"):
        downloader.download_audio("x-raytar", "2071290493581840707")


def test_download_audio_refuses_youtube_and_names_the_ingest_path(monkeypatch):
    from corpus_ingest_core import config, downloader
    from corpus_ingest_core.errors import UnsupportedSourceTypeError
    from corpus_ingest_core.models import PodcastProfile

    monkeypatch.setattr(
        config,
        "load_podcast_profile",
        lambda podcast_id, path=None: PodcastProfile(
            podcast_id=podcast_id,
            display_name="yt",
            rss_url=None,
            language="en",
            default_episode_prefix=None,
            source_type="yt-video",
        ),
    )
    with pytest.raises(UnsupportedSourceTypeError, match="run_youtube_video_ingest"):
        downloader.download_audio("yt-foo-bar", "dQw4w9WgXcQ")


def test_download_audio_tolerates_a_stale_part_that_vanishes_before_unlink(monkeypatch, tmp_path):
    """A ``.part`` seen at the check but gone at the unlink is not a download failure."""

    from pathlib import Path

    from corpus_ingest_core import downloader

    _use_tmp_audio_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(downloader, "get_episode", lambda *_args: _episode())
    monkeypatch.setattr(
        downloader.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(headers={"Content-Type": "audio/mpeg"}),
    )
    real_exists = Path.exists

    def part_seen_then_gone(self, *args, **kwargs):
        # The .part was present when checked and removed by another process
        # before the unlink: the unlink then finds no file.
        if self.name.endswith(".part"):
            return True
        return real_exists(self, *args, **kwargs)

    monkeypatch.setattr(Path, "exists", part_seen_then_gone)

    asset = downloader.download_audio("gooaye", "EP672")

    assert asset.downloaded is True
    assert asset.local_path.read_bytes() == b"audio-bytes"
