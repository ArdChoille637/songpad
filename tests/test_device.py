"""Does SongPad's storage stay inside what the PicoCalc's card driver can take?
Runs the real store code on tests/devicecard.py (read that file first)."""
import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))
sys.path.insert(0, os.path.dirname(__file__))
from spad import store as store_mod, tabs
from spad.store import Store, ROOT, FULL
from devicecard import DeviceCard, CardBroken


def card_and_store():
    """A card as the installer leaves it: the three big folders made on a computer."""
    card = DeviceCard()
    for sub in ("songs", "ideas", "exports"):
        card.premake(ROOT + "/" + sub)
    return card, Store(card)


def old_song(card, st, sid, nsec, ntab, nrev):
    """A song laid out the way SongPad 1.3 wrote it (every file directly in sections/,
    tabs/ and history/), in folders made on a computer, as the installer leaves them."""
    d = "%s/songs/%s" % (ROOT, sid)
    for sub in ("sections", "tabs", "history"):
        card.premake(d + "/" + sub)
    secs, tbs = {}, {}
    for i in range(nsec):
        cid = "c%04x" % i
        secs[cid] = {"id": cid, "type": "verse", "label": "Verse %d" % i,
                     "lines": [{"t": "old line %d" % i, "c": []}]}
        card.write("%s/sections/%s.json" % (d, cid), json.dumps(secs[cid]))
    for i in range(ntab):
        tid = "t%04x" % i
        tbs[tid] = dict(tabs.new_tab("guitar", 1), id=tid, name="Old tab %d" % i)
        card.write("%s/tabs/%s.json" % (d, tid), json.dumps(tbs[tid]))
    song = {"v": 1, "id": sid, "title": "Old song", "key": "G", "mode": "major", "tempo": 90,
            "time": "3/4", "capo": 2, "order": list(secs) + list(secs)[:1], "tabs": list(tbs),
            "tags": [], "rev": 5}
    card.write(d + "/song.json", json.dumps(song))
    idx = []
    for seq in range(1, nrev + 1):
        body = {"song": dict(song, title="old rev %d" % seq), "secs": secs, "tabs": tbs}
        card.write("%s/history/r%d.json" % (d, seq), json.dumps(body))
        idx.append({"seq": seq, "ts": seq, "why": "auto", "ns": nsec, "nt": ntab, "sig": "x%d" % seq})
    if idx:
        card.write(d + "/history/index.json", json.dumps(idx))
    st._save_index(st.index() + [{"id": sid, "t": song["title"]}])
    return song, secs, tbs


class TheRuleItself(unittest.TestCase):
    """The stand-in card has to be as strict as the real one, or the rest proves nothing."""
    def setUp(self):
        self.c = DeviceCard()
        self.c.mkdir("/d")

    def test_six_files_fit_and_a_seventh_does_not(self):
        for i in range(6):
            self.c.write("/d/r%d.json" % i, "x")
        with self.assertRaises(CardBroken):
            self.c.write("/d/r6.json", "x")

    def test_a_name_over_13_characters_takes_more_room(self):
        for i in range(4):
            self.c.write("/d/ideas-2026-%02d.json" % i, "x")
        with self.assertRaises(CardBroken):
            self.c.write("/d/ideas-2026-04.json", "x")

    def test_room_comes_back_when_a_file_is_removed_or_rewritten(self):
        for i in range(6):
            self.c.write("/d/r%d.json" % i, "x")
        for turn in range(300):
            self.c.write("/d/r%d.json" % (turn % 6), "again")
            self.c.remove("/d/r%d.json" % (turn % 6))
            self.c.write("/d/n%d.json" % (turn % 6), "new")
            self.c.remove("/d/n%d.json" % (turn % 6))
            self.c.write("/d/r%d.json" % (turn % 6), "back")
        self.assertEqual(len(self.c.listdir("/d")), 2 + 6)

    def test_a_folder_made_on_a_computer_has_no_limit(self):
        self.c.premake("/mac")
        for i in range(200):
            self.c.write("/mac/ideas-2026-%03d.json" % i, "x")
        self.assertEqual(len(self.c.listdir("/mac")), 2 + 200)

    def test_listing_shows_dot_entries_and_removing_one_is_caught(self):
        self.assertEqual(self.c.listdir("/d"), [".", ".."])
        self.assertEqual(self.c.listdir("/"), ["d"])
        for name in self.c.listdir("/d"):
            with self.assertRaises(CardBroken):
                self.c.remove("/d/" + name)


