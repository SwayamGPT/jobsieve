# jobsieve

Turn LinkedIn job-alert emails into a short, scored list, then tailor a resume for the jobs worth applying to.

- **No scraping and no API key.** It reads the alert emails LinkedIn already sends you. Scoring is plain keyword rules in Python.
- **AI only where it helps.** A [Claude Code](https://claude.com/claude-code) skill judges a shortlisted job and writes a resume from your own past CVs.
- **You stay in control.** Nothing is ever submitted for you.

```
 Gmail alerts ──> score and remove repeats ──> shortlist ──> paste description ──> /tailor ──> you apply
                  (jobs.py, no AI)                           (skills, gaps, years)  (DOCX, PDF)
```

## Set up

You need Python 3.11 or newer. Claude Code is needed only for `/tailor`. A PDF copy is made when LibreOffice is installed.

```
pip install python-docx pypdf
python jobs.py init
```

`init` asks for your name, target titles, cities and skills, and writes `config.toml`.

1. **Gmail:** turn on 2-Step Verification, create an [app password](https://myaccount.google.com/apppasswords), and set it as the environment variable `GMAIL_APP_PASSWORD`. Without it, the script asks each time. The mailbox is opened read-only.
2. **LinkedIn:** set your job alerts to daily email. Each email shows only the top few matches, so several narrow alerts work better than one broad one.
3. **Your CV:** write it in `base/` using the layout of `base/example.md`. To reuse past CVs, run `python library.py gmail` (everything you have emailed) or `python library.py add FOLDER`.

## Use

| Command | What it does |
|---|---|
| `python jobs.py fetch` | Read the last 24 hours of alerts and print the shortlist |
| `python jobs.py jd ID` | Paste a job description; see skill match, gaps and years asked |
| `/tailor ID` (in Claude Code) | Get a verdict and a tailored resume |
| `python jobs.py applied ID` / `skip ID` | Take a job off the list |
| `python library.py match ID` | See which past CV is closest |

To fetch every morning on Mac or Linux, add a cron line such as `30 9 * * * cd /path/to/jobsieve && python3 jobs.py fetch`, with `GMAIL_APP_PASSWORD` set in the crontab. On Windows use Task Scheduler.

## How scoring works

A job starts with points for its title, then gains or loses points for location, and loses points for words such as "senior" or "intern". Every score is printed with its reasons, for example `title +60, your city +40`. All of it is in `config.toml`. How resumes are written is in `rules.md`.

## Privacy

`config.toml`, `data/`, `library/` and your files in `base/` are git-ignored, so your details are not committed. LinkedIn's email links contain personal login tokens; only the job number is kept. When you use `/tailor`, Claude Code reads your CV and the job description.

## Limits

- Alert emails contain no job description, so you paste it for the jobs you like.
- If LinkedIn changes its email layout, the parser needs an update. The script says so when it finds no jobs.

## Tests

`python -m unittest discover tests`

Not affiliated with LinkedIn, Google or Anthropic.

## License

Copyright (c) Swayam Gupta. Source-available and free to use for any purpose. You may change your own copy and send pull requests, but you may not copy the code into another project or use it to build a clone. See [LICENSE](LICENSE) for the full terms.
