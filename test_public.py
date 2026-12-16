import unittest
from demo import SOURCE, LABELS, validated_facts
from meeting_boundaries import RATE, valid_phrase_partition
from minutes_preload import MODELS, preload_plan

class Checks(unittest.TestCase):
    def setUp(self):
        self.rows, self.notes = validated_facts(SOURCE, LABELS)

    def test_owner_and_deadline(self):
        self.assertEqual((self.rows[0]["owner"], self.rows[0]["deadline"]), ("小陈", "周五前"))

    def test_question_not_decision(self):
        self.assertEqual(self.rows[1]["kind"], "pending")

    def test_omitted_sentence(self):
        self.assertEqual(self.rows[2]["kind"], "unreviewed")
        self.assertIn("预算", self.rows[2]["quote"])

    def test_bad_id(self):
        self.assertFalse(validated_facts(SOURCE, [{"kind":"action","ids":[99]}])[0])

    def test_cross_speaker(self):
        self.assertFalse(validated_facts(SOURCE, [{"kind":"action","ids":[1,2]}])[0])

    def test_contiguous(self):
        self.assertTrue(valid_phrase_partition(8*RATE, [[0,4*RATE],[4*RATE,8*RATE]]))

    def test_missing_frame(self):
        self.assertFalse(valid_phrase_partition(8*RATE, [[0,4*RATE],[4*RATE+1,8*RATE]]))

    def test_overlap(self):
        self.assertFalse(valid_phrase_partition(8*RATE, [[0,4*RATE],[4*RATE-1,8*RATE]]))

    def test_low_memory(self):
        self.assertEqual(preload_plan(next(iter(MODELS)), [], 0.5), "low_memory")

    def test_ready_to_load(self):
        self.assertEqual(preload_plan(next(iter(MODELS)), [], 12), "load")

if __name__ == "__main__":
    unittest.main()
