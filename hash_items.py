#!/usr/bin/env python3
"""Write one line per public file: SHA-256, size, date, SHA-1, item ID, filename. Python 3.6+, standard library only.

  hash_items.py OUT.tsv ITEM_DIR...          item directories (each holds <item>_files.xml)
  hash_items.py OUT.tsv - < item_dirs.txt    the same, one directory per line

  --mediatype movies   only items of this mediatype (default: all)
  --no-names      leave out the item ID and the filename
  --check         also recompute SHA-1 and compare it with <item>_files.xml (a fixity check)
  --max-mb 50     read at most this many megabytes per second, for each running copy
                  of this script (default 50, 0 = no limit)

It only reads: the item directories are never written to, and there is no network use.
It skips files marked private, items marked access-restricted, and symbolic links.
Safe to stop at any time: run the same command again and it continues after the last complete item.
Problems (missing file, wrong size, SHA-1 mismatch) go to OUT.tsv.problems, one per line."""
import argparse, hashlib, os, sys, time
import xml.etree.ElementTree as ET

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out"); ap.add_argument("items", nargs="+")
ap.add_argument("--no-names", action="store_true"); ap.add_argument("--check", action="store_true")
ap.add_argument("--mediatype"); ap.add_argument("--max-mb", type=float, default=50)
a = ap.parse_args()
BLOCK = 1 << 20
start, read = time.time(), 0
next_read = 0.0                                 # earliest time the next block may be read

def clean(s):                                   # keep one record on one line
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")

def hash_file(path):
    """SHA-256 (and SHA-1 with --check), at the chosen speed, without filling the disk cache."""
    global read, next_read
    h256, h1, size = hashlib.sha256(), hashlib.sha1() if a.check else None, 0
    with open(path, "rb", buffering=0) as f:
        while True:
            b = f.read(BLOCK)
            if not b: break
            h256.update(b)
            if h1: h1.update(b)
            size += len(b); read += len(b)
            if a.max_mb:                        # time lost to a slow disk is never made up with a burst
                next_read = max(next_read, time.time() - 0.1) + len(b) / (a.max_mb * 1e6)
                time.sleep(max(0, next_read - time.time()))
        if hasattr(os, "posix_fadvise"): os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    return h256.hexdigest(), h1.hexdigest() if h1 else None, size

def wanted(d, item):
    meta = ET.parse(os.path.join(d, item + "_meta.xml")).getroot()
    if a.mediatype and (meta.findtext("mediatype") or "").strip() != a.mediatype: return False
    return (meta.findtext("access-restricted-item") or "").strip().lower() != "true"

def one_item(d, item, problem):
    lines = []
    if not wanted(d, item): return lines
    for f in ET.parse(os.path.join(d, item + "_files.xml")).getroot().iter("file"):
        name, want = f.get("name") or "", (f.findtext("sha1") or "").strip().lower()
        if (f.findtext("private") or "").strip().lower() == "true" or not want: continue   # no SHA-1: the Archive's own index file
        path = os.path.realpath(os.path.join(d, name))
        if os.path.islink(os.path.join(d, name)) or not path.startswith(os.path.realpath(d) + os.sep): continue
        try: sha256, sha1, size = hash_file(path)
        except OSError as e: problem(item, name, "cannot read: %s" % e.strerror); continue
        if f.findtext("size") and int(f.findtext("size")) != size: problem(item, name, "size differs from files.xml"); continue
        if sha1 and sha1 != want: problem(item, name, "SHA-1 differs from files.xml"); continue
        mtime = f.findtext("mtime")
        date = time.strftime("%Y-%m-%d", time.gmtime(int(mtime))) if mtime else "unknown"
        lines.append("\t".join([sha256, str(size), date, want] + ([] if a.no_names else [clean(item), clean(name)])))
    return lines

if hasattr(os, "nice"): os.nice(19)             # give way to everything else on the machine
done_path = a.out + ".done"
done = set(open(done_path, encoding="utf-8").read().split("\n")) if os.path.exists(done_path) else set()
sizes = [int(x.rsplit("\t", 1)[1]) for x in done if x]
if os.path.exists(a.out): os.truncate(a.out, max(sizes or [0]))          # drop lines of an item that was cut short
finished = {x.rsplit("\t", 1)[0] for x in done if x}
dirs = (l.rstrip("\n") for l in sys.stdin) if a.items == ["-"] else a.items
n = 0
with open(a.out, "ab") as out, open(done_path, "a", encoding="utf-8") as dn, open(a.out + ".problems", "a", encoding="utf-8") as pr:
    for d in dirs:
        d = d.rstrip("/"); item = os.path.basename(d)
        if not item or clean(item) in finished: continue
        try: lines = one_item(d, item, lambda *p: pr.write("\t".join(map(clean, p)) + "\n"))
        except (OSError, ET.ParseError) as e: pr.write("%s\t\titem skipped: %s\n" % (clean(item), clean(str(e)))); pr.flush(); continue
        out.write("".join(l + "\n" for l in lines).encode("utf-8")); out.flush(); os.fsync(out.fileno())
        dn.write("%s\t%d\n" % (clean(item), out.tell())); dn.flush(); pr.flush(); n += 1
sec = max(time.time() - start, .001)
print("%d items, %.2f GB read in %.0f s (%.0f MB/s)" % (n, read / 1e9, sec, read / 1e6 / sec), file=sys.stderr)
