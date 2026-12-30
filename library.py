#!/usr/bin/env python3
"""Your past CVs, without duplicates, so each new resume starts from the closest one.

  python library.py gmail            import every CV you have emailed (needs GMAIL_APP_PASSWORD)
  python library.py add FILE_OR_DIR  import PDF or DOCX files from your computer
  python library.py match ID         rank past CVs against a saved job description

needs: pip install pypdf python-docx
"""
import argparse, email, email.policy, getpass, hashlib, imaplib, io, json, math, os, re, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIB = Path(os.environ.get("JOBS_LIBRARY", ROOT / "library"))
DATA = Path(os.environ.get("JOBS_DATA", ROOT / "data"))
CV_NAME = re.compile(r"(cv|resume)", re.I)
STOP = set("a an and are as at be by for from in is it its of on or our that the their this to we will with you your "
           "have has who what how not all can more role work working team experience years job looking strong good".split())


def read_text(name, blob):
    if name.lower().endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(blob)).pages)
    from docx import Document
    return "\n".join(p.text for p in Document(io.BytesIO(blob)).paragraphs)


def owner():
    from jobs import load_config
    return load_config()["profile"]["name"]


def headline(text, name):
    """The line under the name, such as 'Backend Engineer | Python & Cloud'."""
    for line in [l.strip() for l in text.splitlines() if l.strip()][:6]:
        line = re.split(r"\s*(?:Mobile|Email|Phone)\s*:", line)[0].strip()
        if line and name.lower() not in line.lower() and not re.search(r"@|https?:|\.com|\d{6}", line):
            return line
    return "CV"


def load():
    f = LIB / "index.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def store(index, name, blob, role="", date="", person=None):
    """Add one CV. Returns True when its text is new; otherwise only the role is recorded."""
    text = re.sub(r"[ \t]+", " ", read_text(name, blob)).strip()
    person = person or owner()
    if person.lower() not in text.lower() or len(text) < 500:
        return False                            # someone else's CV, or a scan without text
    key = hashlib.sha256(re.sub(r"\W+", "", text).lower().encode()).hexdigest()[:10]
    new = key not in index
    if new:
        slug = re.sub(r"[^a-z0-9]+", "-", headline(text, person).lower()).strip("-")[:50]
        LIB.mkdir(parents=True, exist_ok=True)
        file = f"{slug}-{key[:4]}.txt"
        (LIB / file).write_text(text + "\n", encoding="utf-8")
        index[key] = {"file": file, "headline": headline(text, person), "roles": [], "last_used": ""}
    item = index[key]
    if role and role not in item["roles"]:
        item["roles"].append(role)
    item["last_used"] = max(item["last_used"], date)
    return new


def save(index):
    LIB.mkdir(parents=True, exist_ok=True)
    (LIB / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def clean_role(subject, person):
    s = re.sub(r"^(re|fwd?):\s*", "", str(subject or ""), flags=re.I)
    s = re.sub(r"(application( for)?|resume|interest in|position|opportunity)\b[:\s–-]*", "", s, flags=re.I)
    parts = [p.strip() for p in re.split(r"\s*[|–]\s*|\s+-\s+", s)]
    return next((p for p in parts if p and person.lower() not in p.lower() and "joiner" not in p.lower()), "")[:80]


def from_gmail(index):
    from jobs import load_config
    cfg = load_config()
    password = os.environ.get("GMAIL_APP_PASSWORD") or getpass.getpass("Gmail app password: ")
    seen = added = 0
    with imaplib.IMAP4_SSL("imap.gmail.com") as box:
        box.login(cfg["gmail"]["address"], password.replace(" ", ""))
        sent = next(re.search(rb'"([^"]+)"$', f)[1].decode() for f in box.list()[1] if b"\\Sent" in f)
        box.select(f'"{sent}"', readonly=True)
        _, found = box.search(None, "X-GM-RAW", '"has:attachment {filename:cv filename:resume}"')
        for num in found[0].split():
            _, parts = box.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(parts[0][1], policy=email.policy.default)
            sent_on = msg["date"].datetime.date().isoformat() if msg["date"] and msg["date"].datetime else ""
            for part in msg.iter_attachments():
                name = part.get_filename() or ""
                if CV_NAME.search(name) and name.lower().endswith((".pdf", ".docx")):
                    seen += 1
                    try:
                        added += store(index, name, part.get_content(), clean_role(msg["subject"], cfg["profile"]["name"]), sent_on)
                    except Exception as e:      # one damaged file must not stop the import
                        print(f"Skipped {name} from {sent_on}: {e}")
    return seen, added


def words(text):
    return [w for w in re.findall(r"[a-z][a-z0-9+#.]*[a-z0-9+#]", text.lower()) if w not in STOP]


def rank(index, jd):
    """TF-IDF similarity between the job description and each past CV."""
    docs = {k: Counter(words((LIB / v["file"]).read_text(encoding="utf-8") + " " + " ".join(v["roles"])))
            for k, v in index.items()}
    want = Counter(words(jd))
    df = Counter(w for d in docs.values() for w in d)
    idf = lambda w: math.log((1 + len(docs)) / (1 + df[w])) + 0.1
    vec = lambda c: {w: (1 + math.log(n)) * idf(w) for w, n in c.items() if df[w]}
    norm = lambda v: math.sqrt(sum(x * x for x in v.values())) or 1
    q, out = vec(want), []
    for k, d in docs.items():
        v = vec(d)
        out.append((sum(q[w] * v.get(w, 0) for w in q) / (norm(q) * norm(v)), k))
    return sorted(out, reverse=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gmail")
    a = sub.add_parser("add")
    a.add_argument("paths", nargs="+")
    a.add_argument("--role", default="")
    m = sub.add_parser("match")
    m.add_argument("id")
    args = ap.parse_args()
    index = load()

    if args.cmd == "match":
        jd = DATA / args.id / "jd.txt"
        if not jd.exists():
            sys.exit(f"No description saved. Run: python jobs.py jd {args.id}")
        if not index:
            sys.exit("The library is empty.")
        for score, key in rank(index, jd.read_text(encoding="utf-8"))[:3]:
            v = index[key]
            print(f"{score:.2f}  library/{v['file']}\n      {v['headline']}\n      sent for: {'; '.join(v['roles'][:4]) or '-'}")
        return
    if args.cmd == "gmail":
        try:
            seen, added = from_gmail(index)
        except (imaplib.IMAP4.error, OSError) as e:
            sys.exit(f"Could not read sent mail: {e}")
    else:
        files = [f for p in map(Path, args.paths) for f in (sorted(p.rglob("*")) if p.is_dir() else [p])
                 if f.suffix.lower() in (".pdf", ".docx") and (not p.is_dir() or CV_NAME.search(f.name))]
        seen, added = len(files), 0
        for f in files:
            try:
                added += store(index, f.name, f.read_bytes(), args.role)
            except Exception as e:
                print(f"Skipped {f.name}: {e}")
    save(index)
    print(f"{seen} CVs read, {added} new, {len(index)} distinct in the library")


if __name__ == "__main__":
    main()
