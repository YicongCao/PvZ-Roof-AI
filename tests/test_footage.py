import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import footage
import review


class Timeline(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.run = dict(mode=15, result="goal", target=2, highest=2,
                        stats=dict(frames=60, duration=2, fps=30, speed=5, elapsedMs=10000,
                                   repeated=0, maxGap=167, clip=dict(width=1280, height=960)))
        self.events = [
            dict(kind="entered", ms=0, mode=15, flags=0, round=0, wave=0),
            dict(kind="flag", ms=1, flags=0, round=0, wave=0),
            dict(kind="wave", ms=1, flags=0, round=0, wave=0),
            dict(kind="choose", ms=2, round=0, deck=list(range(10))),
            dict(kind="opening", ms=3, sun=50, pots=15, mowers=5),
        ]
        for i in range(1, 21):
            if i == 11:
                self.events.append(dict(kind="flag", ms=i*400, round=0, wave=i, flags=1))
            self.events.append(dict(kind="wave", ms=i*400, round=0, wave=i, flags=int(i >= 11)))
        self.events.append(dict(kind="flag", ms=9000, round=0, wave=20, flags=2))
        self.frames = [f"{i},{round(i*1000/6)},0" for i in range(60)]

    def check_trace(self):
        (self.folder/"summary.json").write_text(json.dumps(self.run))
        (self.folder/"events.ndjson").write_text("\n".join(map(json.dumps, self.events)))
        (self.folder/"frames.csv").write_text("frame,realMs,duplicate\n" + "\n".join(self.frames))
        return footage.verify(self.folder)

    def test_chapters_and_timeline(self):
        run, events, flags = self.check_trace()
        self.assertEqual(footage.metadata(self.folder, run, events, flags), (1280, 1020))
        meta = (self.folder/"chapters.ffmeta").read_text()
        self.assertIn("START=0\nEND=880\ntitle=开局选卡", meta)
        self.assertIn("START=1800\nEND=2000\ntitle=已完成 2 旗", meta)
        w = footage.witness(events)
        self.assertEqual(w["format"], "garden-roof-checkpoints")
        self.assertEqual(len(w["rows"]), 22)
        self.assertEqual(w["rows"][-1], dict(ms=9000, stage=0, wave=20, flags=2))
        self.assertEqual(footage.stamp(3601.126), "1:00:01.13")

    def test_preloaded_resources_are_rejected(self):
        self.events[4]["sun"] = 9990
        with self.assertRaisesRegex(ValueError, "starting position"):
            self.check_trace()

    def test_skipped_wave_is_rejected(self):
        del self.events[5]
        with self.assertRaisesRegex(ValueError, "Missing or repeated"):
            self.check_trace()

    def test_odd_flag_cannot_be_credited_on_wave_ten(self):
        next(e for e in self.events if e["kind"] == "flag" and e["flags"] == 1)["wave"] = 10
        with self.assertRaisesRegex(ValueError, "odd flag"):
            self.check_trace()

    def test_jumps_resets_and_wrong_goal_are_rejected(self):
        self.events[-1]["flags"] = 3
        with self.assertRaisesRegex(ValueError, "successive"):
            self.check_trace()
        self.events[-1]["flags"] = 2
        self.run["target"] = 50
        with self.assertRaisesRegex(ValueError, "goal"):
            self.check_trace()
        self.events.insert(1, self.events[0])
        with self.assertRaisesRegex(ValueError, "fresh"):
            self.check_trace()

    def test_bad_frame_clock_is_rejected(self):
        self.frames[7] = "7,100,0"
        with self.assertRaisesRegex(ValueError, "not sequential"):
            self.check_trace()

    def test_strategy_index_requires_observed_actions(self):
        inputs = [
            dict(seq=1,ms=1,sent=True,action=dict(kind="collect")),
            dict(seq=2,ms=20,sent=False,action=dict(kind="plant")),
            dict(seq=3,ms=50,sent=True,action=dict(kind="plant")),
            dict(seq=4,ms=80,sent=True,action=dict(kind="fire",r=1,c=4,target=3,x=680,why="predicted impact")),
            dict(seq=5,ms=120,sent=True,action=dict(kind="shovel",r=3,c=2)),
        ]
        acks = [dict(seq=e["seq"],ms=e["ms"]+10,ok=e["seq"]!=3) for e in inputs]
        (self.folder/"inputs.ndjson").write_text("\n".join(map(json.dumps,inputs)))
        def index():
            (self.folder/"receipts.ndjson").write_text("\n".join(map(json.dumps,acks)))
            return review.moves(self.folder)
        moves = index()
        self.assertEqual([e['kind'] for e in moves],["fire","shovel"])
        self.assertEqual((moves[0]["target"],moves[0]["x"],moves[0]["ack"]),(3,680,90))
        acks.append(acks.pop() | {"ms": 115})
        with self.assertRaisesRegex(ValueError,"action clock"):
            index()
        acks.append(acks[0])
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            index()

    def test_interruption_never_yields_a_success(self):
        self.run["stats"]["interrupted"] = True
        with self.assertRaisesRegex(ValueError, "goal"):
            self.check_trace()
        self.events.append(dict(kind="error", ms=37000, reason="frame stall"))
        self.run["result"] = "interrupted"
        self.check_trace()
        # Legacy renderer did not write summary.json. Keep that distinction
        # explicit even if the last score happens to equal the target.
        (self.folder/"summary.json").unlink()
        (self.folder/"run.json").write_text(json.dumps({"mode":15,"target":2}))
        (self.folder/"inputs.ndjson").write_text("")
        fake = dict(streams=[dict(codec_type="video",width=1280,height=960)],
                    format={"duration":"2.000"})
        with patch("footage.probe",return_value=fake):
            record, _, _ = footage.verify(self.folder, partial=True)
        self.assertEqual(record["result"], "interrupted")
        self.assertEqual(record["stats"]["elapsedMs"], 9833)
        self.assertFalse((self.folder/"summary.json").exists())

    def test_capture_must_cover_goal_at_requested_speed(self):
        self.run["stats"]["speed"] = 6
        with self.assertRaisesRegex(ValueError, "cover"):
            self.check_trace()
        self.run["stats"]["speed"] = 5
        self.run["stats"]["elapsedMs"] = 11000
        with self.assertRaisesRegex(ValueError, "5x"):
            self.check_trace()


if __name__ == "__main__":
    unittest.main()
