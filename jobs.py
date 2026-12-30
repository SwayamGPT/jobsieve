#!/usr/bin/env python3
"""Shortlist LinkedIn jobs from Gmail job-alert emails. Standard library only, no AI, no scraping.

  python jobs.py init                answer a few questions to create config.toml
  python jobs.py fetch               read the last 24 hours of alerts and print a shortlist
  python jobs.py fetch --file X.txt  read a saved alert email instead of Gmail
  python jobs.py list                show the open shortlist again
  python jobs.py jd ID               paste the job description, get a match score
  python jobs.py applied ID          mark as applied      (skip ID: hide it)
"""
import argparse, email, email.policy, getpass, imaplib, json, os, re, sys, tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("JOBS_DATA", ROOT / "data"))
JOB_LINE = re.compile(r"^View job:\s*https?://\S*?/jobs/view/(\d+)", re.I)


def load_config(path=None):
    path = Path(path or os.environ.get("JOBS_CONFIG", ROOT / "config.toml"))
    if not path.exists():
        sys.exit("No config.toml yet. Run: python jobs.py init")
    return tomllib.loads(path.read_text(encoding="utf-8"))


def tokens(text):
    return set(re.findall(r"[^\W_]+(?:[+#]+)?", text.lower()))


def hit(phrases, text):
    """True when every word of any phrase is in the text: 'ai engineer' matches 'AI Agent Engineer'."""
    have = tokens(text)
    return any(tokens(p) <= have for p in phrases if tokens(p))


# ---------- setup ----------

def ask(question, default=""):
    return input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default


def ask_list(question, default=""):
    return [x.strip() for x in ask(question + " (comma separated)", default).split(",") if x.strip()]


def init():
    target = Path(os.environ.get("JOBS_CONFIG", ROOT / "config.toml"))
    if target.exists() and ask("config.toml exists. Replace it? (y/n)", "n").lower() != "y":
        return print("Nothing changed.")
    answers = {
        "NAME": ask("Your full name, as on your CV"),
        "EMAIL": ask("Gmail address that gets your LinkedIn job alerts"),
        "BEST": ask_list("Job titles you want most", "software engineer"),
        "GOOD": ask_list("Related titles you would also take"),
        "CITIES": ask_list("Cities you can work in"),
        "COUNTRY": ask("Your country"),
        "REMOTE": ask("Include remote jobs? (y/n)", "y").lower().startswith("y"),
        "YEARS": int(re.sub(r"\D", "", ask("Highest years-of-experience requirement you would apply to", "3")) or 3),
        "SKILLS": ask_list("Skills on your CV"),
        "GAPS": ask_list("Common skills in your field that you do not have"),
    }
    text = (ROOT / "config.template.toml").read_text(encoding="utf-8")
    for key, value in answers.items():
        text = text.replace("{{" + key + "}}", json.dumps(value, ensure_ascii=False))
    tomllib.loads(text)                         # never write a broken file
    target.write_text(text, encoding="utf-8")
    print(f"Saved {target.name}. Next: put your CV in base/ (see base/example.md), then python jobs.py fetch")


# ---------- reading emails ----------

def parse_alert(body):
    """Return the jobs in one LinkedIn email. Keeps only the job number, never the tracking tokens."""
    jobs, block, section = [], [], ""
    for raw in body.splitlines():
        line = raw.strip()
        m = JOB_LINE.match(line)
        if m:
            lines = [l for l in block if not re.match(r"hi .{1,40},$", l, re.I)
                     and "This is based on your alert" not in l]
            if len(lines) >= 3:
                title, company, location = lines[:3]
                jobs.append({"id": m[1], "title": title.lstrip(": ").strip(), "company": company,
                             "location": location, "remote": "remote" in f"{section} {title} {location}".lower(),
                             "url": f"https://www.linkedin.com/jobs/view/{m[1]}/"})
            block = []
        elif re.match(r"https?://", line):      # a bare link follows a section heading
            section, block = (block[-1] if block else ""), []
        elif re.match(r"-{10,}$", line) or re.search(r":\s*https?://", line):
            block = []
        elif line:
            block.append(line)
    return jobs


def fetch_gmail(cfg, days):
    password = os.environ.get("GMAIL_APP_PASSWORD") or getpass.getpass("Gmail app password: ")
    query = "from:(%s) newer_than:%dd" % (" OR ".join(cfg["gmail"]["senders"]), days)
    bodies = []
    with imaplib.IMAP4_SSL("imap.gmail.com") as box:
        box.login(cfg["gmail"]["address"], password.replace(" ", ""))
        box.select("INBOX", readonly=True)      # never marks mail as read
        _, found = box.search(None, "X-GM-RAW", f'"{query}"')
        for num in found[0].split():
            _, parts = box.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(parts[0][1], policy=email.policy.default)
            part = msg.get_body(preferencelist=("plain",))
            if part:
                bodies.append(part.get_content())
    return bodies


# ---------- scoring ----------

