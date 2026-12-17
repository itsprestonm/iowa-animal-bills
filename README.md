# 2027 Iowa Animal Bill Action Tracker

Live site: the GitHub Pages site for the `iowa-animal-bills` repository (path `/iowa-animal-bills/`).

Static, $0 website hosted on GitHub Pages from the `main` branch (root folder), plus a read-only legis.iowa.gov monitor. The site has two tabs:

- **Bill Tracker** (`#bills`, the default): plain-language bill cards for animal, wildlife, and hunting bills and study bills (HSB/SSB), each with a stance (Support / Oppose / Watch), a "How you can take action to help pass/stop this proposal" section by stage, and "Here's what you could say (but use your own words)" talking points.
- **News & Updates** (`#news`): short posts such as session updates, hearing alerts, and explainers. Direct link: add `#news` to the end of the live site address.

## Folder structure

```
iowa-animal-bills/
  index.html          Tracker page with Bill Tracker and News & Updates tabs (static, no build step)
  styles.css          Styles, mobile-friendly
  app.js              Loads data/bills.json and data/news.json, renders cards and posts, tabs, filters, copy/mailto buttons
  .nojekyll           Tells GitHub Pages to serve files as-is
  data/
    bills.json        Bill cards shown on the Bill Tracker tab (live 2027 data)
    news.json         News & Updates posts
  scripts/
    monitor.py        legis.iowa.gov monitor (Python standard library + pdftotext)
    keywords.json     Configurable animal, wildlife, and hunting keyword list (include categories + exclude terms)
  state/
    snapshot_gaNN.json       Last run's data, used to detect changes
    snapshot_gaNN_prev.json  Snapshot from the run before that
  reviews/
    digest_YYYY-MM-DD_HHMM[_label].md   Review digest for owner review
    changes_YYYY-MM-DD_HHMM[_label].json Machine-readable change list
```

## Preview locally

```bash
cd /workspace/iowa-animal-bills
python3 -m http.server 8000
# open http://localhost:8000/ and http://localhost:8000/#news
```

Opening index.html directly from disk will not load data/bills.json or data/news.json in most browsers, so use the local server.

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
2. Flags animal, wildlife, and hunting items, including study bills (HSB/SSB), using scripts/keywords.json.
3. For each flagged bill, reads the bill history (stage, last action, subcommittee members and meetings, committee referral, committee votes, floor votes, amendments) and looks up subcommittee members, meeting time and location, public comment page, committee leadership, and official @legis.iowa.gov emails.
4. Compares with the saved snapshot and writes a review digest in reviews/.

The monitor never edits data/bills.json or data/news.json and never publishes anything.

Notes:
- legis.iowa.gov RSS feeds send `Cache-Control: max-age=86400`, so cached copies could lag up to a day. Cross-check with the All Bills page and bill history when timing matters.
- Hearing times on legis.iowa.gov are Iowa local time, which is Central Time (CT). The digest and the site label them CT.

## Human-in-the-loop workflow

1. Run the monitor (manually or on a schedule during the 2027 session).
2. Read the newest digest in reviews/. It lists new pre-filed items, new animal-related bills, stage changes, new actions, new amendments, and new subcommittee meetings.
3. Draft the plain-language summary, the "How you can take action to help pass/stop this proposal" section for each stage, and "Here's what you could say (but use your own words)". A News & Updates post can be drafted the same way.
4. The owner reviews and confirms the stance (Support / Oppose / Watch) and wording.
5. Only after the owner's yes is the bill or post added or updated in data/bills.json or data/news.json and published.

## Publishing updates

1. Edit data/bills.json and/or data/news.json (only after the owner's yes).
2. Check that the site files never name the site owner:
   Search the site files (index.html, app.js, styles.css, data/bills.json, data/news.json, README.md) for the owner's first or last name. The search should return no matches.
3. Validate and publish:
   ```bash
   node --check app.js
   python3 -m json.tool data/bills.json > /dev/null && python3 -m json.tool data/news.json > /dev/null
   git add -A
   git commit -m "Update tracker"
   git push origin main
   ```
4. GitHub Pages redeploys automatically, usually within a minute or two. The site is served from the repository's GitHub Pages address.

## Data format for a bill card (data/bills.json)

Top level: `meta` (site title, session, session start, Find Your Legislator URL, pre-filed bills URL, last updated) and `bills` (array).

Each bill has: `id`, `example`, `number`, `chamber`, `title`, `official_url`, `summary`, `status`, `stage` (Pre-filed, Subcommittee, Committee, or Floor), `stance` (Support, Oppose, or Watch), `last_action`, and `actions.prefiled` (for pre-filed bills), `actions.subcommittee`, `actions.committee`, `actions.floor`. Each stage holds members or sponsors with emails, hearing info (`date_time_ct`), public comment info (subcommittee), and `talking_points`. Emails in square brackets are treated as placeholders, and the copy and email buttons stay disabled until real emails are added.

## Data format for a news post (data/news.json)

Top level: `updated_ct` (for example "December 17, 2026 (CT)") and `posts` (array, newest first).

Each post has:
- `id`: short unique slug, used for links like `#news/<id>`
- `date_ct`: post date, for example "December 17, 2026" (shown with CT)
- `title`: post title
- `category`: for example "Session Update", "Hearing Alert", or "Explainer"
- `summary`: one or two plain-language sentences
- `body`: array of plain-language paragraphs
- `related_bill` (optional): a bill `number`, `id`, or pre-file ID from data/bills.json. The post shows a "View ... on the Bill Tracker" link that opens the Bill Tracker tab, clears filters, and scrolls to and highlights that bill card.
- `source` (optional): `{ "label": "...", "url": "..." }`, shown as a source link
