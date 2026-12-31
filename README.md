# discogs-xml2db v2

discogs-xml2db is a python program for importing [discogs data dumps](https://data.discogs.com/)
into several databases.

It exports to CSV as an intermediate step.  
It can then import these CSV files into  MySQL, PostgreSQL, and SQLite
through provided scripts/instructions.

Instructions for importing into MongoDB, though these are untested.

Let us know how it goes!

## Experimental version

In parallel to the original Python codebase, we've worked on a parser/exporter
that's even faster. This is a complete rewrite in C# and initial results are highly
promising:

| File                             | Record Count | Python  |  C#   |
|----------------------------------|-------------:|:-------:|:-----:|
| discogs_20260901_artists.xml.gz  |   10,203,002 |  12:20  | 1:40  |
| discogs_20200901_labels.xml.gz   |    2,415,475 |  2:37   | 0:19  |
| discogs_20200901_masters.xml.gz  |    2,589,349 |  9:12   | 2:04  |
| discogs_20200901_releases.xml.gz |   19,417,067 | 3:11:42 | 50:04 |

If you're interested in testing one of these versions, read more about it
in the [.NET Parser README](./alternatives/dotnet/README.md) or grab
the appropriate binaries from the
[Releases page](https://github.com/philipmat/discogs-xml2db/releases).

While this version does not have complete feature-parity with the Python
version (yet), the core export-to-csv is there, and it's likely it will
eventually replace it.  
The best approach right now is: use dotnet version for export-to-csv,
then use the python scripts to import into your target DB.

![DotNet Build](https://github.com/philipmat/discogs-xml2db/workflows/DotNet%20Build/badge.svg)

## Running discogs-xml2db

![Build Status - develop](https://github.com/philipmat/discogs-xml2db/workflows/Python%20build%20check/badge.svg)

### Requirements

**discogs-xml2db requires python3** and some python modules.  
Additionally, the bash shell is used for automating some tasks.

**Note**: the minimum version _tested_ is the one that still receives
security updates according to <https://endoflife.date/python>. It
might work with earlier versions, but no guarantees.

Importing to some databases may require additional dependencies,
see the documentation for your target database below.

From the repository root, choose one of the following ways to set up an isolated environment.

#### With uv (recommended)

[uv](https://docs.astral.sh/uv/getting-started/installation/) can install Python if needed.
Choose a version with `--python`. The example uses Python 3.12. The `--seed` flag includes
pip for the database-specific install commands below.

```sh
uv venv --python 3.12 --seed .discogsenv
source .discogsenv/bin/activate
uv pip install -r requirements.txt
```

#### With Python and pip

If you already have Python installed, use the standard library's `venv` module.

```sh
python3 -m venv .discogsenv
source .discogsenv/bin/activate
python -m pip install -r requirements.txt
```

For either method, replace the `source` command with `.\.discogsenv\Scripts\Activate.ps1`
in Windows PowerShell. On Windows, use `py` in place of `python3` if needed.
Keep the environment active for the following steps. Run `python run.py --help` to check the installation.

### Downloading discogs dumps

Download the latest dump files from discogs manually from [discogs](https://data.discogs.com/)
or run `get_latest_dumps.sh`.

The script verifies each selected file against the matching Discogs SHA-256 checksum
using `sha256sum` or `shasum`. It exits with an error if verification fails.
Run `get_latest_dumps.sh --test` to preview the downloads without fetching checksums or dumps.

For manual downloads, get the appropriate checksum file from
[https://data.discogs.com/](https://data.discogs.com/),
place it in the same directory as the dumps and compare the checksums.

```sh
# run in folder where the data dump files have been downloaded
$ sha256sum -c discogs_*_CHECKSUM.txt
```

### Converting dumps to CSV

Run `run.py` to convert the dump files to csv.

There are two run modes:

1. You can point it to a directory where the discogs dump files are
   and use one or multiple `--export` options to indicate which files to process:

```sh
# ensure the virtual environment is active
(.discogsenv) $ python3 run.py \
  --bz2 \ # compresses resulting csv files
  --apicounts \ # provides more accurate progress counts
  --export artist --export label --export master --export release \
  --output csv-dir    # folder where to output the csv files
  dump-dir \ # folder where the data dumps are
```

2. You can specify the individual files instead:

```sh
# ensure the virtual environment is active
(.discogsenv) $ python3 run.py \
  --bz2 \ # compresses resulting csv files
  --apicounts \ # provides more accurate progress counts
  --output csv-dir    # folder where to output the csv files
  path/to/discogs_20200806_artist.xml.gz path/to/discogs_20200806_labels.xml.gz
```

`run.py` takes the following arguments:

- `--export`: the types of dump files to export: "artist", "label", "master", "release.  
  It matches the names of the dump files, e.g. "discogs_20200806_*artist*s.xml.gz"
  Not needed if the individual files are specified.
- `--bz2`: Compresses output csv files using bz2 compression library.
- `--limit=<lines>`: Limits export to some number of entities
- `--apicounts`: Makes the progress report more accurate by getting total amounts from Discogs API.
- `--output` : the folder where to store the csv files; default it current directory

The Python artist export also writes `artist_group.csv` (`artist_group.csv.bz2` with `--bz2`), with columns
`artist_id`, `group_id`, and `group_name`. Only entries with a nonempty name and an integer ID are exported as
relationships; entries that lack a usable ID or name are skipped. The existing `group_member.csv` export is unchanged.

For an existing database, run just the `CREATE TABLE artist_group` statement from your database's
`CreateTables.sql` before importing the new CSV files. For fresh databases, the setup steps below
already create the table. A group ID may refer to an artist outside a partial dump.

The exporter provides progress information in real time:

```text
Processing      labels:  99%|█████████████████████████████████████████▊| 1523623/1531339 [01:41<00:00, 14979.04labels/s]
Processing     artists: 100%|████████████████████████████████████████▊| 6861991/6894139 [09:02<00:02, 12652.23artists/s]
Processing    releases:  78%|█████████████████████████████▌        | 9757740/12560177 [2:02:15<36:29, 1279.82releases/s]
```

The total amount and percentages might be off a bit as the exact amount is not known while reading the file.  
Specifying `--apicounts` will provide more accurate predictions by getting the latest amounts from the Discogs API.

### Generating XML fixtures

For parity testing between the Python and .NET parsers, you can generate a small,
coherent set of XML fixtures (with relationships preserved across files).

Script: `tests/fixtures/generate_fixtures.py`

Example (runs against `tests/samples`):

```sh
uv run --with lxml python tests/fixtures/generate_fixtures.py \
  --input-dir tests/samples \
  --output-dir tests/fixtures \
  --size 25 \
  --complexity highest
```

Options:
- `--size`: number of releases to seed (default 25).
- `--complexity`: `highest` (default), `random`, or `mixed`.
  - `highest`: pick releases with the largest overall feature count (tracks, artists, labels,
    identifiers, videos, etc.). If availability scan is enabled, prioritizes releases that
    reference IDs present in the available dumps.
  - `random`: uniform random sample (deterministic with `--seed`).
  - `mixed`: combine a top slice of complex releases with a random remainder. Controlled by
    `--mixed-ratio`.
- `--mixed-ratio`: only used when `--complexity mixed`. Fraction of releases taken from the
  "top complexity" set; the remainder is random. Default `0.7`.
- `--availability-scan`: `auto` (default), `always`, or `never`.
  - `always`: scan artists/labels/masters to prefer releases whose references exist in those
    files (best coherence, slower on big dumps).
  - `never`: skip scanning; selection is purely by complexity/randomness.
  - `auto`: only scan if the combined size of artists/labels/masters is below
    `--availability-max-mb`.
- `--availability-max-mb`: size threshold used when `--availability-scan auto` (default 256).
- `--seed`: RNG seed used for deterministic sampling (default 1).
- `--input-dir`: folder containing the Discogs dumps (default `tests/samples`).
- `--output-dir`: folder to write fixtures (default `tests/fixtures`).
- `--progress-every`: print progress every N parsed entities (default 50,000; set to 0 to disable).
- `--manifest`: reuse an existing `manifest.json` to extract exactly the listed IDs.
  In this mode, selection/complexity options are ignored, and no graph expansion
  is performed; the script only pulls the specified entities from the dumps.

Outputs:
- Fixture XML files are written to `tests/fixtures/`.
- A `tests/fixtures/manifest.json` is produced with IDs, counts, and missing
  references for debugging.

The script supports both `.xml` and `.xml.gz` files and preserves XML header/doctype/namespace
if present. To run against the latest dumps in `./tmp`, use `--input-dir ./tmp`.

### Importing

If `pv` is available it will be used to display progress during import.  
To install it run `$ sudo apt-get install pv` on Ubuntu and Debian or check the
[installation instructions for other platforms](http://www.ivarch.com/programs/pv.shtml).  

Example output if using `pv`:

```sh
$ mysql/importcsv.sh 2020-05-01/csv/*
artist_alias.csv.bz2: 12,5MiB 0:00:03 [3,75MiB/s] [===================================>] 100%
artist.csv.bz2:  121MiB 0:00:29 [4,09MiB/s] [=========================================>] 100%
artist_image.csv.bz2:  7,3MiB 0:00:01 [3,72MiB/s] [===================================>] 100%
artist_namevariation.csv.bz2: 2,84MiB 0:00:01 [2,76MiB/s] [==>                         ] 12% ETA 0:00:07
```

#### Importing into PostgreSQL

```sh
# install PostgreSQL libraries (might be required for next step)
$ sudo apt-get install libpq-dev

# install the PostgreSQL package for python
# ensure the virtual environment has been activated
(.discogsenv) $ python -m pip install -r postgresql/requirements.txt

# Configure PostgreSQL username, password, database, ...
$ nano postgresql/postgresql.conf

# Create database tables
(.discogsenv) $ python3 postgresql/psql.py < postgresql/sql/CreateTables.sql

# Import CSV files
(.discogsenv) $ python3 postgresql/importcsv.py /csvdir/*

# Configure primary keys and constraints, build indexes
(.discogsenv) $ python3 postgresql/psql.py < postgresql/sql/CreatePrimaryKeys.sql
(.discogsenv) $ python3 postgresql/psql.py < postgresql/sql/CreateFKConstraints.sql
(.discogsenv) $ python3 postgresql/psql.py < postgresql/sql/CreateIndexes.sql
```

#### Importing into Mysql

```sh
# Configure MySQL username, password, database, ...
$ nano mysql/mysql.conf

# Create database tables
$ mysql/exec_sql.sh < mysql/CreateTables.sql

# Import CSV files
$ mysql/importcsv.sh /csvdir/*

# Configure primary keys and build indexes
$ mysql/exec_sql.sh < mysql/AssignPrimaryKeys.sql
```

#### Importing into SQLite

```sh
# Create database tables
$ sqlite3 /path/to/discogs.sqlite < sqlite/sql/CreateTables.sql

# Import CSV files
$ python3 sqlite/importcsv.py --db=/path/to/discogs.sqlite /csvdir/*

# Create indexes (optional but recommended for querying)
$ sqlite3 /path/to/discogs.sqlite < sqlite/sql/CreateIndexes.sql
```

#### Importing into MongoDB

The CSV files can be imported into MongoDB using
[mongoimport](https://docs.mongodb.com/manual/reference/program/mongoimport/).

```sh
mongoimport --db=discogs --collection=releases --type=csv --headerline --file=release.csv
```


### Database schema changes

The database schema was changed in v2.0 to be more consistent and normalize some more data.
The following things changed compared to *classic* `discogs-xml2db`:

- renamed table: `releases_labels` => `release_label`
- renamed table: `releases_formats` => `release_format`
- renamed table: `releases_artists` => `release_artist`
- renamed table: `tracks_artists` => `release_track_artist`
- renamed table: `track` => `release_track`
- renamed column: `release_artists.join_relation` => `release_artist.join_string`
- renamed column: `release_track_artist.join_relation` => `release_track_artist.join_string`
- renamed column: `release_format.format_name` => `release_format.name`
- renamed column: `label.contactinfo` => `label.contact_info`
- renamed column: `label.parent_label` => `label.parent_name`
- added: `label` has new `parent_id` field
- added: `release_label` has extra fields
- moved: `aliases` now in `artist_alias` table
- moved: `tracks_extra_artists` now in `track_artist` table with an extra flag
- moved: `releases_extra_artists` now in `release_track_artist` table with an extra flag
- moved: `release.genres` now in own `release_genre` table
- moved: `release.styles` now in own `release_style` table
- moved: `release.barcode` now in `release_identifier` table
- moved: `artist.anv` fields now in `artist_namevariation` table
- moved: `artist.url` fields now in `artist_url` table
- removed: `release_format.position` no longer exists but can use id field to preserve order when release has multiple formats.
- `release_track_artist` now use `tmp_track_id` to match to `tmp_track` in `release_track`

### Running discogs-xml2db classic

To run the classic version of discogs-xml2db, check out the v1.99 git tag.  
It contains both the classic and the speed-up version.

Please be aware that the classic version is no longer maintained.
