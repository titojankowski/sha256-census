# sha256-census

A short, read-only script that writes one line per public file in a set of Internet Archive items:

| SHA-256 | size | date | SHA-1 | item ID | filename |
|---|---|---|---|---|---|

The Archive's public records give an MD5 and a SHA-1 for each file. This adds SHA-256.
The size is the number of bytes read. The date is the file's `mtime` in `<item>_files.xml`, in UTC. The SHA-1 is copied from the same file.

This is an independent project. It is not made or endorsed by the Internet Archive.

## What it does and does not do

- It only reads. Item directories are never written to, and there is no network use.
- It skips files marked private, items marked access-restricted, symbolic links, and paths outside the item.
- It runs at the lowest priority (`nice 19`) and has a speed limit: 50 MB/s for each running copy, unless you change it.
- You can stop it at any time. The same command continues after the last complete item.
- It is one file, for Python 3.6 or later, with the standard library only.

## Run it

Run it where the files are. Each item directory must hold `<item>_files.xml` and `<item>_meta.xml`.

```sh
python3 hash_items.py results.tsv /0/items/SOME_ITEM /0/items/ANOTHER_ITEM
```

One copy for each drive, videos only:

```sh
for d in /[0-9]*; do
  find "$d/items" -mindepth 1 -maxdepth 1 -type d |
    python3 hash_items.py "results-$(hostname)-${d#/}.tsv" - --mediatype movies &
done; wait
```

The copies do not need to talk to each other: each one reads its own drive and writes its own file.
Join them with `sort -u results-*.tsv`. This also removes the second line for an item that is on two drives.

| Option | |
|---|---|
| `--max-mb 50` | read at most this many megabytes per second, for each copy (0 = no limit) |
| `--mediatype movies` | only items of this mediatype |
| `--check` | also recompute SHA-1 and compare it with `<item>_files.xml` (a fixity check) |
| `--no-names` | leave out the item ID and the filename |

Besides the results file it writes two more next to it: `.done` (finished items, used to continue) and
`.problems` (missing files, wrong sizes, and SHA-1 differences with `--check`). A file with a problem is not in the results.

## Tests

```sh
python3 test_hash_items.py
```

The tests make their own sample items in a temporary folder.

## Not known yet

It was tested on downloaded copies of a few public items, not on the Archive's own servers.

It was also run on 100,000 small made-up items (300,000 files): 71 seconds on a laptop, 22 MB of memory.

## License

Public domain ([Unlicense](LICENSE)). Use it for anything, no credit needed.
