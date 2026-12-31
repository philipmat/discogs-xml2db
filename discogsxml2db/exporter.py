import bz2
import contextlib
import csv
import glob
import gzip
import os

import requests
from tqdm import tqdm

from .parser import (
    DiscogsArtistParser,
    DiscogsLabelParser,
    DiscogsMasterParser,
    DiscogsReleaseParser,
)


def _write_entity(writer, entity, fields):
    writer.writerow([getattr(entity, i, "") for i in fields])


def _write_fields_rows(writer, entity, name, fields):
    writer.writerows([entity.id] + [getattr(element, i, "") for i in fields] for element in getattr(entity, name, []))


def _write_rows(writer, entity, name):
    writer.writerows([entity.id, element] for element in getattr(entity, name, []) if element)


_parsers = {
    "artist": DiscogsArtistParser,
    "label": DiscogsLabelParser,
    "master": DiscogsMasterParser,
    "release": DiscogsReleaseParser,
}


class EntityCsvExporter:
    """Read a Discogs dump XML file and exports SQL table records as CSV."""

    def __init__(
        self,
        entity,
        in_file_or_dir,
        out_dir,
        limit=None,
        bz2=True,
        dry_run=False,
        debug=False,
        max_hint=None,
        verbose=False,
    ):
        self.entity = entity
        self.parser = _parsers[entity]()
        self.max_hint = max_hint
        self.verbose = verbose

        if os.path.isfile(in_file_or_dir):
            self.pattern = in_file_or_dir
        else:
            lookup = f"discogs_[0-9]*_{entity}s.xml*"
            self.pattern = os.path.join(in_file_or_dir, lookup)

        # where and how the exporter will write to
        self.out_dir = out_dir
        self.limit = limit
        self.bz2 = bz2
        self.dry_run = dry_run
        self.write_csv_headers = True

        self.debug = debug
        self.progress_bar_width = 120

    def openfile(self):
        for fpath in glob.glob(self.pattern):
            if fpath.endswith(".gz"):
                return gzip.GzipFile(fpath)
            elif fpath.endswith(".xml"):
                return open(fpath, mode="rb")
            else:
                raise RuntimeError(f"unknown file type: {fpath}")

    def export(self):
        return self.export_from_file(self.openfile())

    @staticmethod
    def validate(entity):
        return True

    def build_ops(self):
        if self.bz2:
            open_func = bz2.open
            extension = ".csv.bz2"
        else:
            open_func = open
            extension = ".csv"

        operations = []
        for table, func, args in self.actions:
            fname = f"{table}{extension}"

            # opens file with newline='' to keep Windows export happy: https://stackoverflow.com/a/29116560
            os.makedirs(self.out_dir, exist_ok=True)
            out_file_obj = open_func(os.path.join(self.out_dir, fname), "wt", newline="", encoding="utf-8")
            writer = csv.writer(out_file_obj)

            if self.write_csv_headers:
                writer.writerow(csv_headers[table])

            operations.append((writer, func, args, out_file_obj))
        return operations

    def run_ops(self, entity, operations):
        for writer, f, args, _ in operations:
            if args is not None:
                f(writer, entity, *args)
            else:
                f(writer, entity)

    def clean_ops(self, operations):
        for _, _, _, fp in operations:
            fp.close()

    def export_from_file(self, fp):
        if not self.dry_run:
            operations = self.build_ops()

        # ncols=self.progress_bar_width does not seem to work well when the console is not as wide
        # leaving out ncols allows the tqdm to set out a good width
        cnt = 0
        with tqdm(
            total=self.max_hint,
            desc=f"Processing {self.entity:>10}s",
            unit=f"{self.entity}s",
        ) as pbar:
            for cnt, entity in enumerate(filter(self.validate, self.parser.parse(fp)), start=1):
                if not self.dry_run:
                    self.run_ops(entity, operations)
                pbar.update()
                if self.limit is not None and cnt >= self.limit:
                    break
            # max_hint is only an estimate of how many entities the dump holds, so once
            # the file is done, set the total to the real count and let the bar end at 100%
            pbar.total = pbar.n
            pbar.refresh()

        if not self.dry_run:
            self.clean_ops(operations)
        return cnt


