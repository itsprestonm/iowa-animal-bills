#!/usr/bin/env python3
"""
Iowa animal bill monitor for the 2027 Iowa Animal Bill Action Tracker.

Read-only against legis.iowa.gov. It never edits the private bills.json and never publishes.
Each run:
  1. Pulls pre-filed bills, all bills, the newly filed bills / amendments / subcommittee
     meeting RSS feeds, legislator directories (emails), and committee lists.
  2. Flags animal-related items with scripts/keywords.json.
  3. For each flagged bill, reads the bill history and finds subcommittee members,
     meeting times, committee, committee votes, floor votes, and amendments.
  4. Compares with the previous snapshot in state/ and writes a review digest to reviews/.

Usage:
  python3 scripts/monitor.py                 # auto GA: 92 if live, else 91 as reference
  python3 scripts/monitor.py --ga 91         # force a General Assembly
  python3 scripts/monitor.py --no-save       # do not update the snapshot (dry run)
  python3 scripts/monitor.py --max-bills 40  # cap bill-history lookups
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

BASE = "https://www.legis.iowa.gov"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Plaintext bill data is kept outside the repo because the published site is encrypted.
PRIVATE_DATA = os.environ.get(
    "IOWA_BILLS_PRIVATE_DIR",
    os.path.join(os.path.dirname(ROOT), ".private", os.path.basename(ROOT), "data"),
)
BILLS = os.path.join(PRIVATE_DATA, "bills.json")


def load_published_bills():
    """Read the private plaintext bills.json (outside the repo), if present."""
    try:
        with open(BILLS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
CT = ZoneInfo("America/Chicago")
UA = "IowaAnimalBillMonitor/0.1 (read-only tracker; contact site owner)"
DELAY = 0.6  # polite pause between requests, seconds

URLS = {
    "prefiled": BASE + "/legislation/billTracking/prefiledBills",
    "allbills": BASE + "/legislation/findLegislation/allbills?ga={ga}",
    "rss_bills": BASE + "/subscribe/rss/feeds/IowaBills.xml",
    "rss_amendments": BASE + "/subscribe/rss/feeds/Amendments.xml",
    "rss_subcomm": BASE + "/subscribe/rss/feeds/StandingSubCommMtgs.xml",
    "rss_comm": BASE + "/subscribe/rss/feeds/StandingCommMtgs.xml",
    "history": BASE + "/legislation/billTracking/billHistory?billName={bill}&ga={ga}",
    "billbook": BASE + "/legislation/BillBook?ga={ga}&ba={bill}",
    "house": BASE + "/legislators/house?ga={ga}",
    "senate": BASE + "/legislators/senate?ga={ga}",
    "committees": BASE + "/committees",
    "committee": BASE + "/committees/committee?ga={ga}&groupID={gid}",
    "sub_assign": BASE + "/committees/subCommitteeAssignments?groupID={gid}&ga={ga}",
    "sub_meeting": BASE + "/committees/meetings/subCommMeeting?meetingID={mid}",
    "comments": BASE + "/committees/meetingPublicComment?meetingID={mid}&action=viewCommitteePublicComments",
    "find_legislator": BASE + "/legislators/find",
}

_last_request = [0.0]


def fetch(url, binary=False, retries=2):
    wait = DELAY - (time.time() - _last_request[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    last_err = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                status = r.status
            _last_request[0] = time.time()
            return status, (body if binary else body.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            _last_request[0] = time.time()
            return e.code, ""
        except Exception as e:  # network hiccup
            last_err = e
            time.sleep(2 * (attempt + 1))
    _last_request[0] = time.time()
    raise RuntimeError(f"fetch failed {url}: {last_err}")


def text_of(fragment):
    fragment = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", fragment)
    t = re.sub(r"<[^>]+>", " ", fragment)
    return html.unescape(re.sub(r"\s+", " ", t)).strip()


def norm_bill(s):
    return re.sub(r"\s+", "", s or "").upper()


def pretty_bill(s):
    m = re.match(r"([A-Z]+)\s*(\d+)", norm_bill(s))
    return f"{m.group(1)} {m.group(2)}" if m else (s or "")


# ---------------------------------------------------------------- GA detection
def detect_ga(requested):
    """Decide which GA to monitor.
    The pre-filed bills page switches to GA 92 before the session, but bill listings,
    RSS feeds, and directories keep serving GA 91 until GA 92 bills exist. So GA 92 counts
    as live for bill monitoring only when bill links carry ga=92."""
    notes = []
    status, pf = fetch(URLS["prefiled"])
    pf_page = pf if status == 200 else ""
    if pf_page:
        sel = re.search(r'<li class="selected[^"]*"[^>]*data-ga="(\d+)"[^>]*data-session="(\d+)"[^>]*data-year="(\d+)"', pf_page)
        if sel:
            notes.append(f"Pre-filed bills page default: GA {sel.group(1)} session {sel.group(2)} ({sel.group(3)}).")
    status, rss = fetch(URLS["rss_bills"])
    rss_gas = sorted({int(g) for g in re.findall(r"BillBook\?ga=(\d+)", rss)}) if status == 200 else []
    status2, ab = fetch(URLS["allbills"].format(ga=92))
    ab_gas = sorted({int(g) for g in re.findall(r"BillBook\?ga=(\d+)", ab)}) if status2 == 200 else []
    notes.append(f"Newly Filed Bills RSS references GA: {rss_gas or 'none'}. All Bills with ga=92 serves GA: {ab_gas or 'none'}.")
    live92 = 92 in rss_gas or 92 in ab_gas
    if requested != "auto":
        ga = int(requested)
    else:
        ga = 92 if live92 else 91
    if not live92:
        notes.append("GA 92 numbered bill listings are not live yet (legis.iowa.gov serves GA 91 content for ga=92 bill pages).")
    if ga == 91:
        notes.append("Monitoring GA 91 as the structural reference.")
    return ga, live92, notes, pf_page


# ---------------------------------------------------------------- keywords
def load_keywords(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def term_regex(term):
    t = term.lower().strip()
    # prefix match for stems like 'veterinar'
    if t in ("veterinar",):
        return re.compile(r"\bveterinar\w*", re.I)
    return re.compile(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", re.I)


def classify(text, kw):
    hits = {}
    for cat, terms in kw["categories"].items():
        found = [t for t in terms if term_regex(t).search(text or "")]
        if found:
            hits[cat] = found
    if not hits:
        return None
    excluded = [t for t in kw.get("exclude", []) if term_regex(t).search(text or "")]
    strong = any(c in kw.get("strong_categories", []) for c in hits)
    if excluded and not strong:
        return {"categories": sorted(hits), "terms": sorted({t for v in hits.values() for t in v}),
                "excluded_by": excluded, "candidate": False}
    return {"categories": sorted(hits), "terms": sorted({t for v in hits.values() for t in v}),
            "excluded_by": excluded, "candidate": True}


# ---------------------------------------------------------------- parsers
def parse_prefiled(page):
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        cells = [text_of(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) < 2 or not re.match(r"\d\d/\d\d/\d{4}", cells[0]):
            continue
        links = re.findall(r'href="([^"]+)"', tr)
        doc = next((BASE + l for l in links if "/docs/publications/BP/" in l), "")
        bg = next((BASE + l for l in links if "/docs/publications/bgs/" in l), "")
        m = re.search(r"\(([0-9A-Z]+)\)", cells[1])
        out.append({"date": cells[0], "title": cells[1], "lsb": m.group(1) if m else "",
                    "doc_url": doc, "background_url": bg})
    return out


def parse_allbills(page):
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        m = re.search(r'BillBook\?ga=(\d+)&(?:amp;)?ba=([^"&]+)"', tr)
        if not m:
            continue
        cells = [text_of(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]
        bill = urllib.parse.unquote_plus(m.group(2))
        desc = cells[2] if len(cells) > 2 else ""
        out.append({"bill": pretty_bill(bill), "ga": int(m.group(1)), "description": desc,
                    "sponsor": cells[-1] if len(cells) > 3 else "",
                    "url": URLS["billbook"].format(ga=m.group(1), bill=urllib.parse.quote(pretty_bill(bill)))})
    # de-duplicate
    seen, dedup = set(), []
    for b in out:
        if b["bill"] not in seen:
            seen.add(b["bill"])
            dedup.append(b)
    return dedup


def parse_rss(xml_text):
    items = []
    if not xml_text.strip():
        return items
    root = ET.fromstring(xml_text.encode("utf-8"))
    for it in root.iter("item"):
        d = {child.tag: (child.text or "") for child in it}
        items.append(d)
    return items


def rss_pubdate(s):
    try:
        return dt.datetime.strptime(s.strip(), "%a, %d %b %Y %H:%M:%S")
    except Exception:
        return None


def parse_legislators(page, chamber):
    out = {}
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        pid = re.search(r'personID=(\d+)', tr)
        email = re.search(r'mailto:([\w.\-]+@legis\.iowa\.gov)', tr, re.I)
        cells = [text_of(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]
        if not pid or len(cells) < 4:
            continue
        if re.search(r"\(\d\d/\d\d/\d{4}\s*-\s*\d\d/\d\d/\d{4}\)", cells[1]):
            continue  # former member listed with service dates
        out[pid.group(1)] = {"personID": pid.group(1), "chamber": chamber, "name": cells[1],
                             "district": cells[2], "party": cells[3],
                             "email": email.group(1).lower() if email else ""}
    return out


def selected_ga(page):
    m = re.search(r"General Assembly:\s*(\d+)", text_of(page))
    return int(m.group(1)) if m else None


def parse_committees_index(page, ga):
    out = []
    for m in re.finditer(r'href="/committees/committee\?ga=(\d+)&(?:amp;)?groupID=(\d+)"[^>]*aria-label="([^"]+)"', page):
        if int(m.group(1)) == ga:
            out.append({"groupID": m.group(2), "name": html.unescape(m.group(3))})
    # chamber from page headings order is unreliable; look it up from committee page when needed
    seen, dedup = set(), []
    for c in out:
        if c["groupID"] not in seen:
            seen.add(c["groupID"])
            dedup.append(c)
    return dedup


def parse_committee_page(page):
    t = text_of(page)
    chamber = "Senate" if re.search(r"\(S\)\s*General Assembly", t) else ("House" if re.search(r"\(H\)\s*General Assembly", t) else "")
    members = []
    for li in re.findall(r'(?is)<li[^>]*>\s*(<b>)?\s*<a href="/legislators/legislator\?ga=\d+&(?:amp;)?personID=(\d+)"[^>]*>(.*?)</a>(.*?)</li>', page):
        rest = text_of(li[3])
        role = ""
        for r in ("Chair", "Vice Chair", "Ranking Member"):
            if re.search(r",\s*" + r + r"\b", rest):
                role = r
        pd = re.match(r"\(([^)]*)\)", rest)
        members.append({"personID": li[1], "name": text_of(li[2]), "party_district": pd.group(1) if pd else "", "role": role or "Member"})
    return chamber, members


def parse_sub_assignments(page, gid):
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        bm = re.search(r'BillBook\?ba=([^"&]+)&(?:amp;)?ga=(\d+)', tr)
        if not bm:
            continue
        bill = pretty_bill(urllib.parse.unquote_plus(bm.group(1)))
        mid = re.search(r"subCommMeeting\?meetingID=(\d+)", tr)
        cm = re.search(r"meetingPublicComment\?meetingID=(\d+)", tr)
        tds = re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)
        when = text_of(tds[0]) if tds else ""
        scheduled = bool(re.search(r"\d\d/\d\d/\d{4}\s+\d", when)) and "1776" not in when
        loc = re.search(r"Location:\s*(.*?)(?:\s+View Comments|$)", when)
        members = []
        for a in re.findall(r'(?is)<a href="/legislators/legislator\?ga=\d+&(?:amp;)?personID=(\d+)"[^>]*>(.*?)</a>', tr):
            nm = text_of(a[1])
            members.append({"personID": a[0], "name": nm.replace("- CH", "").replace("-CH", "").strip(),
                            "role": "Chair" if "CH" in nm else "Member"})
        mt = None
        if scheduled:
            m2 = re.search(r"(\d\d/\d\d/\d{4})\s+(\d{1,2}:\d\d\s*[AP]M)", when)
            if m2:
                mt = f"{m2.group(1)} {m2.group(2)}"
        out.append({"bill": bill, "groupID": gid, "meetingID": mid.group(1) if mid else None,
                    "scheduled": scheduled, "meeting_time_raw": mt,
                    "location": loc.group(1).strip() if loc else "",
                    "meeting_url": URLS["sub_meeting"].format(mid=mid.group(1)) if mid else "",
                    "comments_url": URLS["comments"].format(mid=cm.group(1)) if cm else "",
                    "members": members})
    return out


def fmt_ct(raw):
    """'01/28/2026 12:00 PM' -> 'Wednesday, January 28, 2026, 12:00 PM CT' (site times are Iowa local = CT)."""
    if not raw:
        return ""
    try:
        norm = re.sub(r"\s+", " ", raw.strip().upper())
        norm = re.sub(r"(\d)([AP]M)$", r"\1 \2", norm)
        d = dt.datetime.strptime(norm, "%m/%d/%Y %I:%M %p").replace(tzinfo=CT)
        return d.strftime("%A, %B %-d, %Y, %-I:%M %p") + " CT"
    except Exception:
        return raw + " CT"


STAGE_RULES = [
    ("Signed/Enacted", r"Signed by Governor|Became law|Item veto"),
    ("Vetoed", r"^Vetoed"),
    ("Floor", r"Passed (House|Senate)|Placed on calendar|Placed on the calendar|Floor manager|debate|Reread|Read first time|Substituted|concurr?ed|Amendments? [HS]-\d+ filed"),
    ("Committee", r"Committee report|Committee vote|referred to committee|Referred to|subcommittee recommends|Introduced, referred"),
    ("Subcommittee", r"Subcommittee"),
]


def parse_history(page, bill, ga):
    actions = []
    # only the first bill's action table(s); related renumbered bills follow in later tables
    tables = re.findall(r'(?is)<table class="billActionTable[^"]*".*?</table>', page)
    for ti, tb in enumerate(tables):
        for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", tb):
            tds = re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)
            if len(tds) < 3 or not text_of(tds[0]):
                continue  # undated document links (enrolled bill PDF, Acts chapter, summary)
            actions.append({"table": ti, "date": text_of(tds[0]), "action": text_of(tds[2])})
    own = [a for a in actions if a["table"] == 0]
    allt = " | ".join(a["action"] for a in own)
    info = {"bill": bill, "history_url": URLS["history"].format(bill=norm_bill(bill), ga=ga),
            "actions": actions, "subcommittee_members_text": [], "subcommittee_meetings_text": [],
            "committee_referred": "", "committee_votes": [], "floor_votes": [], "amendments": [],
            "renumbered_as": "", "last_action": own[-1]["action"] if own else "",
            "last_action_date": own[-1]["date"] if own else ""}
    for a in actions:
        s = a["action"]
        m = re.match(r"Subcommittee:\s*(.+?)\.\s*(?:[HS]\.J\..*)?$", s)
        if m:
            info["subcommittee_members_text"].append(m.group(1))
        m = re.match(r"Subcommittee Meeting:\s*(\d\d/\d\d/\d{4})\s*(\d{1,2}:\d\d\s*[AP]M)\s*(.*?)\.?$", s)
        if m:
            info["subcommittee_meetings_text"].append({"date_time_ct": fmt_ct(m.group(1) + " " + m.group(2)), "location": m.group(3).strip(" .")})
        m = re.search(r"referred to ([^.]+)\.", s)
        if m and not info["committee_referred"]:
            info["committee_referred"] = m.group(1).strip()
        if s.startswith("Committee vote"):
            info["committee_votes"].append(f"{a['date']}: {s}")
        m = re.search(r"Passed (House|Senate)\s*,?\s*yeas\s*(\d+),\s*nays\s*(\d+)", s)
        if m:
            info["floor_votes"].append({"date": a["date"], "chamber": m.group(1), "yeas": int(m.group(2)), "nays": int(m.group(3))})
        for am in re.findall(r"\b([HS]-\d{3,5}|S-\d{3,5}|H-\d{3,5})\b", s):
            if am not in info["amendments"]:
                info["amendments"].append(am)
        m = re.search(r"renumbered as ([HS]F\s*\d+)", s)
        if m:
            info["renumbered_as"] = pretty_bill(m.group(1))
    # stage from the bill's own actions, most advanced first
    texts = [a["action"] for a in own]
    def any_rx(rx):
        return any(re.search(rx, t, re.I) for t in texts)
    if any_rx(r"Signed by Governor|Item veto|Became law"):
        stage = "Signed/Enacted"
    elif any_rx(r"^Vetoed"):
        stage = "Vetoed"
    elif info["floor_votes"] or any_rx(r"Passed (House|Senate)|Placed on (the )?calendar|Read first time|Substituted for"):
        stage = "Floor"
    elif any_rx(r"Committee report|Committee vote"):
        stage = "Committee"
    elif any_rx(r"^Subcommittee"):
        stage = "Subcommittee"
    elif any_rx(r"referred to"):
        stage = "Committee"
    else:
        stage = "Introduced"
    withdrawn = any_rx(r"^Withdrawn")
    info["stage"] = stage
    info["stage_detail"] = stage + (" (withdrawn)" if withdrawn else "")
    tm = re.search(r'(?is)<div>\s*(A (?:bill|joint resolution|resolution)[^<]*(?:<a[^>]*>[^<]*</a>[^<]*)*)</div>', page)
    info["title"] = text_of(tm.group(1)) if tm else ""
    return info


# ---------------------------------------------------------------- main
def now_ct():
    return dt.datetime.now(CT)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ga", default="auto", help="General Assembly number or 'auto' (default)")
    ap.add_argument("--keywords", default=os.path.join(ROOT, "scripts", "keywords.json"))
    ap.add_argument("--state", default=None, help="snapshot path (default state/snapshot_ga<GA>.json)")
    ap.add_argument("--reviews", default=os.path.join(ROOT, "reviews"))
    ap.add_argument("--max-bills", type=int, default=60)
    ap.add_argument("--no-save", action="store_true", help="do not write the new snapshot")
    ap.add_argument("--label", default="", help="suffix for output file names (for tests)")
    args = ap.parse_args()

    started = now_ct()
    log = []
    kw = load_keywords(args.keywords)
    ga, live92, notes, prefiled_page = detect_ga(args.ga)
    if not args.state:
        args.state = os.path.join(ROOT, "state", f"snapshot_ga{ga}.json")
    log += notes

    snap = {"generated_ct": started.isoformat(timespec="seconds"), "ga": ga, "ga92_live": live92,
            "prefiled": {}, "bills": {}, "amendments": {}, "subcommittee_meetings": {},
            "legislators": {}, "committees": {}, "sources": {}}

    # Pre-filed bills (page defaults to the upcoming GA)
    if prefiled_page:
        pf = parse_prefiled(prefiled_page)
        snap["sources"]["prefiled"] = {"url": URLS["prefiled"], "count": len(pf)}
        scan_pdf = shutil.which("pdftotext") is not None
        if not scan_pdf:
            log.append("pdftotext not installed; pre-filed items matched on title only.")
        for p in pf:
            body = ""
            if scan_pdf and p["doc_url"]:
                try:
                    pst, pdf = fetch(p["doc_url"], binary=True)
                    if pst == 200:
                        with tempfile.NamedTemporaryFile(suffix=".pdf") as tf:
                            tf.write(pdf)
                            tf.flush()
                            body = subprocess.run(["pdftotext", tf.name, "-"], capture_output=True, text=True, timeout=60).stdout
                except Exception as e:
                    log.append(f"Could not read pre-filed PDF {p['doc_url']}: {e}")
            c_title = classify(p["title"], kw)
            c_body = classify(body, kw) if body else None
            p["match"] = c_title if (c_title and c_title["candidate"]) else (c_body or c_title)
            p["match_source"] = "title" if (c_title and c_title["candidate"]) else ("bill text" if c_body else "title")
            p["text_scanned"] = bool(body)
            snap["prefiled"][p["lsb"] or p["title"]] = p

    # All bills
    st, page = fetch(URLS["allbills"].format(ga=ga))
    allb = parse_allbills(page) if st == 200 else []
    served = sorted({b["ga"] for b in allb})
    snap["sources"]["allbills"] = {"url": URLS["allbills"].format(ga=ga), "status": st, "count": len(allb), "ga_in_links": served}
    if served and ga not in served:
        log.append(f"All Bills requested ga={ga} but the page served GA {served}.")

    # RSS feeds
    rss = {}
    for key in ("rss_bills", "rss_amendments", "rss_subcomm", "rss_comm"):
        st, body = fetch(URLS[key])
        rss[key] = parse_rss(body) if st == 200 else []
        dates = [rss_pubdate(i.get("pubDate", "")) for i in rss[key]]
        dates = [d for d in dates if d]
        snap["sources"][key] = {"url": URLS[key], "status": st, "items": len(rss[key]),
                                "newest_pubDate": max(dates).isoformat() if dates else None}

    bills_by_num = {b["bill"]: b for b in allb}
    for it in rss["rss_bills"]:
        num = pretty_bill(it.get("title", ""))
        g = re.search(r"ga=(\d+)", it.get("link", ""))
        if num and num not in bills_by_num:
            bills_by_num[num] = {"bill": num, "ga": int(g.group(1)) if g else ga,
                                 "description": html.unescape(it.get("description", "")), "sponsor": "",
                                 "url": it.get("link", "")}
        if num:
            bills_by_num[num]["rss_pubDate"] = it.get("pubDate", "")

    # Animal filter
    flagged = {}
    near = {}
    for num, b in bills_by_num.items():
        c = classify(b.get("description", ""), kw)
        if not c:
            continue
        if c["candidate"]:
            flagged[num] = b
        else:
            near[num] = dict(b, match=c)
    for num, b in flagged.items():
        b["match"] = classify(b.get("description", ""), kw)

    # Amendments RSS
    amend_by_target = {}
    for it in rss["rss_amendments"]:
        title = it.get("title", "").strip()
        m = re.match(r"(.+?)\s*\((.+?)\)\s*$", title)
        amd = m.group(1).strip() if m else title
        target = pretty_bill(m.group(2)) if m else ""
        rec = {"amendment": amd, "target": target, "description": html.unescape(it.get("description", "")),
               "pubDate": it.get("pubDate", ""), "url": it.get("link", "")}
        snap["amendments"][amd] = rec
        amend_by_target.setdefault(target, []).append(rec)

    # Subcommittee meetings RSS -> map meeting to bill via description text
    sub_rss = []
    for it in rss["rss_subcomm"]:
        mid = re.search(r"meetingID=(\d+)", it.get("link", ""))
        desc = text_of(html.unescape(it.get("description", "")))
        refs = {pretty_bill(x) for x in re.findall(r"\b((?:HSB|SSB|HF|SF|HJR|SJR)\s*\d+)\b", desc)}
        sub_rss.append({"meetingID": mid.group(1) if mid else None, "title": it.get("title", ""),
                        "bills": sorted(refs), "url": it.get("link", ""), "pubDate": it.get("pubDate", ""),
                        "description": desc[:300]})

    # Legislators / emails
    legislators = {}
    for ch, key in (("House", "house"), ("Senate", "senate")):
        st, pg = fetch(URLS[key].format(ga=ga))
        got = parse_legislators(pg, ch) if st == 200 else {}
        legislators.update(got)
        snap["sources"][key + "_directory"] = {"url": URLS[key].format(ga=ga), "status": st,
                                               "members": len(got), "page_ga": selected_ga(pg) if st == 200 else None,
                                               "with_email": sum(1 for v in got.values() if v["email"])}
    snap["legislators"] = legislators
    by_last = {}
    for v in legislators.values():
        parts = v["name"].replace(",", " ").split()
        parts = [p for p in parts if p.rstrip(".") not in ("Jr", "Sr", "II", "III", "IV", "Dr")]
        if parts:
            by_last.setdefault((v["chamber"], parts[-1].lower()), []).append(v)
            by_last.setdefault(("Any", parts[-1].lower()), []).append(v)

    def email_for(pid=None, last=None, chamber=None):
        if pid and pid in legislators:
            return legislators[pid]["email"], legislators[pid]["name"]
        if last:
            cands = by_last.get((chamber or "Any", last.lower())) or by_last.get(("Any", last.lower())) or []
            if len(cands) == 1:
                return cands[0]["email"], cands[0]["name"]
            if len(cands) > 1:
                return "", "AMBIGUOUS: " + "; ".join(c["name"] for c in cands)
        return "", ""

    # Committees
    st, cpage = fetch(URLS["committees"])
    committees = parse_committees_index(cpage, ga) if st == 200 else []
    snap["sources"]["committees"] = {"url": URLS["committees"], "status": st, "count": len(committees)}
    comm_detail = {}
    committee_issues = []
    for c in committees:
        chamber, members, pg = "", [], ""
        for attempt in range(3):
            st, pg = fetch(URLS["committee"].format(ga=ga, gid=c["groupID"]))
            if st == 200:
                chamber, members = parse_committee_page(pg)
                if members or "Members" not in pg:
                    break
            time.sleep(2 * (attempt + 1))
        if not members:
            committee_issues.append(f"{c['name']} ({c['groupID']})")
        for m in members:
            m["email"] = email_for(pid=m["personID"])[0]
        comm_detail[c["groupID"]] = {"groupID": c["groupID"], "name": c["name"], "chamber": chamber,
                                     "members": members,
                                     "url": URLS["committee"].format(ga=ga, gid=c["groupID"])}
    if committee_issues:
        log.append("Committee pages without a member list after retries: " + "; ".join(committee_issues))
    snap["committees"] = comm_detail

    # Subcommittee assignments for committees
    sub_assign = {}
    for gid, c in comm_detail.items():
        if "Appropriations" in c["name"] or c["chamber"] not in ("House", "Senate"):
            continue
        st, pg = fetch(URLS["sub_assign"].format(gid=gid, ga=ga))
        if st != 200:
            continue
        for row in parse_sub_assignments(pg, gid):
            sub_assign.setdefault(row["bill"], []).append(row)

    # Bill histories for flagged bills
    history_failures = []
    flagged_sorted = sorted(flagged, key=lambda n: (re.match(r"[A-Z]+", n).group(0), int(re.search(r"\d+", n).group(0))))
    if len(flagged_sorted) > args.max_bills:
        log.append(f"{len(flagged_sorted)} flagged bills; only the first {args.max_bills} got history lookups (--max-bills).")
    for num in flagged_sorted[: args.max_bills]:
        b = flagged[num]
        hurl = URLS["history"].format(bill=norm_bill(num), ga=ga)
        hist = None
        for attempt in range(3):
            st, hp = fetch(hurl)
            # A valid history page always contains the action table (or a clear "cannot be located").
            if st == 200 and ("billActionTable" in hp or "cannot be located" in hp):
                hist = parse_history(hp, num, ga)
                break
            time.sleep(2 * (attempt + 1))
        if hist is None:
            history_failures.append(num)
            continue
        chamber = "House" if num.startswith("H") else "Senate"
        subs = []
        for row in sub_assign.get(num, []):
            mem = []
            for m in row["members"]:
                e, full = email_for(pid=m["personID"])
                mem.append(dict(m, full_name=full, email=e))
            subs.append(dict(row, members=mem, meeting_time_ct=fmt_ct(row["meeting_time_raw"]) if row["scheduled"] else ""))
        # fallback: subcommittee members named in history text
        hist_members = []
        if not subs and hist.get("subcommittee_members_text"):
            names = re.split(r",\s+(?![A-Z]\.\s)|\s+and\s+", hist["subcommittee_members_text"][-1])
            names = [re.sub(r"^and\s+", "", x.strip(" .")) for x in names]
            for n in [x.strip(" .") for x in names if x.strip(" .")]:
                e, full = email_for(last=n, chamber=chamber)
                hist_members.append({"name": n, "full_name": full, "email": e})
        rss_meetings = [m for m in sub_rss if num in m["bills"]]
        comm = None
        cname = hist.get("committee_referred", "")
        if cname:
            for gid, c in comm_detail.items():
                if c["name"].lower() == cname.lower() and c["chamber"] == chamber:
                    comm = c
                    break
        snap["bills"][num] = {
            "bill": num, "chamber": chamber, "description": b.get("description", ""), "url": b.get("url", ""),
            "match": b.get("match"), "stage": hist.get("stage"), "stage_detail": hist.get("stage_detail"),
            "last_action": hist.get("last_action"),
            "last_action_date": hist.get("last_action_date"), "history_url": hist.get("history_url"),
            "committee_referred": cname, "committee_groupID": comm["groupID"] if comm else None,
            "subcommittees": subs, "subcommittee_members_from_history": hist_members,
            "subcommittee_meetings_from_history": hist.get("subcommittee_meetings_text", []),
            "subcommittee_meetings_rss": rss_meetings,
            "committee_votes": hist.get("committee_votes", []), "floor_votes": hist.get("floor_votes", []),
            "amendments_in_history": hist.get("amendments", []),
            "amendments_rss": amend_by_target.get(num, []),
            "renumbered_as": hist.get("renumbered_as", ""),
            "action_count": len(hist.get("actions", [])),
        }

    if prev_for_committees := (json.load(open(args.state, encoding="utf-8")) if os.path.exists(args.state) else None):
        if prev_for_committees.get("ga") == ga:
            pc = prev_for_committees.get("committees", {})
            for gid, c in list(comm_detail.items()):
                if not c["members"] and pc.get(gid, {}).get("members"):
                    comm_detail[gid] = pc[gid]
            for gid, c in pc.items():
                if gid not in comm_detail:
                    comm_detail[gid] = c
        snap["committees"] = comm_detail

    # Compare with previous snapshot
    prev = None
    if os.path.exists(args.state):
        with open(args.state, encoding="utf-8") as f:
            prev = json.load(f)
    # If a bill history could not be read, carry the previous record forward so a
    # temporary site error is not reported as a change.
    if history_failures:
        log.append(f"Bill history could not be read for: {', '.join(history_failures)}. Previous data kept for those bills.")
        if prev:
            for num in history_failures:
                if num in prev.get("bills", {}):
                    snap["bills"][num] = prev["bills"][num]
    changes = {"new_prefiled": [], "new_bills": [], "stage_changes": [], "new_actions": [],
               "new_amendments": [], "new_subcommittee_meetings": [], "removed_bills": []}
    if prev is None:
        changes["baseline"] = True
    else:
        same_ga = prev.get("ga") == ga
        if not same_ga:
            log.append(f"Previous snapshot was GA {prev.get('ga')}; this run is GA {ga}. Treating as a new baseline.")
            changes["baseline"] = True
        else:
            pb, cb = prev.get("bills", {}), snap["bills"]
            changes["new_prefiled"] = [k for k in snap["prefiled"] if k not in prev.get("prefiled", {})]
            changes["new_bills"] = [k for k in cb if k not in pb]
            changes["removed_bills"] = [k for k in pb if k not in cb]
            for k, v in cb.items():
                if k in pb:
                    if pb[k].get("stage") != v.get("stage"):
                        changes["stage_changes"].append({"bill": k, "from": pb[k].get("stage"), "to": v.get("stage")})
                    if pb[k].get("last_action") != v.get("last_action") or pb[k].get("action_count") != v.get("action_count"):
                        changes["new_actions"].append({"bill": k, "last_action": v.get("last_action"), "date": v.get("last_action_date")})
                    old_m = {s.get("meetingID") for s in pb[k].get("subcommittees", [])}
                    for s in v.get("subcommittees", []):
                        if s.get("meetingID") and s.get("meetingID") not in old_m:
                            changes["new_subcommittee_meetings"].append({"bill": k, "meetingID": s["meetingID"], "when": s.get("meeting_time_ct")})
            tracked = set(cb)
            for amd, rec in snap["amendments"].items():
                if amd not in prev.get("amendments", {}) and rec.get("target") in tracked:
                    changes["new_amendments"].append(rec)

    # Digest
    os.makedirs(args.reviews, exist_ok=True)
    stamp = started.strftime("%Y-%m-%d_%H%M")
    suffix = f"_{args.label}" if args.label else ""
    digest_path = os.path.join(args.reviews, f"digest_{stamp}{suffix}.md")
    L = []
    L.append(f"# Iowa animal bill monitor: review digest")
    L.append("")
    L.append(f"Run: {started.strftime('%A, %B %-d, %Y, %-I:%M %p')} CT. General Assembly used: {ga}. GA 92 bills live: {'yes' if live92 else 'no'}.")
    L.append("")
    L.append("This digest is for owner review only. Nothing here is published automatically.")
    L.append("")
    if log:
        L.append("## Notes")
        for n in log:
            L.append(f"- {n}")
        L.append("")
    L.append("## Sources checked")
    for k, v in snap["sources"].items():
        extra = ", ".join(f"{kk}={vv}" for kk, vv in v.items() if kk != "url")
        L.append(f"- {k}: {v['url']} ({extra})")
    L.append("")
    L.append("## Changes since last run")
    if changes.get("baseline"):
        L.append("- No earlier snapshot for this GA, so this run is the baseline. Future runs will list new items here.")
    else:
        any_change = False
        for key, label in (("new_prefiled", "New pre-filed items"), ("new_bills", "New animal-related bills"),
                           ("stage_changes", "Stage changes"), ("new_actions", "New bill actions"),
                           ("new_amendments", "New amendments on tracked bills"),
                           ("new_subcommittee_meetings", "New subcommittee meetings"), ("removed_bills", "Bills no longer flagged")):
            vals = changes.get(key) or []
            if vals:
                any_change = True
                L.append(f"- {label}: {len(vals)}")
                for v in vals:
                    L.append(f"  - {json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v}")
        if not any_change:
            L.append("- No changes detected.")
    L.append("")

    pf_hits = [p for p in snap["prefiled"].values() if p.get("match") and p["match"]["candidate"]]
    L.append(f"## Pre-filed bills and departmental requests on the pre-filed page ({len(snap['prefiled'])} total, {len(pf_hits)} animal-related)")
    for p in sorted(snap["prefiled"].values(), key=lambda x: x["date"], reverse=True):
        scanned = "title + bill text" if p.get("text_scanned") else "title"
        if p.get("match") and p["match"]["candidate"]:
            tag = f"ANIMAL-RELATED ({', '.join(p['match']['categories'])}; matched in {p.get('match_source')})"
        elif p.get("match"):
            tag = f"keyword hit but excluded ({', '.join(p['match']['excluded_by'])}; checked {scanned})"
        else:
            tag = f"not animal-related ({scanned} checked)"
        L.append(f"- {p['date']}: {p['title']} [{tag}] {p['doc_url']}")
    L.append("")

    L.append(f"## Animal-related bills flagged ({len(snap['bills'])})")
    for num, v in snap["bills"].items():
        L.append("")
        L.append(f"### {num} ({v['chamber']}): stage {v.get('stage_detail') or v['stage']}")
        L.append(f"- Description: {v['description']}")
        L.append(f"- Matched: {', '.join(v['match']['categories']) if v.get('match') else ''}")
        L.append(f"- Bill page: {v['url']}")
        L.append(f"- History: {v['history_url']}")
        L.append(f"- Last action: {v['last_action_date']}: {v['last_action']}")
        if v.get("renumbered_as"):
            L.append(f"- Renumbered as: {v['renumbered_as']}")
        if v.get("committee_referred"):
            L.append(f"- Committee: {v['committee_referred']}" + (f" (groupID {v['committee_groupID']})" if v.get("committee_groupID") else ""))
            c = comm_detail.get(v.get("committee_groupID") or "")
            if c:
                lead = [m for m in c["members"] if m["role"] != "Member"]
                L.append("  - Leadership: " + "; ".join(f"{m['name']} ({m['role']}) {m['email'] or 'email not found'}" for m in lead))
                L.append(f"  - Committee members listed: {len(c['members'])}. Roster: {c['url']}")
        for s in v.get("subcommittees", []):
            when = s.get("meeting_time_ct") or "no meeting scheduled"
            L.append(f"- Subcommittee ({when}{', ' + s['location'] if s.get('location') else ''}):")
            for m in s["members"]:
                L.append(f"  - {m.get('full_name') or m['name']} ({m['role']}): {m['email'] or 'email not found'}")
            if s.get("meeting_url"):
                L.append(f"  - Meeting page: {s['meeting_url']}")
            if s.get("comments_url"):
                L.append(f"  - Public comments page: {s['comments_url']}")
        if v.get("subcommittee_members_from_history"):
            L.append("- Subcommittee members (from bill history): " + "; ".join(
                f"{m['name']} {('<' + m['email'] + '>') if m['email'] else '[' + (m['full_name'] or 'email not found') + ']'}"
                for m in v["subcommittee_members_from_history"]))
        for m in v.get("subcommittee_meetings_from_history", []):
            L.append(f"- Subcommittee meeting (history): {m['date_time_ct']} {m['location']}")
        for cv in v.get("committee_votes", []):
            L.append(f"- {cv}")
        for fv in v.get("floor_votes", []):
            L.append(f"- Floor vote {fv['date']} {fv['chamber']}: yeas {fv['yeas']}, nays {fv['nays']}")
        ams = v.get("amendments_rss", [])
        if ams or v.get("amendments_in_history"):
            L.append(f"- Amendments: history {', '.join(v.get('amendments_in_history', [])) or 'none'}; RSS {', '.join(a['amendment'] for a in ams) or 'none'}")
    L.append("")
    if near:
        L.append(f"## Near matches excluded by keyword rules ({len(near)}), check if any matter")
        for num, b in sorted(near.items()):
            L.append(f"- {num}: {b['description'][:160]} (excluded by: {', '.join(b['match']['excluded_by'])})")
        L.append("")
    L.append("## Next step")
    L.append("The owner reviews this digest and confirms stance and wording before anything is added to the private bills.json or published.")
    with open(digest_path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    snap_path = args.state
    if not args.no_save:
        os.makedirs(os.path.dirname(snap_path), exist_ok=True)
        if prev is not None:
            bak = snap_path.replace(".json", f"_prev.json")
            with open(bak, "w", encoding="utf-8") as f:
                json.dump(prev, f, indent=1, ensure_ascii=False)
        with open(snap_path, "w", encoding="utf-8") as f:
            json.dump(snap, f, indent=1, ensure_ascii=False)
    changes_path = os.path.join(args.reviews, f"changes_{stamp}{suffix}.json")
    with open(changes_path, "w", encoding="utf-8") as f:
        json.dump(changes, f, indent=1, ensure_ascii=False)

    print(json.dumps({"ga": ga, "ga92_live": live92, "flagged_bills": len(snap["bills"]),
                      "near_matches": len(near), "prefiled": len(snap["prefiled"]),
                      "prefiled_animal": len(pf_hits), "legislators": len(legislators),
                      "committees": len(comm_detail), "baseline": bool(changes.get("baseline")),
                      "digest": digest_path, "snapshot": None if args.no_save else snap_path,
                      "notes": log}, indent=1))


if __name__ == "__main__":
    main()
