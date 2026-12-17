# 2027 Iowa Animal Bill Action Tracker (Phase 1)

Static, $0 website plus a read-only legis.iowa.gov monitor for Preston Moore. Phase 1 is built locally only. Nothing has been pushed to GitHub or published.

## Folder structure

```
iowa-animal-bills/
  index.html          Tracker page (static, no build step)
  styles.css          Styles, mobile-friendly
  app.js              Loads data/bills.json, renders cards, filters, copy/mailto buttons
  .nojekyll           Tells GitHub Pages to serve files as-is
  data/
    bills.json        Bill cards shown on the site (currently 2 EXAMPLE bills)
  scripts/
    monitor.py        legis.iowa.gov monitor (Python standard library + pdftotext)
    keywords.json     Configurable animal keyword list (include categories + exclude terms)
  state/
    snapshot_gaNN.json       Last run's data, used to detect changes
    snapshot_gaNN_prev.json  Snapshot from the run before that
  reviews/
    digest_YYYY-MM-DD_HHMM[_label].md   Review digest for Preston
    changes_YYYY-MM-DD_HHMM[_label].json Machine-readable change list
```

## Preview locally

```bash
cd /workspace/iowa-animal-bills
python3 -m http.server 8000
# open http://localhost:8000/
```

Opening index.html directly from disk will not load data/bills.json in most browsers, so use the local server.

## Run the monitor

```bash
cd /workspace/iowa-animal-bills
python3 scripts/monitor.py                 # auto: GA 92 once GA 92 bills are live, otherwise GA 91 as reference
python3 scripts/monitor.py --ga 91         # force a General Assembly
python3 scripts/monitor.py --no-save       # dry run, does not update the snapshot
python3 scripts/monitor.py --max-bills 40  # cap bill history lookups
```

What it does:
1. Reads the pre-filed bills page (checks titles and bill text PDFs), All Bills, and the RSS feeds for newly filed bills, newly filed amendments, standing subcommittee meetings, and standing committee meetings.
2. Flags animal-related items using scripts/keywords.json.
3. For each flagged bill, reads the bill history (stage, last action, subcommittee members and meetings, committee referral, committee votes, floor votes, amendments) and looks up subcommittee members, meeting time and location, public comment page, committee leadership, and official @legis.iowa.gov emails.
4. Compares with the saved snapshot and writes a review digest in reviews/.

The monitor never edits data/bills.json and never publishes anything.

Notes:
- legis.iowa.gov RSS feeds send `Cache-Control: max-age=86400`, so cached copies could lag up to a day. Cross-check with the All Bills page and bill history when timing matters.
- Hearing times on legis.iowa.gov are Iowa local time, which is Central Time (CT). The digest labels them CT.

## Human-in-the-loop workflow

1. Run the monitor (manually or on a schedule).
2. Read the newest digest in reviews/. It lists new pre-filed items, new animal-related bills, stage changes, new actions, new amendments, and new subcommittee meetings.
3. Hawkeye drafts the plain-language summary, the "How you can take action to help pass/stop this proposal" section for each stage, and "Here's what you could say (but use your own words)".
4. Preston reviews and confirms the stance (Support / Oppose / Watch) and wording.
5. Only after Preston's yes is the bill added or updated in data/bills.json and published.

## Publish to GitHub Pages (later, only after Preston approves)

Preston picked free GitHub Pages on his own repo. The gh CLI is installed on the box but not logged in. Do not log in or push without Preston's approval.

1. Create a repository in Preston's GitHub account (for example `iowa-animal-bills`).
2. From this folder:
   ```bash
   git init
   git add .
   git commit -m "Phase 1: Iowa Animal Bill Action Tracker"
   git branch -M main
   git remote add origin https://github.com/<preston-account>/iowa-animal-bills.git
   git push -u origin main
   ```
3. On GitHub: Settings > Pages > Build and deployment > Source: "Deploy from a branch", Branch: `main`, Folder: `/ (root)`. Save.
4. The site will be at `https://<preston-account>.github.io/iowa-animal-bills/`.

Before publishing for real, replace the EXAMPLE bills in data/bills.json. The page has `<meta name="robots" content="noindex">` so search engines skip it while it shows example data. Remove that tag when Preston wants the site indexed.

## Data format for a bill card (data/bills.json)

Each bill has: `id`, `example`, `number`, `chamber`, `title`, `official_url`, `summary`, `status`, `stage` (Subcommittee, Committee, or Floor), `stance` (Support, Oppose, or Watch), `last_action`, and `actions.subcommittee`, `actions.committee`, `actions.floor`. Each stage holds members with emails, hearing info (`date_time_ct`), public comment info (subcommittee), and `talking_points`. Emails in square brackets are treated as placeholders, and the copy and email buttons stay disabled until real emails are added.
