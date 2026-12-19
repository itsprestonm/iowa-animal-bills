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
  app.js              Shows a lock screen, decrypts data/tracker.enc.json in the browser after the password is entered, then renders cards and posts, tabs, filters, copy/mailto buttons
  .nojekyll           Tells GitHub Pages to serve files as-is
  data/
    tracker.enc.json  Encrypted bill and news data (AES-GCM 256-bit, key from PBKDF2-SHA-256, 600,000 iterations)
  scripts/
    monitor.py        legis.iowa.gov monitor (Python standard library + pdftotext)
    crypto_data.py    Encrypts or decrypts the tracker data (reads a passphrase file kept outside the repo)
    keywords.json     Configurable animal, wildlife, and hunting keyword list (include categories + exclude terms)
  state/
    snapshot_gaNN.json       Last run's data, used to detect changes
    snapshot_gaNN_prev.json  Snapshot from the run before that
  reviews/
    digest_YYYY-MM-DD_HHMM[_label].md   Review digest for owner review
    changes_YYYY-MM-DD_HHMM[_label].json Machine-readable change list
```

## Password protection

The site shows a generic "Protected Access" lock screen. The bill and news data is stored only in encrypted form (data/tracker.enc.json) and is decrypted in the visitor's browser after the correct password is entered (Web Crypto API, PBKDF2-SHA-256 with 600,000 iterations, AES-GCM 256-bit).

- "Remember in this browser" keeps the derived unlock key in that browser (localStorage); otherwise it is kept only for the browser session (sessionStorage). The Lock button in the header clears both and returns to the lock screen.
- The plaintext bills.json and news.json are kept in a private working folder outside the repo and are never committed.
- scripts/crypto_data.py reads the password from a passphrase file outside the repo (override with IOWA_BILLS_PASSPHRASE_FILE).

    python3 scripts/crypto_data.py decrypt   # encrypted file -> private plaintext copies
    # edit the private bills.json / news.json
    python3 scripts/crypto_data.py encrypt   # private plaintext copies -> data/tracker.enc.json
    python3 scripts/crypto_data.py status    # check the private copies match the encrypted file

Each encrypt uses a fresh random salt, so browsers that remembered an older key will simply ask for the password again.

## Preview locally

    cd /workspace/iowa-animal-bills
    python3 -m http.server 8000
    # open http://localhost:8000/ and enter the password

Open the site through a local web server (not as a file) so the browser can fetch and decrypt the data.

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

The monitor never edits the bill or news data and never publishes anything.

Notes:
- legis.iowa.gov RSS feeds send `Cache-Control: max-age=86400`, so cached copies could lag up to a day. Cross-check with the All Bills page and bill history when timing matters.
- Hearing times on legis.iowa.gov are Iowa local time, which is Central Time (CT). The digest and the site label them CT.

## Human-in-the-loop workflow

1. Run the monitor (manually or on a schedule during the 2027 session).
2. Read the newest digest in reviews/. It lists new pre-filed items, new animal-related bills, stage changes, new actions, new amendments, and new subcommittee meetings.
3. Draft the plain-language summary, the "How you can take action to help pass/stop this proposal" section for each stage, and "Here's what you could say (but use your own words)". A News & Updates post can be drafted the same way.
4. The owner reviews and confirms the stance (Support / Oppose / Watch) and wording.
5. Only after the owner's yes is the bill or post added or updated in the private bills.json or news.json, re-encrypted, and published.

## Publishing updates

1. Edit the private bills.json and/or news.json (only after the owner's yes), then run the encrypt command above.
2. Check that the site files never name the site owner:
   Search the site files (index.html, app.js, styles.css, README.md) and the private data files for the owner's first or last name. The search should return no matches.
3. Validate and publish:
   ```bash
   node --check app.js
   python3 scripts/crypto_data.py status
   git ls-files data/   # should list only data/tracker.enc.json
   git add -A
   git commit -m "Update tracker"
   git push origin main
   ```
4. GitHub Pages redeploys automatically, usually within a minute or two. The site is served from the repository's GitHub Pages address.

## Data format for a bill card (private bills.json)

Top level: `meta` (site title, session, session start, Find Your Legislator URL, pre-filed bills URL, last updated) and `bills` (array).

Each bill has: `id`, `example`, `number`, `chamber`, `title`, `official_url`, `summary`, `status`, `stage` (Pre-filed, Subcommittee, Committee, or Floor), `stance` (Support, Oppose, or Watch), `last_action`, and `actions.prefiled` (for pre-filed bills), `actions.subcommittee`, `actions.committee`, `actions.floor`. Each stage holds members or sponsors with emails, hearing info (`date_time_ct`), public comment info (subcommittee), and `talking_points`. Emails in square brackets are treated as placeholders, and the copy and email buttons stay disabled until real emails are added.

## Data format for a news post (private news.json)

Top level: `updated_ct` (for example "December 17, 2026 (CT)") and `posts` (array, newest first).

Each post has:
- `id`: short unique slug, used for links like `#news/<id>`
- `date_ct`: post date, for example "December 17, 2026" (shown with CT)
- `title`: post title
- `category`: for example "Session Update", "Hearing Alert", or "Explainer"
- `summary`: one or two plain-language sentences
- `body`: array of plain-language paragraphs
- `related_bill` (optional): a bill `number`, `id`, or pre-file ID from the bill data. The post shows a "View ... on the Bill Tracker" link that opens the Bill Tracker tab, clears filters, and scrolls to and highlights that bill card.
- `source` (optional): `{ "label": "...", "url": "..." }`, shown as a source link
