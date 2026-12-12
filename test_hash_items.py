#!/usr/bin/env python3
"""Tests for hash_items.py. They make their own sample items in a temporary folder. Run: python3 test_hash_items.py"""
import hashlib, os, signal, subprocess, sys, tempfile, time, unittest
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hash_items.py")

def make_item(root, item, files, mediatype="movies", restricted=False, private=(), size_error=()):
    d = os.path.join(root, item); os.makedirs(d)
    with open(os.path.join(d, item + "_meta.xml"), "w", encoding="utf-8") as f:
        f.write("<metadata><identifier>%s</identifier><mediatype>%s</mediatype>%s</metadata>" % (
            escape(item), mediatype, "<access-restricted-item>true</access-restricted-item>" if restricted else ""))
    x = ["<files>", '<file name="%s_files.xml" source="original"><format>Metadata</format></file>' % item]
    for name, data in files.items():
        p = os.path.join(d, name); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(data)
        x.append('<file name=%s source="original"><mtime>1700000000</mtime><size>%d</size><sha1>%s</sha1>%s</file>' % (
            quoteattr(name), len(data) + (name in size_error), hashlib.sha1(data).hexdigest(), "<private>true</private>" if name in private else ""))
    with open(os.path.join(d, item + "_files.xml"), "w", encoding="utf-8") as f: f.write("\n".join(x + ["</files>"]))
    return d

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = self.tmp.name; self.out = os.path.join(self.root, "out.tsv")
        self.items = os.path.join(self.root, "items"); os.makedirs(self.items)
    def tearDown(self): self.tmp.cleanup()
    def run_script(self, *args, stdin=None, out=None):
        r = subprocess.run([sys.executable, SCRIPT, out or self.out] + list(args), input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out or self.out, encoding="utf-8") as f: return [l.rstrip("\n").split("\t") for l in f]
    def problems(self):
        with open(self.out + ".problems", encoding="utf-8") as f: return f.read()

    def test_lines_are_right(self):
        data = {"a.mp4": os.urandom(3000000), "sub/b.txt": b"hello", "empty": b"", "näme 文.ogv": b"x"}
        d = make_item(self.items, "one", data); rows = self.run_script(d)
        self.assertEqual({r[5]: r for r in rows}, {n: [hashlib.sha256(b).hexdigest(), str(len(b)), "2023-11-14", hashlib.sha1(b).hexdigest(), "one", n] for n, b in data.items()})
        self.assertEqual(self.problems(), "")

    def test_no_names(self):
        d = make_item(self.items, "one", {"a": b"1"})
        self.assertEqual([len(r) for r in self.run_script(d, "--no-names")], [4])

    def test_tab_and_newline_in_a_name_stay_on_one_line(self):
        d = make_item(self.items, "one", {"a": b"1"}); x = os.path.join(d, "one_files.xml")
        with open(os.path.join(d, "t\tn\nz"), "wb") as f: f.write(b"2")
        with open(x, encoding="utf-8") as f: s = f.read()
        with open(x, "w", encoding="utf-8") as f: f.write(s.replace("</files>", '<file name="t&#9;n&#10;z"><mtime>1700000000</mtime><size>1</size><sha1>%s</sha1></file></files>' % hashlib.sha1(b"2").hexdigest()))
        self.assertEqual(sorted(r[5] for r in self.run_script(d)), ["a", "t\\tn\\nz"])

    def test_skips_private_restricted_links_and_paths_outside(self):
        a = make_item(self.items, "a", {"ok": b"1", "hidden": b"2"}, private=("hidden",)); b = make_item(self.items, "b", {"no": b"3"}, restricted=True)
        with open(os.path.join(self.root, "secret"), "wb") as f: f.write(b"s")
        os.symlink(os.path.join(self.root, "secret"), os.path.join(a, "link")); x = os.path.join(a, "a_files.xml"); h = hashlib.sha1(b"s").hexdigest()
        with open(x, encoding="utf-8") as f: s = f.read()
        with open(x, "w", encoding="utf-8") as f: f.write(s.replace("</files>", '<file name="link"><sha1>%s</sha1></file><file name="../../secret"><sha1>%s</sha1></file></files>' % (h, h)))
        self.assertEqual([r[5] for r in self.run_script(a, b)], ["ok"])

    def test_mediatype(self):
        v, t = make_item(self.items, "v", {"a": b"1"}), make_item(self.items, "t", {"b": b"2"}, mediatype="texts")
        self.assertEqual([r[4] for r in self.run_script(v, t, "--mediatype", "movies")], ["v"])

    def test_problems_are_reported_and_left_out(self):
        d = make_item(self.items, "one", {"good": b"1", "gone": b"2", "short": b"3", "flip": b"4444"}, size_error=("short",))
        os.remove(os.path.join(d, "gone"))
        with open(os.path.join(d, "flip"), "wb") as f: f.write(b"4454")
        rows = self.run_script(d, os.path.join(self.items, "nothing"), "--check"); p = self.problems()
        self.assertEqual([r[5] for r in rows], ["good"])
        for w in ("gone\tcannot read", "short\tsize differs", "flip\tSHA-1 differs", "nothing\t\titem skipped"): self.assertIn(w, p)

    def test_stop_and_continue_gives_the_same_result(self):
        ds = [make_item(self.items, "i%02d" % i, {"f": os.urandom(1000000)}) for i in range(12)]
        want = self.run_script(*ds, "--max-mb", "0", out=self.out + "full")
        p = subprocess.Popen([sys.executable, SCRIPT, self.out, "--max-mb", "5"] + ds, stderr=subprocess.DEVNULL)
        end = time.time() + 30
        while time.time() < end and not (os.path.exists(self.out) and os.path.getsize(self.out) > 300): time.sleep(.02)
        p.send_signal(signal.SIGKILL); p.wait()
        with open(self.out, "ab") as f: f.write(b"half a li")          # a line that was cut off
        self.assertLess(os.path.getsize(self.out), os.path.getsize(self.out + "full"))
        self.assertEqual(self.run_script(*ds, "--max-mb", "0"), want)

    def test_speed_limit(self):
        d = make_item(self.items, "one", {"f": os.urandom(20000000)}); t = time.time(); self.run_script(d, "--max-mb", "10")
        self.assertGreater(time.time() - t, 1.8)

    def test_items_are_not_changed(self):
        d = make_item(self.items, "one", {"a": b"1", "b/c": b"2"})
        look = lambda: sorted((os.path.join(p, n), os.stat(os.path.join(p, n)).st_mtime_ns, os.path.getsize(os.path.join(p, n))) for p, _, fs in os.walk(d) for n in fs)
        before = look(); self.run_script(d, "--check"); self.assertEqual(look(), before)

    def test_several_copies_joined_equal_one_copy(self):
        ds = [make_item(self.items, "i%d" % i, {"f": os.urandom(1000), "g": os.urandom(10)}) for i in range(6)]
        one = self.run_script(*ds, out=self.out + "1"); ps = []
        for n in range(3):
            p = subprocess.Popen([sys.executable, SCRIPT, self.out + "p%d" % n, "-"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True)
            p.stdin.write("\n".join(ds[n::3] + ds[:1]) + "\n"); p.stdin.close(); ps.append(p)   # item 0 is on every "drive"
        for p in ps: self.assertEqual(p.wait(), 0)
        joined = set()
        for n in range(3):
            with open(self.out + "p%d" % n, encoding="utf-8") as f: joined |= {tuple(l.rstrip("\n").split("\t")) for l in f}
        self.assertEqual(joined, {tuple(r) for r in one})

if __name__ == "__main__": unittest.main(verbosity=2)