def score_job(job, cfg):
    title, why = job["title"], []
    points = max((g["points"] for g in cfg["title"] if hit(g["phrases"], title)), default=0)
    why.append(f"title {points:+d}")
    loc = cfg["location"]
    if hit(loc["cities"], job["location"]):
        place, label = loc["city_points"], "your city"
    elif job["remote"] and loc["remote"]:
        place, label = loc["remote_points"], "remote"
    elif loc["remote"] and job["location"].strip().lower() == loc["country"].strip().lower():
        place, label = loc["country_only_points"], "check if remote"
    else:
        place, label = loc["elsewhere_points"], "other city"
    points += place
    why.append(f"{label} {place:+d}")
    for p in cfg["penalty"]:
        if hit(p["phrases"], title):
            points += p["points"]
            why.append(f"{p['reason']} {p['points']:+d}")
    return max(0, min(100, points)), ", ".join(why)


def score_description(text, cfg):
    d = cfg["description"]
    def present(word):
        return re.search(r"(?<![A-Za-z0-9])" + re.escape(word) + r"(?![A-Za-z0-9])", text, re.I)
    have = [s for s in d["skills"] if present(s)]
    gaps = [s for s in d["gaps"] if present(s)]
    years = [int(y) for y in re.findall(
        r"(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b", text, re.I)]
    total = len(have) + len(gaps)
    return {"match": round(100 * len(have) / total) if total else None,
            "have": have, "gaps": gaps, "years": max(years, default=None)}


# ---------- storage and output ----------

def load_jobs():
    f = DATA / "jobs.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save_jobs(jobs):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / "jobs.json.tmp"
    tmp.write_text(json.dumps(jobs, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(DATA / "jobs.json")


def add_jobs(store, found, cfg):
    """Add unseen jobs. The same role reposted under a new number counts as seen."""
    known = {(j["title"].lower(), j["company"].lower(), j["location"].lower()) for j in store.values()}
    new = []
    for job in found:
        key = (job["title"].lower(), job["company"].lower(), job["location"].lower())
        if job["id"] in store or key in known:
            continue
        known.add(key)
        job["score"], job["why"] = score_job(job, cfg)
        job["found"], job["status"] = datetime.now(timezone.utc).date().isoformat(), "open"
        store[job["id"]] = job
        new.append(job)
    return new


def show(jobs, cfg):
    keep = sorted((j for j in jobs if j["status"] == "open" and j["score"] >= cfg["shortlist"]["min_score"]),
                  key=lambda j: -j["score"])
    lines = ["# Shortlist", ""]
    for j in keep:
        lines += [f"- **{j['score']}** [{j['title']}]({j['url']}), {j['company']}, {j['location']}",
                  f"  - ID `{j['id']}` | {j['why']}"]
        print(f"{j['score']:>3}  {j['title']} | {j['company']} | {j['location']}\n"
              f"     {j['url']}\n     {j['why']}")
    if not keep:
        lines.append("Nothing above the minimum score.")
        print("Nothing above the minimum score.")
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "shortlist.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return keep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    f = sub.add_parser("fetch")
    f.add_argument("--file", nargs="+")
    f.add_argument("--days", type=int, default=1)
    sub.add_parser("list")
    for name in ("jd", "applied", "skip"):
        p = sub.add_parser(name)
        p.add_argument("id")
        if name == "jd":
            p.add_argument("--file")
    a = ap.parse_args()
    if a.cmd == "init":
        return init()
    cfg, store = load_config(), load_jobs()

    if a.cmd == "fetch":
        try:
            bodies = [Path(x).read_text(encoding="utf-8") for x in a.file] if a.file else fetch_gmail(cfg, a.days)
        except (imaplib.IMAP4.error, OSError) as e:
            sys.exit(f"Could not read the alerts: {e}")
        found = [j for b in bodies for j in parse_alert(b)]
        if bodies and not found:
            sys.exit("Read the emails but found no jobs. LinkedIn may have changed its email layout.")
        new = add_jobs(store, found, cfg)
        save_jobs(store)
        print(f"{len(bodies)} emails, {len(found)} listings, {len(new)} new\n")
        show(new, cfg)
    elif a.cmd == "list":
        show(store.values(), cfg)
    else:
        if a.id not in store:
            sys.exit(f"No job with ID {a.id}. Run: python jobs.py list")
        if a.cmd != "jd":
            store[a.id]["status"] = "applied" if a.cmd == "applied" else "skipped"
            save_jobs(store)
            print(f"{store[a.id]['title']}: {store[a.id]['status']}")
            return
        if not a.file:
            print("Paste the job description, then press Ctrl+D (Windows: Ctrl+Z, Enter):")
        text = Path(a.file).read_text(encoding="utf-8") if a.file else sys.stdin.read()
        if not text.strip():
            sys.exit("Empty description, nothing saved.")
        folder = DATA / a.id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "jd.txt").write_text(text, encoding="utf-8")
        r = score_description(text, cfg)
        store[a.id]["description"] = r
        save_jobs(store)
        print(f"\nSkill match: {'no known skills found' if r['match'] is None else str(r['match']) + '%'}")
        print("Have:   ", ", ".join(r["have"]) or "-")
        print("Missing:", ", ".join(r["gaps"]) or "-")
        if r["years"] and r["years"] > cfg["description"]["years_ok"]:
            print(f"Note: the post mentions {r['years']} years of experience.")
        print(f"\nNext, in Claude Code: /tailor {a.id}")


if __name__ == "__main__":
    main()
