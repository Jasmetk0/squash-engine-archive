from unittest import TestCase
import repair_discussions as repair

class Repair(TestCase):
    def test_saturated_page_or_missing_edits_only(self):
        rows=[["1","pr","1","0","0","OPEN","-", "0"],
              ["2","issue","2","0","0","OPEN","-","2"],
              ["3","issue","3","0","0","CLOSED","-","0"]]
        for j in range(3):
            rows.append(["1","thread",str(j+4),"1","0","RESOLVED","-","0"])
        self.assertEqual(repair.incomplete(rows),{1,2})
        for kind in ("pr","issue"):
            q=repair.root_query(kind)
            self.assertTrue(q.startswith("query "))
            self.assertEqual(q.count("{"),q.count("}"))
            self.assertNotIn("mutation",q)

    def test_replacing_deleted_branch_changes_ordinals(self):
        old=[["1","pr","1","0","0","OPEN","-", "0"],
             ["2","pr","2","0","0","OPEN","-","0"]]
        new=[old[0],["1","review","2","1","88","APPROVED","-","0"]]
        data=repair.combine(old,{1},new)
        self.assertEqual(data[-1].split("\t")[3],"2")
        self.assertEqual(len(data),3)
