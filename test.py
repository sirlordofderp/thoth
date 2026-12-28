from rational import run,parse,verify
import unittest

class Replay(unittest.TestCase):
    def test_unique(self):
        self.assertEqual(run("1 1 | 3; 1 -1 | 1")[1]["particular"],["2","1"])
    def test_targets(self):
        for weights,expected in [("1 2","Invariant target = 3"),("1 0","Target varies")]:
            self.assertIn(expected,run("1 2 | 3; 2 4 | 6 target "+weights)[0][1])
    def test_inconsistent(self):
        self.assertEqual(run("1 | 1; 1 | 2")[0][0],"inconsistent")
    def test_fraction(self):
        self.assertEqual(run("3 | 1")[1]["particular"],["1/3"])
    def test_corrupt(self):
        c=run("3 | 1")[1]
        c["particular"]=["0"]
        with self.assertRaises(ValueError):
            verify(parse("3 | 1")[0],c,lambda:None)
    def test_bad_input(self):
        with self.assertRaises(ValueError):
            run("1/0 | 1")

if __name__=="__main__":
    unittest.main()