class LabelExporter(EntityCsvExporter):
    def __init__(self, *args, **kwargs):
        super().__init__("label", *args, **kwargs)

        main_fields = [
            "id",
            "name",
            "contactinfo",
            "profile",
            "parentLabel",
            "parentLabelId",
            "data_quality",
        ]
        image_fields = ["type", "width", "height"]
        self.actions = (
            ("label", _write_entity, [main_fields]),
            ("label_url", _write_rows, ["urls"]),
            ("label_image", _write_fields_rows, ["images", image_fields]),
        )

    def validate(self, label):
        return bool(getattr(label, "name", None))


class ArtistExporter(EntityCsvExporter):
    def __init__(self, *args, **kwargs):
        super().__init__("artist", *args, **kwargs)

        main_fields = ["id", "name", "realname", "profile", "data_quality"]
        image_fields = ["type", "width", "height"]
        self.actions = (
            ("artist", _write_entity, [main_fields]),
            ("artist_alias", _write_rows, ["aliases"]),
            ("artist_namevariation", _write_rows, ["namevariations"]),
            ("artist_url", _write_rows, ["urls"]),
            ("artist_image", _write_fields_rows, ["images", image_fields]),
            ("artist_group", _write_fields_rows, ["group_entries", ["id", "name"]]),
            ("group_member", self.write_group_members, None),
        )

    @staticmethod
    def write_group_members(writer, artist):
        writer.writerows(
            [[artist.id, member_id, member_name] for member_id, member_name in getattr(artist, "members", [])]
        )

    def validate(self, artist):
        if not getattr(artist, "name", None):
            artist.name = f"[artist #{artist.id}]"
        return True


class MasterExporter(EntityCsvExporter):
    def __init__(self, *args, **kwargs):
        super().__init__("master", *args, **kwargs)

        main_fields = ["id", "title", "year", "main_release", "data_quality"]
        artist_fields = ["id", "name", "anv", "position", "join", "role"]
        video_fields = ["duration", "title", "description", "src"]
        image_fields = ["type", "width", "height"]
        self.actions = (
            ("master", _write_entity, [main_fields]),
            ("master_artist", _write_fields_rows, ["artists", artist_fields]),
            ("master_video", _write_fields_rows, ["videos", video_fields]),
            ("master_genre", _write_rows, ["genres"]),
            ("master_style", _write_rows, ["styles"]),
            ("master_image", _write_fields_rows, ["images", image_fields]),
        )


class ReleaseExporter(EntityCsvExporter):
    def __init__(self, *args, **kwargs):
        super().__init__("release", *args, **kwargs)

        main_fields = [
            "id",
            "title",
            "released",
            "country",
            "notes",
            "data_quality",
            "master_id",
            "status",
        ]
        label_fields = ["id", "name", "catno"]
        video_fields = ["duration", "title", "description", "src"]
        format_fields = ["name", "qty", "text", "descriptions"]
        company_fields = [
            "id",
            "name",
            "entity_type",
            "entity_type_name",
            "resource_url",
        ]
        identifier_fields = ["description", "type", "value"]
        track_fields = [
            "sequence",
            "position",
            "parent",
            "title",
            "duration",
            "track_id",
        ]
        image_fields = ["type", "width", "height"]

        self.artist_fields = [
            "id",
            "name",
            "extra",
            "anv",
            "position",
            "join",
            "role",
            "tracks",
        ]

        self.actions = (
            ("release", _write_entity, [main_fields]),
            ("release_genre", _write_rows, ["genres"]),
            ("release_style", _write_rows, ["styles"]),
            ("release_label", _write_fields_rows, ["labels", label_fields]),
            ("release_video", _write_fields_rows, ["videos", video_fields]),
            ("release_format", _write_fields_rows, ["formats", format_fields]),
            ("release_company", _write_fields_rows, ["companies", company_fields]),
            (
                "release_identifier",
                _write_fields_rows,
                ["identifiers", identifier_fields],
            ),
            ("release_track", _write_fields_rows, ["tracklist", track_fields]),
            # Two special operations
            ("release_artist", self.write_artists, None),
            ("release_track_artist", self.write_track_artists, None),
            ("release_image", _write_fields_rows, ["images", image_fields]),
        )

    def write_artists(self, writer, release):
        _write_fields_rows(writer, release, "artists", self.artist_fields)
        _write_fields_rows(writer, release, "extraartists", self.artist_fields)

    def write_track_artists(self, writer, release):
        writer.writerows(
            ([release.id, track.sequence, track.track_id] + [getattr(element, i, "") for i in self.artist_fields])
            for track in getattr(release, "tracklist", [])
            for element in (getattr(track, "artists", []) + getattr(track, "extraartists", []))
        )


