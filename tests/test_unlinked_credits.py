from pathlib import Path

import pytest

from discogsxml2db.exporter import ReleaseExporter


@pytest.mark.parametrize("artist_id", ["", "<id/>", "<id></id>"])
def test_unlinked_extra_credits_have_empty_artist_id(tmp_path: Path, artist_id: str) -> None:
    credit = f"<extraartists><artist>{artist_id}<name>Unlinked</name><role>Written-By</role></artist></extraartists>"
    source = tmp_path / "discogs_20000101_releases.xml"
    source.write_text(
        f'<releases><release id="1">{credit}'
        f"<tracklist><track><title>T</title>{credit}</track></tracklist></release></releases>",
        encoding="utf-8",
    )
    output = tmp_path / "output"

    assert ReleaseExporter(str(source), str(output), bz2=False).export() == 1

    release_artist = (output / "release_artist.csv").read_text(encoding="utf-8").splitlines()
    assert release_artist[1:] == ["1,,Unlinked,1,,1,,Written-By,"]
    track_artist = (output / "release_track_artist.csv").read_text(encoding="utf-8").splitlines()
    assert track_artist[1:] == ["1,1,1.1,,Unlinked,1,,1,,Written-By,"]
