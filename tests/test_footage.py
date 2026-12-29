import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import footage
import review
import evidence
import forecast
import showcase
import trials
from report import round_index, trial_chart


class ForecastAudit(unittest.TestCase):
    def setUp(self):
        self.enemy = dict(key=1, type=18, r=0, x=500, eat=False, frozen=False, chilled=False)
        self.first = dict(seq=5, round=0, t=100, enemies=[self.enemy], aimTracks=[[1, [[100,500]]]])
        self.future = dict(seq=25, round=0, t=480, enemies=[dict(self.enemy, x=400)])
        self.tables = dict(lead={"*/0":40}, pogo={"*/0":90, "18/0":105})

    def check(self, frames):
        stats = forecast.measure(frames, {5}, self.tables)
        return list(forecast.results("game", stats))

    def test_only_matched_targets_at_confirmed_shots_contribute(self):
        other = dict(self.enemy, key=2)
        start = dict(self.first, enemies=[self.enemy,other], aimTracks=[[1,[[100,500]]],[2,[[100,500]]]])
        overall, pogo = self.check([start,self.future])
        self.assertEqual(pogo,dict(overall,group="pogo"))
        self.assertEqual(overall,dict(run="game",group="all",shots=1,matchedShots=1,candidates=2,paired=1,
                                      stationaryMAE=100,slowOnlyMAE=10,baseModelMAE=60,deployedMAE=5))
        with self.assertRaisesRegex(ValueError,"Missing confirmed"):
            self.check([self.future])

    def test_match_nearest_time_before_identity_and_never_cross_rounds(self):
        for bad in (dict(self.future,t=536),dict(self.future,round=1),dict(self.future,enemies=[]),
                    dict(self.future,enemies=[dict(self.enemy,r=1)]),
                    dict(self.future,enemies=[dict(self.enemy,type=23)])):
            a, _ = self.check([self.first,bad])
            self.assertEqual(a["matchedShots"],0)
            self.assertIsNone(a["deployedMAE"])
        # The enemy is gone at the closest frame. Do not use an earlier sighting.
        a, _ = self.check([self.first,dict(self.future,t=470),dict(self.future,seq=26,enemies=[])])
        self.assertEqual(a["paired"],0)
        a, _ = self.check([self.first,dict(self.future,t=500)])
        self.assertEqual(a["stationaryMAE"],95)