class OnTheDevice(unittest.TestCase):
    def setUp(self):
        self.c, self.s = card_and_store()

    def fill(self, song):
        """Add sections and tabs until the store says the song is full."""
        st, secs, tbs = self.s, {}, {}
        while True:
            sec = st.new_section(song, "verse")
            if not sec:
                break
            sec["lines"][0]["t"] = "line of " + sec["id"]
            st.save_section(song["id"], sec)
            secs[sec["id"]] = sec
        while True:
            t = st.new_tab(song, tabs.new_tab("guitar", 1))
            if not t:
                break
            tbs[t["id"]] = t
        st.save_song(song)
        return secs, tbs

    def test_a_song_fills_up_and_then_says_so(self):
        st = self.s
        song = st.new_song("Big", "G")
        secs, tbs = self.fill(song)
        self.assertEqual((len(secs), len(tbs)), (FULL, FULL))
        self.assertEqual(len(set(song["order"])), FULL)
        self.assertIsNone(st.new_section(song))
        self.assertIsNone(st.new_tab(song, tabs.new_tab("bass", 1)))
        self.assertEqual(len(song["order"]), FULL)  # a refused section is not half added
        # room comes back, anywhere in the song
        for cid in song["order"][3::7]:
            st.delete_section(song, cid)
            del secs[cid]
        freed = FULL - len(secs)
        for _ in range(freed):
            sec = st.new_section(song)
            secs[sec["id"]] = sec
        self.assertIsNone(st.new_section(song))
        st.delete_tab(song, song["tabs"][0])
        self.assertIsNotNone(st.new_tab(song, tabs.new_tab("drums", 1)))
        st.save_song(song)
        # and everything reads back, from a store that has cached nothing
        again = Store(self.c)
        loaded = again.load_song(song["id"])
        self.assertEqual(sorted(again.load_sections(loaded)), sorted(secs))
        self.assertEqual(len(again.load_tabs(loaded)), FULL)

    def test_seventy_checkpoints_keep_the_newest_twenty(self):
        st = self.s
        song = st.new_song("Ring", "C")
        sec = st.new_section(song)
        secs = {sec["id"]: sec}
        for i in range(1, 71):
            song["title"] = "take %d" % i
            sec["lines"][0]["t"] = "words %d" % i
            self.assertEqual(st.snapshot(song, secs, {}, i, "auto"), i)
        revs = st.revisions(song["id"])
        self.assertEqual([r["seq"] for r in revs], list(range(70, 50, -1)))
        hist = "%s/songs/%s/history/" % (ROOT, song["id"])
        files = [p for p in self.c.tree() if p.startswith(hist)]
        self.assertEqual(len(files), 1 + st.MAX_REV)  # index.json + the ring, nothing left over
        for r in revs:  # every listed checkpoint still holds its own words
            body = st.read_json(st._rev(song["id"], r))
            self.assertEqual((body["seq"], body["song"]["title"]), (r["seq"], "take %d" % r["seq"]))
        self.assertIsNone(st.restore(song, secs, {}, 50, 99))  # dropped off the list
        song["title"] = "not saved yet"  # so the restore makes a checkpoint of its own first,
        got = st.restore(song, secs, {}, 51, 99)  # which lands on the very place number 51 is in
        self.assertEqual(got[0]["title"], "take 51")
        self.assertEqual(list(got[1].values())[0]["lines"][0]["t"], "words 51")
        self.assertEqual(st.revisions(song["id"])[0]["why"], "before restore")
        self.assertEqual(len(st.revisions(song["id"])), st.MAX_REV)

    def test_restore_puts_back_exactly_what_the_checkpoint_had(self):
        st = self.s
        other = st.new_song("Neighbour", "D")
        osecs, _ = self.fill(other)
        song = st.new_song("Mine", "G")
        a, b = st.new_section(song, "verse"), st.new_section(song, "chorus")
        a["lines"][0]["t"], b["lines"][0]["t"] = "first", "second"
        st.save_section(song["id"], a)
        st.save_section(song["id"], b)
        t1 = st.new_tab(song, tabs.new_tab("guitar", 1))
        st.save_song(song)
        secs, tbs = {a["id"]: a, b["id"]: b}, {t1["id"]: t1}
        before = json.loads(json.dumps([song, secs, tbs]))
        seq = st.snapshot(song, secs, tbs, 10, "save")
        # change everything: one section edited, one removed, one new; tab swapped
        a["lines"][0]["t"] = "rewritten"
        st.save_section(song["id"], a)
        st.delete_section(song, b["id"])
        del secs[b["id"]]
        c = st.new_section(song, "bridge")
        secs[c["id"]] = c
        st.delete_tab(song, t1["id"])
        t2 = st.new_tab(song, tabs.new_tab("drums", 1))
        song["title"] = "Mine, changed"
        st.save_song(song)
        got = st.restore(song, secs, {t2["id"]: t2}, seq, 20)
        self.assertEqual(json.loads(json.dumps(list(got))), before)
        again = Store(self.c)
        loaded = again.load_song(song["id"])
        self.assertEqual(loaded["title"], "Mine")
        self.assertEqual({k: v["lines"][0]["t"] for k, v in again.load_sections(loaded).items()},
                         {a["id"]: "first", b["id"]: "second"})
        self.assertEqual(list(again.load_tabs(loaded)), [t1["id"]])
        base = "%s/songs/%s/" % (ROOT, song["id"])
        self.assertFalse(self.c.exists(st._item(song["id"], "sections", c["id"])))
        self.assertFalse(self.c.exists(st._item(song["id"], "tabs", t2["id"])))
        self.assertEqual(sum(1 for p in self.c.tree() if p.startswith(base + "sections/")), 2)
        self.assertEqual([e["t"] for e in again.index()], ["Neighbour", "Mine"])
        # the other song was not touched
        self.assertEqual(sorted(again.load_sections(again.load_song(other["id"]))), sorted(osecs))

    def test_deleting_a_song_takes_only_that_song(self):
        st = self.s
        keep = st.new_song("Keep", "C")
        ksecs, ktabs = self.fill(keep)
        st.snapshot(keep, ksecs, ktabs, 1, "save")
        gone = st.new_song("Gone", "C")
        gsecs, gtabs = self.fill(gone)
        for i in range(25):
            gone["title"] = "Gone %d" % i
            st.snapshot(gone, gsecs, gtabs, i, "auto")
        st.delete_song(gone["id"])
        self.assertFalse(self.c.exists("%s/songs/%s" % (ROOT, gone["id"])))
        self.assertFalse([p for p in self.c.tree() if "/songs/%s/" % gone["id"] in p])
        self.assertEqual(self.c.listdir(ROOT + "/songs"), [".", "..", keep["id"]])
        again = Store(self.c)
        self.assertEqual([e["t"] for e in again.index()], ["Keep"])
        loaded = again.load_song(keep["id"])
        self.assertEqual(len(again.load_sections(loaded)), FULL)
        self.assertEqual(len(again.load_tabs(loaded)), FULL)
        self.assertEqual(len(again.revisions(keep["id"])), 1)

    def test_a_copy_of_an_old_song_is_laid_out_the_safe_way(self):
        st = self.s
        song, secs, tbs = old_song(self.c, st, "s0a0b0c", 10, 8, 0)
        new = st.duplicate_song(song["id"])  # its folders are made by the PicoCalc
        self.assertEqual((new["tempo"], new["time"], new["capo"]), (90, "3/4", 2))
        self.assertEqual(len(new["order"]), 11)
        self.assertEqual(new["order"][0], new["order"][-1])  # the repeat is still a repeat
        self.assertFalse(set(new["order"]) & set(song["order"]))
        got = st.load_sections(new)
        self.assertEqual([got[c]["lines"][0]["t"] for c in new["order"]],
                         [secs[c]["lines"][0]["t"] for c in song["order"]])
        self.assertEqual([t["name"] for t in st.load_tabs(new).values()],
                         [t["name"] for t in tbs.values()])
        self.assertEqual(st.load_song(new["id"])["order"], new["order"])
        self.assertEqual(len(st.load_sections(st.load_song(song["id"]))), 10)  # original untouched

    def test_old_checkpoints_stay_readable_and_leave_one_by_one(self):
        st = self.s
        song, secs, tbs = old_song(self.c, st, "s0a0b0c", 3, 1, 20)
        hist = "%s/songs/%s/history/" % (ROOT, song["id"])
        self.assertEqual([r["seq"] for r in st.revisions(song["id"])], list(range(20, 0, -1)))
        got = st.restore(song, secs, tbs, 7, 50)  # an old-style checkpoint
        self.assertEqual(got[0]["title"], "old rev 7")
        self.assertEqual(st.load_song(song["id"])["title"], "old rev 7")
        self.assertEqual(len(st.load_sections(got[0])), 3)
        # that made checkpoint 21 (new style) and dropped number 1 with its file
        self.assertFalse(self.c.exists(hist + "r1.json"))
        self.assertTrue(self.c.exists(hist + "r2.json"))
        self.assertTrue(self.c.exists(hist + "0/r1.json"))  # 21 lives in the ring, place 1
        song = got[0]
        for i in range(22, 60):
            song["title"] = "new %d" % i
            self.assertEqual(st.snapshot(song, got[1], got[2], i, "auto"), i)
            mixed = st.revisions(song["id"])
            self.assertEqual(len(mixed), st.MAX_REV)
            for r in mixed:  # at every step, each listed checkpoint can be read
                body = st.read_json(st._rev(song["id"], r))
                self.assertEqual(body.get("seq", r["seq"]), r["seq"])
        left = sorted(p[len(hist):] for p in self.c.tree() if p.startswith(hist))
        self.assertEqual(len(left), 1 + st.MAX_REV)
        self.assertFalse([p for p in left if "/" not in p and p != "index.json"])  # no old files left

    def test_a_checkpoint_cut_off_by_power_loss_is_refused_not_mixed_up(self):
        st = self.s
        song = st.new_song("Torn", "C")
        sec = st.new_section(song)
        secs = {sec["id"]: sec}
        for i in range(1, 22):
            song["title"] = "take %d" % i
            st.snapshot(song, secs, {}, i, "auto")
        # Power was lost after checkpoint 21's file was written (over number 1's place)
        # but before the list was: the list still names 1..20.
        idx_path = "%s/songs/%s/history/index.json" % (ROOT, song["id"])
        idx = json.loads(self.c.read(idx_path))
        stale = [dict(idx[0], seq=1)] + idx[:-1]
        self.c.write(idx_path, json.dumps(stale))
        again = Store(self.c)
        self.assertIsNone(again.restore(song, secs, {}, 1, 99))
        self.assertEqual(again.restore(song, secs, {}, 2, 99)[0]["title"], "take 2")

    def test_ideas_listing_ignores_the_dot_entries(self):
        st = self.s
        st.add_idea("porch light", 1, "2026-11")
        st.add_idea("second", 2, "2026-12")
        ideas = st.list_ideas()
        self.assertEqual([i["text"] for i in ideas], ["second", "porch light"])
        self.assertTrue(st.delete_idea(ideas[1]["id"]))
        self.assertEqual([i["text"] for i in st.list_ideas()], ["second"])

    def test_a_heard_track_still_fits_in_a_full_song(self):
        st = self.s
        song = st.new_song("Track", "A")
        secs, tbs = self.fill(song)
        for i in range(25):
            st.snapshot(song, secs, tbs, i, "auto")
        st.save_muse(song["id"], {"rev": 1})
        heard = {"v": 1, "bpm": 92.0, "per": 652.17, "t0": 400.5, "nb": 4, "d": 0}
        peaks = bytes(range(256)) * 40  # (every byte value, the line end among them)
        for _ in range(3):  # listening again writes over the old file
            self.assertTrue(st.save_track(song["id"], dict(heard), peaks))
        r, pk = Store(self.c).load_track(song["id"])
        self.assertEqual((r["bpm"], r["t0"], bytes(pk)), (92.0, 400.5, peaks))
        # cut off while it was being written: not half a waveform, but nothing
        p = "%s/songs/%s/track.bin" % (ROOT, song["id"])
        self.c.files[p] = self.c.files[p][:-100]
        self.assertIsNone(st.load_track(song["id"]))
        self.c.files[p] = b"\xff\xfe not a track"
        self.assertIsNone(st.load_track(song["id"]))
        self.assertIsNone(st.load_track(st.new_song("None", "C")["id"]))
        st.delete_song(song["id"])
        self.assertFalse([f for f in self.c.tree() if song["id"] in f])

    def test_every_name_in_a_song_folder_is_short(self):
        st = self.s
        song = st.new_song("Names", "C")
        secs, tbs = self.fill(song)
        for i in range(25):
            song["title"] = "n%d" % i
            st.snapshot(song, secs, tbs, i, "auto")
        base = "%s/songs/%s/" % (ROOT, song["id"])
        for p in self.c.tree():
            if p.startswith(base):
                for part in p[len(base):].split("/"):
                    self.assertLessEqual(len(part), 13, p)


class ExamplesOnTheDevice(unittest.TestCase):
    def test_adding_the_examples_from_settings(self):
        from spad import examples
        card, st = card_and_store()
        self.assertEqual(examples.add(st), len(examples.SONGS))
        self.assertEqual(examples.add(st), 0)
        for e in st.index():
            song = st.load_song(e["id"])
            self.assertEqual(len(st.load_sections(song)), len(set(song["order"])))
            self.assertEqual(len(st.load_tabs(song)), len(song["tabs"]))


if __name__ == "__main__":
    unittest.main()
