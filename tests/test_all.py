import io, os, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import jobs, library

ANSWERS = ["Alex Example", "alex@example.com", "backend engineer, python developer, backend developer", "data analyst",
           "Springfield", "Freedonia", "y", "3", 'Python, FastAPI, SQL, "quoted"', "Kubernetes"]


def make_config():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "config.toml"
        with mock.patch.dict(os.environ, JOBS_CONFIG=str(path)), mock.patch("builtins.input", side_effect=ANSWERS), \
                redirect_stdout(io.StringIO()):
            jobs.init()
        return jobs.load_config(path)


CFG = make_config()
read = lambda n: jobs.parse_alert((ROOT / "tests/samples" / n).read_text(encoding="utf-8"))


class Jobs(unittest.TestCase):
    def test_init_writes_answers(self):
        self.assertEqual(CFG["profile"]["name"], "Alex Example")
        self.assertIn('"quoted"', CFG["description"]["skills"])

    def test_parse(self):
        a, r = read("alert.txt"), read("recommended.txt")
        self.assertEqual((a[0]["title"], a[0]["company"], a[0]["location"]),
                         ("Backend Engineer", "Acme Robotics", "Springfield District"))
        self.assertEqual(a[1]["title"], "Python Backend Engineer / API Developer")
        self.assertEqual([j["remote"] for j in r], [True, True, False])
        self.assertNotIn("SECRET", str(a + r))

    def test_scores(self):
        got = {j["company"]: jobs.score_job(j, CFG)[0] for j in read("alert.txt") + read("recommended.txt")}
        self.assertEqual(got, {"Acme Robotics": 100, "Globex Ltd": 20, "Initech": 55,
                               "Umbrella Software, Inc.": 65, "Hooli": 100, "Stark Tools": 20})

    def test_repeats(self):
        store = {}
        self.assertEqual(len(jobs.add_jobs(store, read("alert.txt"), CFG)), 3)
        self.assertEqual(jobs.add_jobs(store, read("alert.txt"), CFG), [])

    def test_whole_words(self):
        self.assertFalse(jobs.hit(["intern"], "Internal Tools Engineer"))
        self.assertTrue(jobs.hit(["ai engineer"], "AI Agent Engineer"))

    def test_description(self):
        r = jobs.score_description("Need 3-5 years of Python, FastAPI and Kubernetes. MySQLite a plus.", CFG)
        self.assertEqual((r["have"], r["gaps"], r["years"]), (["Python", "FastAPI"], ["Kubernetes"], 3))


class Library(unittest.TestCase):
    def test_store_and_rank(self):
        cv = lambda head, words: f"Alex Example\n{head}\n{words} ".encode() + b"filler " * 100
        with tempfile.TemporaryDirectory() as d, mock.patch.object(library, "LIB", Path(d)), \
                mock.patch.object(library, "read_text", lambda n, blob: blob.decode()):
            ix, who = {}, "Alex Example"
            self.assertTrue(library.store(ix, "cv.pdf", cv("Backend Engineer", "FastAPI PostgreSQL"), "A", "2026-01-01", who))
            self.assertFalse(library.store(ix, "cv.pdf", cv("Backend Engineer", "FastAPI  PostgreSQL"), "B", "2026-02-01", who))
            self.assertTrue(library.store(ix, "cv.pdf", cv("Data Analyst", "Tableau Excel"), "C", "", who))
            self.assertFalse(library.store(ix, "cv.pdf", b"Someone Else " * 100, person=who))
            self.assertEqual(ix[library.rank(ix, "Tableau dashboards")[0][1]]["headline"], "Data Analyst")
            self.assertEqual([v["roles"] for v in ix.values()], [["A", "B"], ["C"]])

    def test_role_from_subject(self):
        self.assertEqual(library.clean_role("Application: Python Developer (Remote) - Alex Example", "Alex Example"),
                         "Python Developer (Remote)")


if __name__ == "__main__":
    unittest.main()