class TrialIndex(unittest.TestCase):
    def test_final_round_uses_the_last_sample_and_only_confirmed_shots(self):
        folder = Path("match30")
        record = dict(run=folder.name, result="lost", lastRound=25, lastWave=1, shots=2,
                      lastSun=155, lastCannons=1, lastMowers=0)
        obs = dict(mode=15, scene=3, round=24, wave=0, ms=30, sun=50,
                   plants=[{"type":47},{"type":1}], mowers=[{}])
        fire = dict(action={"kind":"fire"}, sent=True, seq=1, round=24, wave=1)
        files = {
            "receipts": [dict(seq=i, ok=i!=2) for i in range(1,4)],
            "inputs": [dict(fire,round=23,seq=3),fire,dict(fire,seq=2)],
            "observations": [dict(obs,round=23,ms=15), obs, dict(obs,wave=1,ms=40),
                             dict(obs,wave=1,ms=50,sun=155,mowers=[])]
        }
        with patch("trials.lines", side_effect=lambda file: files[file.stem]):
            waves = trials.wave_rows(folder,record)
            self.assertEqual(len(waves),2)
            self.assertEqual(waves[-1]["sampleMs"],50)
            self.assertEqual(round_index(waves)[("match30",25)], [[50,1,1,0],[155,1,0,1]])
            with self.assertRaisesRegex(ValueError,"wave order"):
                round_index(waves[::-1])
            with self.assertRaisesRegex(ValueError,"Shot total"):
                trials.wave_rows(folder,dict(record,shots=1))
            with self.assertRaisesRegex(ValueError,"Terminal"):
                trials.wave_rows(folder,dict(record,lastSun=50))
            del files["observations"][1]
            with self.assertRaisesRegex(ValueError,"Missing wave"):
                trials.wave_rows(folder,record)

    def test_trial_chart_links_the_film_to_the_matching_record_and_validates_the_score(self):
        film = dict(engine="guest", policy="roof-v1.13", confirmed={"fire":1081})
        winner = dict(run="match27", policy="roof-v1.13", formation="ten", engine="guest",
                      result="goal", flags="50", lastRound="25", lastWave="20", lastSun="5415",
                      lastCannons="10", lastMowers="5", shots="1081")
        other = dict(winner, run="match28", result="lost", flags="46", shots="1004")
        chart = trial_chart([other,winner], film)
        self.assertEqual(chart.count('aria-pressed="true"'), 1)
        self.assertIn("第 27 局",chart.split("<output")[-1])
        self.assertIn("1,081",chart)
        for bad in [winner, dict(other, flags="50"), dict(other, engine="stale")]:
            with self.assertRaises(ValueError):
                trial_chart([winner,bad],film)

    def test_frame_comparison_requires_a_pair_per_frame(self):
        data = "n:1 Y:0.999 All:0.999 (30.0)\nn:2 Y:0.981 All:0.981 (17.2)\n"
        self.assertEqual(footage.similarity(data, 2), dict(frames=2,mean=.99,minimum=.981,worstFrame=1))
        for invalid in [data.replace("n:2","n:3"),data.replace("0.981","nan"),data.splitlines()[0]]:
            with self.assertRaises(ValueError):
                footage.similarity(invalid, 2)

    def test_b_frames_sorted_by_presentation_time_but_missing_frames_rejected(self):
        with patch("footage.subprocess.check_output", return_value="0\n0.067\n0.033\n"):
            self.assertAlmostEqual(footage.pts_error("sample.mkv",3,30), .333333)
        for pts in ["0\n0.067\n", "0\n0.033\n0.033\n", "0\n0.033\n0.069\n"]:
            with patch("footage.subprocess.check_output", return_value=pts), self.assertRaises(ValueError):
                footage.pts_error("sample.mkv",3,30)

    def test_movie_copy_can_be_modified_without_changing_the_record(self):
        with tempfile.TemporaryDirectory() as work:
            original = Path(work)/"record.mp4"
            copy = Path(work)/"copy.mp4"
            original.write_bytes(b"verify content")
            showcase.copy_film(original,copy)
            self.assertEqual(copy.read_bytes(),original.read_bytes())
            self.assertFalse(copy.samefile(original))
            copy.write_bytes(b"edited copy")
            self.assertEqual(original.read_bytes(),b"verify content")

    def test_only_matching_source_trees_and_model_sets_are_accepted(self):
        sources = {name:"right" for name in trials.REQUIRED}
        with (patch("trials.history", return_value=["old","right"]),
              patch("trials.committed_hash", side_effect=lambda rev,path: rev)):
            self.assertEqual(trials.revision(dict(sources=sources)),"right")
            with self.assertRaisesRegex(ValueError,"source set"):
                trials.revision(dict(sources=sources,aimModel="pogo"))
            sources["live/policy.mjs"] = "different"
            with self.assertRaisesRegex(ValueError,"Git history"):
                trials.revision(dict(sources=sources))

    def test_engine_versions_and_duplicate_attempts_cannot_be_pooled(self):
        rec = dict(run="first",engine="A")
        with patch("trials.trial", side_effect=lambda d: d):
            with self.assertRaisesRegex(ValueError,"Duplicate"):
                trials.compare([rec,rec])
            with self.assertRaisesRegex(ValueError,"one engine"):
                trials.compare([rec,dict(run="other",engine="B")])
            self.assertEqual(len(trials.compare([rec,rec | {"run":"second"}])),2)


