import unittest
from scripts.probe_district_groups_v2 import parse_groups, extract_sessions

class Tests(unittest.TestCase):
    def test_group_language_pairs(self):
        d={"x":[{"fmtGrpId":"1","language":"Tamil"},{"fmtGrpId":"2","language":"English"},{"fmtGrpId":"1","language":"Tamil"}]}
        self.assertEqual(parse_groups(d),[{"fmtGrpId":"1","language_labels":["Tamil"]},{"fmtGrpId":"2","language_labels":["English"]}])
    def test_session_language_is_not_inferred_from_tags(self):
        d={"pageData":{"sessions":[{"sid":"a","showTime":"2026-12-26T18:00","lang":"","tags":["english","3d"]}]}}
        x=extract_sessions(d)
        self.assertEqual(x[0]["lang"],"")
        self.assertEqual(x[0]["tags"],["english","3d"])

if __name__=="__main__": unittest.main()
