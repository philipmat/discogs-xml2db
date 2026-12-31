import bz2
import csv
import io
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from discogsxml2db.exporter import ArtistExporter
from discogsxml2db.parser import DiscogsArtistParser

# All artists and group names are synthetic; no external catalog is needed.
ARTISTS_XML = """<artists>
    <artist>
        <id>101</id><name>Fixture Artist One</name>
        <aliases><name>Fixture Alias</name></aliases>
        <groups>
            <name id="202">  示例, "Group" &amp; Friends  </name>
            <name id="203">Same Fixture Group</name>
            <name id="204">Same Fixture Group</name>
            <name>Legacy Group Without ID</name>
            <name id="not-an-id">Legacy Group With Invalid ID</name>
            <name id="">Legacy Group With Empty ID</name>
            <name id="205">  </name>
            <other id="206">Legacy Other Text</other>
        </groups>
        <members><name id="701">Fixture Member</name></members>
    </artist>
    <artist>
        <id>102</id><name>Fixture Artist Two</name>
        <groups><name id="203">Same Fixture Group</name></groups>
    </artist>
    <artist><id>103</id><name>Fixture Empty Groups</name><groups/></artist>
    <artist><id>104</id><name>Fixture No Groups</name></artist>
</artists>""".encode()

GROUP_HEADER = ["artist_id", "group_id", "group_name"]
GROUP_ROWS = [
    ["101", "202", '示例, "Group" & Friends'],
    ["101", "203", "Same Fixture Group"],
    ["101", "204", "Same Fixture Group"],
    ["102", "203", "Same Fixture Group"],
]


@pytest.fixture
def source_file(tmp_path: Path) -> Path:
    source = tmp_path / "discogs_20000101_artists.xml"
    source.write_bytes(ARTISTS_XML)
    return source


def read_rows(directory: Path, table: str, compressed: bool = False) -> list[list[str]]:
    path = directory / (f"{table}.csv.bz2" if compressed else f"{table}.csv")
    opener = bz2.open if compressed else open
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def test_parse_groups_preserves_legacy_text_and_keeps_ids() -> None:
    one, two, empty, absent = DiscogsArtistParser().parse(io.BytesIO(ARTISTS_XML))
    assert one.groups == [
        '示例, "Group" & Friends',
        "Same Fixture Group",
        "Same Fixture Group",
        "Legacy Group Without ID",
        "Legacy Group With Invalid ID",
        "Legacy Group With Empty ID",
        "Legacy Other Text",
    ]
    assert one.group_entries == [
        (202, '示例, "Group" & Friends'),
        (203, "Same Fixture Group"),
        (204, "Same Fixture Group"),
    ]
    assert two.groups == ["Same Fixture Group"]
    assert two.group_entries == [(203, "Same Fixture Group")]
    assert empty.groups == []
    assert empty.group_entries == []
    assert not hasattr(absent, "groups")
    assert getattr(absent, "group_entries", []) == []
    assert one.members == [(701, "Fixture Member")]


@pytest.mark.parametrize("compressed", [False, True])
def test_artist_group_export_and_existing_csvs(source_file: Path, tmp_path: Path, compressed: bool) -> None:
    output = tmp_path / "output"
    assert ArtistExporter(str(source_file), str(output), bz2=compressed).export() == 4
    assert read_rows(output, "artist_group", compressed) == [GROUP_HEADER, *GROUP_ROWS]
    assert read_rows(output, "group_member", compressed) == [
        ["group_artist_id", "member_artist_id", "member_name"],
        ["101", "701", "Fixture Member"],
    ]
    assert read_rows(output, "artist_alias", compressed) == [["artist_id", "alias_name"], ["101", "Fixture Alias"]]
    assert read_rows(output, "artist", compressed) == [
        ["id", "name", "realname", "profile", "data_quality"],
        ["101", "Fixture Artist One", "", "", ""],
        ["102", "Fixture Artist Two", "", "", ""],
        ["103", "Fixture Empty Groups", "", "", ""],
        ["104", "Fixture No Groups", "", "", ""],
    ]


def test_artist_group_respects_entity_limit(source_file: Path, tmp_path: Path) -> None:
    output = tmp_path / "limited"
    assert ArtistExporter(str(source_file), str(output), bz2=False, limit=1).export() == 1
    assert read_rows(output, "artist_group") == [GROUP_HEADER, *GROUP_ROWS[:3]]


def test_artist_group_header_without_relationships(tmp_path: Path) -> None:
    source = tmp_path / "discogs_20000101_artists.xml"
    source.write_text(
        "<artists><artist><id>999</id><name>Fixture Solo</name><groups/></artist></artists>", encoding="utf-8"
    )
    output = tmp_path / "empty"
    assert ArtistExporter(str(source), str(output), bz2=False).export() == 1
    assert read_rows(output, "artist_group") == [GROUP_HEADER]


def test_artist_dry_run_writes_no_files(source_file: Path, tmp_path: Path) -> None:
    output = tmp_path / "dry-run"
    assert ArtistExporter(str(source_file), str(output), bz2=False, dry_run=True).export() == 4
    assert not output.exists()


@pytest.mark.parametrize("compressed", [False, True])
def test_artist_group_batch_import(source_file: Path, tmp_path: Path, compressed: bool) -> None:
    root = Path(__file__).resolve().parents[1] / "sqlite"
    output = tmp_path / "output"
    database = tmp_path / "artists.sqlite"
    ArtistExporter(str(source_file), str(output), bz2=compressed).export()
    with closing(sqlite3.connect(database)) as db:
        db.executescript((root / "sql/CreateTables.sql").read_text(encoding="utf-8"))

    subprocess.run(
        [sys.executable, str(root / "importcsv.py"), f"--db={database}", *sorted(output.glob("*.csv*"))],
        check=True,
    )

    with closing(sqlite3.connect(database)) as db:
        db.executescript((root / "sql/CreateIndexes.sql").read_text(encoding="utf-8"))
        rows = db.execute("SELECT artist_id, group_id, group_name FROM artist_group ORDER BY artist_id, group_id")
        assert rows.fetchall() == [(int(artist), int(group), name) for artist, group, name in GROUP_ROWS]
        # A missing artist_group table used to interrupt the batch before group_member.csv.
        assert db.execute("SELECT * FROM group_member").fetchall() == [(101, 701, "Fixture Member")]
