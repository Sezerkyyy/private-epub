import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from test_pipeline import Fake, ID, draft
from parallel_text import pair
from workflow import Job, fingerprint, suspicious
from engine import load


class Fixture(Fake):
    cfg = dict(Fake.cfg, analysis=False)

    def generate(self, prompt, limit, structured=False):
        self.stats["calls"] += 1
        if "摘取本段" in prompt:
            return {"terms": [dict(src="bell", zh="铃", alias="chime")]}
        if "逐句复核" in prompt:
            return dict(zh="钟声响了。无人动弹。最后一盏灯熄灭了。", doubt="语境待核")
        if "reference_only" in prompt and "chime" in prompt:
            return "钟响了。没人动。最后一盏灯灭了。"
        return super().generate(prompt, limit, structured)


class Controls(unittest.TestCase):
    def test_gaps(self):
        book, refs = pair({}, {"A":[["first","","last"]]}, {"A":[["","extra","end"]]})
        self.assertEqual(refs["missing"], [["A",1,1]])
        self.assertEqual(refs["extra"], [["A",1,2]])
        self.assertEqual(refs["blocks"]["C001P00002"]["reference"], "end")
        self.assertEqual(book["chapters"][0]["blocks"][1]["num"], "3")
        self.assertEqual(refs["source_id"], fingerprint(book))

    def test_review_and_cache(self):
        with TemporaryDirectory() as folder:
            for i in range(2):
                job = Job(draft("T01"), folder, Fixture(), "hybrid", {"bell":"钟"})
                job.aids = {"blocks":{ID:{"reference":"chime"}}}
                job.auto_terms = job.review = True
                job.execute()
                entry = load(Path(folder)/"term-index.json")["bell"]
                self.assertEqual(entry["zh"], "钟")
                self.assertEqual(entry["variants"], {"铃":ID})
                self.assertEqual(entry["aliases"], ["chime"])
                self.assertIn("模型存疑", str(job.record["warnings"]))
                if i:
                    self.assertEqual(job.engine.stats["calls"], 0)

    def test_copy(self):
        self.assertIn("疑似照抄", suspicious("This sentence was copied.", "【目标原文】This sentence was copied."))

    @unittest.skipUnless(sys.platform == "win32", "Windows controller")
    def test_pause(self):
        from task_control import control, busy
        with TemporaryDirectory() as folder, patch("task_control.show"):
            work = Path(folder)/"job"
            ctl = Path(folder)/"job.control"
            with self.assertRaises(InterruptedError), control(work,"demo",2) as checkpoint:
                self.assertTrue(busy(ctl/"worker.lock"))
                (ctl/"暂停.txt").touch()
                checkpoint(dict(completed=1,warnings=[]),"translating",ID)
            self.assertFalse(busy(ctl/"worker.lock"))
            self.assertEqual(load(ctl/"progress.json")["state"],"paused")
            with control(work,"demo",2):
                self.assertFalse((ctl/"暂停.txt").exists())
            self.assertEqual(load(ctl/"progress.json")["done"],2)