_exporters = {
    "label": LabelExporter,
    "artist": ArtistExporter,
    "master": MasterExporter,
    "release": ReleaseExporter,
}


csv_headers = {
    table: columns.split()
    for table, columns in {
        "label": "id name contact_info profile parent_name parent_id data_quality",
        "label_url": "label_id url",
        "label_image": "label_id type width height",
        "artist": "id name realname profile data_quality",
        "artist_alias": "artist_id alias_name",
        "artist_namevariation": "artist_id name",
        "artist_url": "artist_id url",
        "artist_group": "artist_id group_id group_name",
        "group_member": "group_artist_id member_artist_id member_name",
        "artist_image": "artist_id type width height",
        "master": "id title year main_release data_quality",
        "master_artist": "master_id artist_id artist_name anv position join_string role",
        "master_video": "master_id duration title description uri",
        "master_genre": "master_id genre",
        "master_style": "master_id style",
        "master_image": "master_id type width height",
        "release": "id title released country notes data_quality master_id status",
        "release_artist": "release_id artist_id artist_name extra anv position join_string role tracks",
        "release_label": "release_id label_id label_name catno",
        "release_genre": "release_id genre",
        "release_style": "release_id style",
        "release_format": "release_id name qty text_string descriptions",
        "release_company": "release_id company_id company_name entity_type entity_type_name uri",
        "release_video": "release_id duration title description uri",
        "release_identifier": "release_id description type value",
        "release_track": "release_id sequence position parent title duration track_id",
        "release_track_artist": (
            "release_id track_sequence track_id artist_id artist_name extra anv position join_string role tracks"
        ),
        "release_image": "release_id type width height",
    }.items()
}


def main(arguments):
    out_base = arguments["--output"] or "."
    limit = int(arguments["--limit"]) if arguments["--limit"] else None
    bz2_on = arguments["--bz2"]
    debug = arguments["--debug"]
    dry_run = arguments["--dry-run"]

    # this is used to get a rough idea of how many items we can expect
    # in each dump file so that we can show the progress bar
    rough_counts = {
        "artists": 10_000_000,
        "labels": 2_400_000,
        "masters": 2_500_000,
        "releases": 19_500_000,
    }
    if arguments["--apicounts"]:
        headers = {"User-Agent": "discogs-xml2db/1.0 +https://github.com/philipmat/discogs-xml2db/"}
        response = requests.get("https://api.discogs.com/", timeout=5, headers=headers)
        with contextlib.suppress(TypeError, ValueError, AttributeError):
            rough_counts.update(response.json().get("statistics"))

    if arguments["INPUT_DIR"] and os.path.isdir(arguments["INPUT_DIR"]):
        # use --export to select the entities
        in_base = arguments["INPUT_DIR"]
        for entity in arguments["--export"]:
            expected_count = rough_counts[f"{entity}s"]
            exporter = _exporters[entity](
                in_base,
                out_base,
                limit=limit,
                bz2=bz2_on,
                debug=debug,
                max_hint=min(expected_count, limit or expected_count),
                dry_run=dry_run,
            )
            exporter.export()
    elif arguments["<INPUT_FILE>"] or os.path.isfile(arguments["INPUT_DIR"]):
        files = []
        if arguments["<INPUT_FILE>"]:
            files = arguments["<INPUT_FILE>"]
        else:
            files = [arguments["INPUT_DIR"]]
        for in_file in files:
            for entity, exporter_class in _exporters.items():
                # discogs files are named discogs_{date}_{entity}s.xml
                if f"_{entity}" in in_file:
                    expected_count = rough_counts[f"{entity}s"]
                    exporter = exporter_class(
                        in_file,
                        out_base,
                        limit=limit,
                        bz2=bz2_on,
                        debug=debug,
                        max_hint=min(expected_count, limit or expected_count),
                        dry_run=dry_run,
                    )
                    exporter.export()
                    break
