import json
import os
import tempfile
import unittest
import zipfile

from pipeline import normalize, ours, records, transcribe

CUES = [{"t": 0.0, "e": 2.5, "text": "Hello everybody, welcome."}, {"t": 2.5, "e": 5.0, "text": "Celery juice."}]


def meta(**kw):
    m = {"id": "abc123def45", "title": "Protein Farce, Backyard Fire Pit Danger", "date": "2026-12-04",
         "duration_s": 7278, "live_status": "was_live"}
    return {**m, **kw}


def write_zip(path, files: dict[str, str], extra: dict[str, str] | None = None):
    with zipfile.ZipFile(path, "w") as z:
        for p, text in files.items():
            z.writestr("TranscriptsSrt/" + p + ".srt", text)
        for name, text in (extra or {}).items():
            z.writestr(name, text)


class Decide(unittest.TestCase):
    def test_path_reads_back_like_miguels(self):
        p = ours.path_for(meta(title="Moon Landing Hoax: Dying Runners?"))
        self.assertEqual(p, "Facebook & Youtube/Livestreams/2026/transcripts/12-4-26 - Moon Landing Hoax_ Dying Runners_")
        d = normalize.describe(p)
        self.assertEqual((d["date"], d["title"], d["series"]), ("2026-12-04", "Moon Landing Hoax: Dying Runners?", "Livestreams"))

    def test_video_goes_to_videos(self):
        self.assertIn("/Videos/2026/", ours.path_for(meta(live_status="not_live")))

    def test_transcribe_new_live(self):
        self.assertEqual(ours.decide(meta(), [])[0], "transcribe")

    def test_wait_while_live(self):
        self.assertEqual(ours.decide(meta(live_status="is_live"), []), ("wait", "is_live"))

    def test_skip_old_and_short(self):
        self.assertEqual(ours.decide(meta(date="2026-01-01"), [])[0], "skip")
        self.assertEqual(ours.decide(meta(duration_s=59), [])[0], "skip")

    def test_skip_what_miguel_has(self):
        miguel = [{"path": "x", "date": "2026-12-05", "title": "Protein Farce, Backyard Fire-Pit Danger & More"}]
        action, why = ours.decide(meta(), miguel)
        self.assertEqual(action, "skip")
        self.assertIn("Miguel", why)

    def test_similar_title_weeks_apart_is_another_talk(self):
        miguel = [{"path": "x", "date": "2026-11-04", "title": "Protein Farce, Backyard Fire-Pit Danger & More"}]
        self.assertEqual(ours.decide(meta(), miguel)[0], "transcribe")

    def test_podcast_episode_number_ignored(self):
        self.assertTrue(ours.same_talk({"date": "2025-12-06", "title": "121 Ending Times In The Book Of Revelation"},
                                       {"date": None, "title": "Ending Times In The Book Of Revelation"}))


class StoreAndRecords(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def store_with_one(self):
        s = ours.Store(os.path.join(self.dir, "store"))
        path = ours.path_for(meta())
        s.write_srt(path, transcribe.to_srt(CUES))
        s.record({**meta(), "status": "done", "path": path})
        s.record({**meta(id="old00000000", date="2025-01-01"), "status": "skipped", "reason": "before"})
        return s, path

    def test_zip_is_stable_and_restores(self):
        s, path = self.store_with_one()
        self.assertTrue(s.write_zip())
        self.assertFalse(s.write_zip())
        fresh = ours.Store(os.path.join(self.dir, "fresh"))
        self.assertEqual(fresh.restore(s.zip_path), 1)
        self.assertEqual(fresh.ledger["abc123def45"]["path"], path)
        self.assertEqual(fresh.pack(), s.pack())

    def test_records_merge_ours_with_exact_link(self):
        s, path = self.store_with_one()
        s.write_zip()
        miguel_zip = os.path.join(self.dir, "m.zip")
        write_zip(miguel_zip, {"Radio Shows/transcripts/001 Something": transcribe.to_srt(CUES[1:])})
        stats = records.build(miguel_zip, os.path.join(self.dir, "build"), None, links_path="/nonexistent",
                              ours_zip=s.zip_path)
        self.assertEqual((stats["records"], stats["ours"], stats["merged_duplicates"]), (2, 1, 0))
        with open(os.path.join(self.dir, "build", "manifest.json")) as f:
            man = json.load(f)
        mine = next(t for t in man["talks"] if t["path"] == path)
        self.assertEqual(mine["video"]["id"], "abc123def45")
        self.assertIn("ours", mine["flags"])

    def test_records_drop_ours_once_miguel_has_it(self):
        s, path = self.store_with_one()
        s.write_zip()
        miguel_zip = os.path.join(self.dir, "m.zip")
        write_zip(miguel_zip, {path: transcribe.to_srt(CUES)})
        stats = records.build(miguel_zip, os.path.join(self.dir, "build"), None, links_path="/nonexistent",
                              ours_zip=s.zip_path)
        self.assertEqual((stats["records"], stats["ours"], stats["ours_dropped_as_miguels"]), (1, 0, 1))


if __name__ == "__main__":
    unittest.main()
