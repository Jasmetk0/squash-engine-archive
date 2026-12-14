import unittest
from unittest.mock import patch
import sync_graph as sg


class Recheck(unittest.TestCase):
    def test_population_and_subtree_selection(self):
        for kind in ("issue","pr"):
            q=sg.roots_query(kind)
            self.assertEqual(q.count("{"),q.count("}"))
            self.assertNotIn("mutation",q)
        stamp="2026-03-29T11:41:36Z"
        rows=[["1","issue","1","0","0","OPEN",stamp,"0"]]
        item=dict(number=1,createdAt=stamp,updatedAt=stamp,state="OPEN",
                  userContentEdits={"totalCount":0},comments={"totalCount":0})
        pop={1:("issue",item),2:("issue",dict(item,number=2))}
        self.assertEqual(sg.impacted(rows,pop),{2:"issue"})
        self.assertEqual(sg.impacted(rows,pop,sg.census.timestamp(stamp)),{1:"issue",2:"issue"})
        item["comments"]["totalCount"]=1
        self.assertIn(1,sg.impacted(rows,pop))
        with self.assertRaises(ValueError):
            sg.impacted(rows,{})