class PolicyEvidence(unittest.TestCase):
    def setUp(self):
        self.model = dict(decision=900, tree=dict(feature="visible", cut=2,
                          left=dict(tick=1050), right=dict(tick=1300)))
        self.row = dict(round=2,wave=16,ms=9000,observed=1500,due=1900,tick=1300,
                        path=[["visible",3,">",2]],
                        observation=dict(visible=3,central_front_x=740,front_x=704,pogo=0))

    def test_tree_is_recomputed_and_actions_are_linked(self):
        dest = evidence.infer(self.model,[self.row])[2,16]
        self.assertEqual((dest["round"],dest["videoMs"]),(3,1800))
        action = dict(kind="plant",type=2,r=2,c=6,why="timing tree",tick=1300,observed=1500,due=1900)
        event = dict(action=action,ms=14000,t=1950)
        evidence.bind(dest,event,True)
        self.assertEqual((dest["attempts"],dest["confirmed"],dest["firstActionVideoMs"]),(1,1,2800))
        evidence.bind(dest,dict(action=dict(kind="fire",why="predicted impact")),False)
        self.assertEqual((dest["predictedShots"],dest["confirmedShots"]),(1,0))
        with self.assertRaisesRegex(ValueError,"model decision"):
            evidence.bind(dest,event | {"t":2051},True)

    def test_inconsistent_or_repeated_decision(self):
        for key,value in (("tick",1050),("path",[]),("due",2200)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                evidence.infer(self.model,[self.row | {key:value}])
        with self.assertRaisesRegex(ValueError,"Repeated"):
            evidence.infer(self.model,[self.row,self.row])

    def test_full_motion_history_can_reconstruct_the_logged_aim(self):
        enemy = dict(type=12, hp=1200, x=755, r=1, helmet=0, shield=0, key=7,
                     eat=False, chilled=False, frozen=False)
        track = [[100,780],[175,761],[200,755]]
        table = {"12/0/*/5": 89, "12/0": 71.5}
        state = dict(t=200,enemies=[enemy],aimTracks=[[7,track]],aimAge=175)
        shot = dict(target=1,x=748,pair=True)
        self.assertEqual(evidence.lead_distance(200,enemy,track,table),89)
        self.assertEqual(evidence.stationary_targets(state,shot,True), {764})
        self.assertEqual(evidence.targets_for(state,shot,True,dict(lead=table)), {748})
        enemy["frozen"]=True
        self.assertEqual(evidence.targets_for(state,shot,True,dict(lead=table)), {764})
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            evidence.targets_for(state | dict(aimTracks=[]),shot,True,dict(lead=table))
        track.insert(0, [210,750])
        with self.assertRaisesRegex(ValueError, "history"):
            evidence.lead_distance(200,enemy,track,table)

    def test_aim_and_slope_of_an_intercept_are_recomputed(self):
        enemy = dict(type=18, key=123, x=345, r=0, frozen=False, eat=False,
                     object=True, chilled=True)
        state = dict(t=400,enemies=[enemy],aimTracks=[[123,[[300,371],[400,345]]]])
        shot = dict(target=0,rescue=123,x=340,y=130)
        self.assertEqual(evidence.targets_for(state,shot,True,{"pogo":{"18/1":68}}),{340})
        self.assertEqual(evidence.stationary_targets(state,shot,True),{408})
        with self.assertRaisesRegex(ValueError,"intercept"):
            evidence.stationary_targets(state,shot | dict(y=110),True)
        enemy["object"] = False
        with self.assertRaisesRegex(ValueError,"intercept"):
            evidence.stationary_targets(state,shot,True)

    def test_paired_pogo_bound_is_derived_from_observed_positions(self):
        enemy = dict(type=18, x=753.3, r=0, object=True, hp=500, helmet=0, shield=0,
                     chilled=False, frozen=False)
        state = dict(enemies=[enemy],aimAge=110)
        shot = dict(target=1,x=696,pair=True,limit=696)
        self.assertEqual(evidence.stationary_targets(state,shot,True),{696})
        with self.assertRaisesRegex(ValueError,"aim bound"):
            evidence.stationary_targets(state, shot | dict(limit=720), True)
        self.assertEqual(evidence.stationary_targets(state, shot | dict(limit=764), False),{764})

    def test_vault_clamp_checks_the_exposed_tile_and_actual_pot(self):
        state = dict(plants=[dict(r=0,c=5,type=47)],aimAge=110,enemies=[
            dict(type=3,hp=500,helmet=0,shield=0,r=0,x=681,phase=12,frozen=False)])
        shot = dict(target=1,x=668,pair=True,vault=True,limit=764)
        self.assertEqual(evidence.stationary_targets(state,shot,True),{668})
        state["enemies"][0]["phase"] = 11
        with self.assertRaisesRegex(ValueError,"vault exposure"):
            evidence.stationary_targets(state,shot,True)
        state["plants"].append(dict(r=0,c=7,type=33))
        self.assertEqual(evidence.stationary_targets(state,shot,True),{668})

    def test_guard_shots_keep_the_forward_gun_in_range(self):
        state = dict(plants=[dict(r=1,c=5,type=47)], enemies=[
            dict(type=2, hp=270, helmet=134, shield=0, eat=False, r=1, x=574),
            dict(type=7, hp=270, helmet=1000, shield=0, eat=False, r=0, x=733)])
        shot = dict(target=1,x=668,guard=True)
        self.assertEqual(evidence.stationary_targets(state,shot,False), {668})
        state["plants"].clear()
        with self.assertRaisesRegex(ValueError, "forward threat"):
            evidence.stationary_targets(state,shot,False)

    def test_zero_displacement_comparison_respects_row_and_pair_bounds(self):
        enemy = dict(type=0, hp=270, x=600, r=2, helmet=0, shield=0)
        state = dict(enemies=[enemy, enemy | dict(r=4,type=32,x=779),
                             enemy | dict(type=24,x=590)])
        shot = dict(target=1,x=652)
        self.assertEqual(evidence.stationary_targets(state,shot,False), {664})
        self.assertEqual(evidence.stationary_targets(state,shot | dict(pair=True),False), {664,720})
        enemy["x"] = 799
        self.assertEqual(evidence.stationary_targets(state,shot | dict(pair=True),True), {764})
        with self.assertRaisesRegex(ValueError, "Invalid paired"):
            evidence.stationary_targets(state,shot | dict(pair=True,x=616),True)
        enemy["r"] = 4
        with self.assertRaisesRegex(ValueError, "without a target"):
            evidence.stationary_targets(state,shot,False)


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

    def test_lost_game_is_labeled_in_metadata_and_overlay(self):
        self.run.update(result="lost",target=50)
        run, events, flags = self.check_trace()
        footage.metadata(self.folder, run, events, flags)
        self.assertIn("失守", (self.folder/"chapters.ffmeta").read_text())
        self.assertIn("失守局", (self.folder/"score.ass").read_text())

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

    def test_opening_and_action_zero_must_share_the_observation_clock(self):
        action=dict(ms=19,t=15,seq=0,round=0,wave=0,sun=50,action=dict(kind="plant",type=1))
        for f in ["observations","inputs"]:
            (self.folder/(f+".ndjson")).write_text(json.dumps(action)+"\n")
        event=dict(kind="act",**action)
        opening=dict(kind="opening",ms=20,t=15)
        footage.check_event_times(self.folder,[opening,event])
        for a,b in [(opening|{"ms":21},event),(opening,event|{"seq":1}),
                    (opening|{"kind":"flag"},event),(opening,event|{"sun":75})]:
            with self.assertRaisesRegex(ValueError,"Non-monotone"):
                footage.check_event_times(self.folder,[a,b])

    def test_a_legacy_wave_and_action_must_share_the_exact_observation(self):
        req = dict(ms=999, t=417823, seq=22637, round=17, wave=9, sun=7265, sent=True,
                   action=dict(kind="plant",type=17,r=0,c=7))
        event = dict(kind="act", **req)
        wave = dict(kind="wave",ms=1000,t=417823,round=17,wave=9,sun=7265,flags=34)
        (self.folder/"inputs.ndjson").write_text(json.dumps(req)+"\n")
        (self.folder/"observations.ndjson").write_text(json.dumps(dict(req,flags=34))+"\n")
        footage.check_event_times(self.folder,[wave,event])
        for a,b in [(wave | {"ms":1001},event),(wave,event | {"seq":1}),
                    (wave | {"kind":"flag"},event),(wave | {"sun":7250},event),
                    (wave | {"flags":33},event),(wave,event | {"sent":False})]:
            with self.assertRaisesRegex(ValueError,"Non-monotone"):
                footage.check_event_times(self.folder,[a,b])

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
        result = review.moves(self.folder,{4:(80,3,680,740)})
        self.assertEqual(result[0]["staticX"],740)
        self.assertNotIn("staticX",result[1])
        for refs in [{}, {4:(81,3,680,740)}, {4:(80,2,680,740)}, {4:(80,3,680,800)},
                     {4:(80,3,680,740),5:(120,3,680,752)}]:
            with self.assertRaisesRegex(ValueError,"reference"):
                review.moves(self.folder,refs)
        acks.append(acks.pop() | {"ms": 115})
        with self.assertRaisesRegex(ValueError,"action clock"):
            index()
        acks.append(acks[0])
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            index()

    def test_held_card_in_legacy_recordings_is_rejected(self):
        event=dict(action=dict(kind="plant",type=33),sent=True)
        self.assertFalse(footage.confirmed_action(event,dict(ok=True,cursor=1)))
        self.assertFalse(footage.confirmed_action(event,None))
        self.assertTrue(footage.confirmed_action(event,dict(ok=True,cursor=0)))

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
