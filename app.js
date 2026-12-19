/* 2027 Iowa Animal Bill Action Tracker - static front end. Decrypts data/tracker.enc.json in the browser after the password is entered. */
(function () {
  "use strict";

  var state = { stance: "all", stage: "all", chamber: "all", q: "", sort: "updated-desc" };
  var data = null;
  var FYL = "https://www.legis.iowa.gov/legislators/find";

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function stanceClass(s) { return String(s || "").toLowerCase(); }

  function actionHeading(stance) {
    if (stance === "Support") return "How you can take action to help pass this proposal";
    if (stance === "Oppose") return "How you can take action to help stop this proposal";
    return "How you can take action on this proposal";
  }

  function realEmails(members) {
    return (members || []).map(function (m) { return m.email || ""; })
      .filter(function (e) { return e && e.indexOf("[") === -1 && e.indexOf("@") !== -1; });
  }

  function peopleList(members) {
    if (!members || !members.length) return '<p class="meta-line">Members not posted yet.</p>';
    return '<ul class="people">' + members.map(function (m) {
      var email = m.email || "";
      var isPlaceholder = !email || email.indexOf("[") !== -1;
      var emailHtml = isPlaceholder
        ? '<span class="email">' + esc(email || "email not listed") + (m.email_status === "placeholder" ? " (placeholder)" : "") + "</span>"
        : '<a class="email" href="mailto:' + esc(email) + '">' + esc(email) + "</a>";
      return "<li><strong>" + esc(m.name) + "</strong>" +
        (m.role ? '<span class="role">' + esc(m.role) + (m.party_district ? " &middot; " + esc(m.party_district) : "") + "</span>" : "") +
        emailHtml + "</li>";
    }).join("") + "</ul>";
  }

  function emailButtons(members, subject) {
    var emails = realEmails(members);
    var hasPlaceholders = (members || []).some(function (m) { return (m.email || "").indexOf("[") !== -1; });
    if (!emails.length) {
      return '<div class="btn-row"><button class="btn secondary" type="button" disabled>Copy all emails</button>' +
        '<span class="meta-line">' + (hasPlaceholders ? "Email buttons turn on once real, verified legislator emails are added." : "No emails listed yet.") + "</span></div>";
    }
    var joined = emails.join(", ");
    return '<div class="btn-row">' +
      '<button class="btn" type="button" data-copy="' + esc(joined) + '">Copy all emails</button>' +
      '<a class="btn secondary" href="mailto:?bcc=' + encodeURIComponent(emails.join(",")) + "&subject=" + encodeURIComponent(subject) + '">Email them (BCC)</a>' +
      "</div>";
  }

  function talking(points) {
    if (!points || !points.length) return "";
    return '<div class="talk"><h5>Here\'s what you could say (but use your own words)</h5><ul>' +
      points.map(function (p) { return "<li>" + esc(p) + "</li>"; }).join("") + "</ul></div>";
  }

  function hearingInfo(h, label) {
    if (!h) return "";
    var out = '<div class="info"><span class="k">' + esc(label) + ':</span> ' + esc(h.date_time_ct || "Not scheduled yet");
    if (h.location) out += " &middot; " + esc(h.location);
    if (h.meeting_url) out += ' &middot; <a href="' + esc(h.meeting_url) + '" target="_blank" rel="noopener">Meeting details</a>';
    if (h.note) out += '<div class="meta-line">' + esc(h.note) + "</div>";
    return out + "</div>";
  }

  function stageDetails(bill, key, label, isCurrent) {
    var s = bill.actions && bill.actions[key];
    if (!s) return "";
    var past = s.active === false;
    var body = "";
    if (key === "prefiled") {
      if (s.status) body += '<div class="info"><span class="k">Status:</span> ' + esc(s.status) + "</div>";
      body += "<h5>Sponsor</h5>";
      body += peopleList(s.sponsors);
      body += emailButtons(s.sponsors, bill.number + ": " + (bill.title || ""));
      var fyl0 = (data.meta && data.meta.find_your_legislator_url) || FYL;
      body += '<p>You can also contact your own representative and senator. Use the official <a href="' + esc(fyl0) + '" target="_blank" rel="noopener">Find Your Legislator</a> tool to look them up.</p>';
      body += '<div class="btn-row"><a class="btn secondary" href="' + esc(fyl0) + '" target="_blank" rel="noopener">Find Your Legislator</a></div>';
    } else if (key === "subcommittee" || key === "committee") {
      if (s.pending) {
        body += '<div class="info">' + esc(s.pending) + "</div>";
        body += talking(s.talking_points);
        return stageWrap(label, isCurrent, past, body);
      }
      if (s.committee) body += '<p class="meta-line"><strong>Committee:</strong> ' + esc(s.committee) + "</p>";
      body += "<h5>" + (key === "subcommittee" ? "Subcommittee members" : "Committee members and leadership") + "</h5>";
      body += peopleList(s.members);
      body += emailButtons(s.members, bill.number + ": " + (bill.title || ""));
      body += hearingInfo(s.hearing, key === "subcommittee" ? "Upcoming subcommittee hearing (CT)" : "Upcoming committee hearing or vote (CT)");
      if (key === "subcommittee" && s.public_comment) {
        var pc = s.public_comment;
        body += '<div class="info"><span class="k">Public comment:</span> ' + (pc.open ? "Open" : "Not open");
        if (pc.open && pc.url) body += ' &middot; <a href="' + esc(pc.url) + '" target="_blank" rel="noopener">Submit a public comment</a>';
        if (pc.note) body += '<div class="meta-line">' + esc(pc.note) + "</div>";
        body += "</div>";
      }
    } else if (key === "floor") {
      if (s.pending) {
        body += '<div class="info">' + esc(s.pending) + "</div>";
        body += talking(s.talking_points);
        return stageWrap(label, isCurrent, past, body);
      }
      body += '<div class="info"><span class="k">' + esc(s.chamber || bill.chamber || "") + ' floor status:</span> ' + esc(s.status || "Not on the floor yet") + "</div>";
      var fyl = (data.meta && data.meta.find_your_legislator_url) || FYL;
      body += '<p>Contact your own representative and senator. Use the official <a href="' + esc(fyl) + '" target="_blank" rel="noopener">Find Your Legislator</a> tool to look them up.</p>';
      body += '<div class="btn-row"><a class="btn" href="' + esc(fyl) + '" target="_blank" rel="noopener">Find Your Legislator</a></div>';
    }
    body += talking(s.talking_points);
    return stageWrap(label, isCurrent, past, body);
  }

  function stageWrap(label, isCurrent, past, body) {
    return '<details class="stage' + (isCurrent ? " current" : "") + '"' + (isCurrent ? " open" : "") + ">" +
      "<summary>" + esc(label) + (isCurrent ? ' <span class="badge stage">Current stage</span>' : "") +
      (past ? ' <span class="past">(stage complete)</span>' : "") + "</summary>" +
      '<div class="stage-body">' + body + "</div></details>";
  }


  // ----- Dates, most recent update, and sorting -----
  var MONTHS = { january: 1, february: 2, march: 3, april: 4, may: 5, june: 6, july: 7, august: 8, september: 9, october: 10, november: 11, december: 12 };
  var MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

  function isoDate(bill, isoKey, textKey) {
    var iso = bill[isoKey];
    if (iso && /^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
    var m = /^([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})$/.exec(String(bill[textKey] || "").trim());
    if (m && MONTHS[m[1].toLowerCase()]) {
      var mo = MONTHS[m[1].toLowerCase()];
      return m[3] + "-" + (mo < 10 ? "0" : "") + mo + "-" + (Number(m[2]) < 10 ? "0" : "") + Number(m[2]);
    }
    return "";
  }

  function readableDate(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    return m ? MONTH_NAMES[Number(m[2])] + " " + Number(m[3]) + ", " + m[1] : "";
  }

  function recentUpdateHtml(bill) {
    var iso = isoDate(bill, "last_action_date_iso", "last_action_date");
    var filed = isoDate(bill, "filed_date", "");
    var html = '<p class="recent-update"><strong>Most recent update:</strong> ';
    if (iso) html += '<time datetime="' + esc(iso) + '">' + esc(readableDate(iso)) + "</time> (" + esc(iso) + ")";
    else html += "Date not posted";
    if (bill.last_action) html += " &middot; " + esc(bill.last_action);
    if (filed) html += '<span class="filed-date"> &middot; Filed: <time datetime="' + esc(filed) + '">' + esc(readableDate(filed)) + "</time></span>";
    return html + "</p>";
  }

  var STAGE_ORDER = { "Floor": 0, "Committee": 1, "Subcommittee": 2, "Introduced": 3, "Pre-filed": 4 };

  function billLabel(b) { return String(b.number || b.id || ""); }

  function sortBills(bills) {
    var mode = state.sort || "updated-desc";
    var list = bills.slice();
    list.sort(function (a, b) {
      var r = 0;
      if (mode === "filed-desc" || mode === "filed-asc") {
        var fa = isoDate(a, "filed_date", ""), fb = isoDate(b, "filed_date", "");
        if (!fa && fb) return 1;
        if (fa && !fb) return -1;
        r = fa === fb ? 0 : (fa < fb ? -1 : 1);
        if (mode === "filed-desc") r = -r;
      } else if (mode === "status") {
        var sa = STAGE_ORDER.hasOwnProperty(a.stage) ? STAGE_ORDER[a.stage] : 9;
        var sb = STAGE_ORDER.hasOwnProperty(b.stage) ? STAGE_ORDER[b.stage] : 9;
        r = sa - sb;
        if (!r) {
          var ua = isoDate(a, "last_action_date_iso", "last_action_date"), ub = isoDate(b, "last_action_date_iso", "last_action_date");
          r = ua === ub ? 0 : (ua < ub ? 1 : -1);
        }
      } else {
        var na = isoDate(a, "last_action_date_iso", "last_action_date"), nb = isoDate(b, "last_action_date_iso", "last_action_date");
        if (!na && nb) return 1;
        if (na && !nb) return -1;
        r = na === nb ? 0 : (na < nb ? 1 : -1);
      }
      if (!r) {
        var ja = String(a.jurisdiction || ""), jb = String(b.jurisdiction || "");
        r = ja.localeCompare(jb);
      }
      return r || billLabel(a).localeCompare(billLabel(b), undefined, { numeric: true });
    });
    return list;
  }

  function card(bill) {
    var st = bill.stance || "Watch";
    var html = '<article class="card" id="' + esc(bill.id) + '">';
    html += '<div class="card-top">';
    html += '<h2 class="bill-number">' + esc(bill.number) + "</h2>";
    html += '<span class="badge ' + stanceClass(st) + '">' + esc(st) + "</span>";
    if (bill.stage) html += '<span class="badge stage">' + esc(bill.stage) + "</span>";
    if (bill.chamber) html += '<span class="badge chamber">' + esc(bill.chamber) + "</span>";
    html += "</div>";
    html += '<h3 class="title">' + esc(bill.title) + "</h3>";
    html += '<p class="summary">' + esc(bill.summary) + "</p>";
    html += recentUpdateHtml(bill);
    html += '<p class="meta-line"><strong>Status:</strong> ' + esc(bill.status || "") + "</p>";
    if (bill.last_action) html += '<p class="meta-line"><strong>Last action:</strong> ' + esc(bill.last_action) + (bill.last_action_date ? " (" + esc(bill.last_action_date) + ")" : "") + "</p>";
    if (bill.official_url) {
      html += '<p class="meta-line"><a href="' + esc(bill.official_url) + '" target="_blank" rel="noopener">Official bill page on legis.iowa.gov</a>' +
        (bill.official_url_note ? " <span>(" + esc(bill.official_url_note) + ")</span>" : "") + "</p>";
    }
    if (bill.stance_note) html += '<p class="meta-line">' + esc(bill.stance_note) + "</p>";
    html += '<details class="action-details"><summary class="action-summary"><span class="action-summary-text">' + esc(actionHeading(st)) + '</span><span class="action-chevron" aria-hidden="true"></span></summary><div class="action-block">';
    if (bill.actions && bill.actions.prefiled) html += stageDetails(bill, "prefiled", "Pre-filed", bill.stage === "Pre-filed");
    html += stageDetails(bill, "subcommittee", "Subcommittee", bill.stage === "Subcommittee");
    html += stageDetails(bill, "committee", "Committee", bill.stage === "Committee");
    html += stageDetails(bill, "floor", "Floor", bill.stage === "Floor");
    html += "</div></details></article>";
    return html;
  }

  function matches(bill) {
    if (state.stance !== "all" && bill.stance !== state.stance) return false;
    if (state.stage !== "all" && bill.stage !== state.stage) return false;
    if (state.chamber !== "all" && bill.chamber !== state.chamber) return false;
    if (state.q) {
      var hay = [bill.number, bill.title, bill.summary, bill.status, bill.stance, bill.stage, bill.chamber].join(" ").toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }
    return true;
  }

  function render() {
    var list = document.getElementById("bill-list");
    var bills = sortBills((data.bills || []).filter(matches));
    list.innerHTML = bills.length ? bills.map(card).join("") :
      '<div class="empty">No bills match these filters.</div>';
    document.getElementById("result-count").textContent =
      "Showing " + bills.length + " of " + (data.bills || []).length + " bill" + ((data.bills || []).length === 1 ? "" : "s");
  }

  function setChip(groupId, attr, value) {
    var btns = document.querySelectorAll("#" + groupId + " .chip");
    Array.prototype.forEach.call(btns, function (b) {
      var on = b.getAttribute(attr) === value;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  var toastTimer = null;
  function toast(msg) {
    var t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove("show"); }, 2200);
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", "");
      ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? resolve() : reject(); } catch (e) { reject(e); }
      document.body.removeChild(ta);
    });
  }

  function bind() {
    document.getElementById("stance-chips").addEventListener("click", function (e) {
      var b = e.target.closest(".chip"); if (!b) return;
      state.stance = b.getAttribute("data-stance"); setChip("stance-chips", "data-stance", state.stance); render();
    });
    document.getElementById("stage-chips").addEventListener("click", function (e) {
      var b = e.target.closest(".chip"); if (!b) return;
      state.stage = b.getAttribute("data-stage"); setChip("stage-chips", "data-stage", state.stage); render();
    });
    document.getElementById("chamber").addEventListener("change", function (e) { state.chamber = e.target.value; render(); });
    document.getElementById("sort").addEventListener("change", function (e) { state.sort = e.target.value; render(); });
    document.getElementById("search").addEventListener("input", function (e) { state.q = e.target.value.trim().toLowerCase(); render(); });
    document.getElementById("bill-list").addEventListener("click", function (e) {
      var b = e.target.closest("[data-copy]"); if (!b) return;
      copyText(b.getAttribute("data-copy")).then(function () { toast("Emails copied"); }, function () { toast("Could not copy. Please copy manually."); });
    });
  }


  // ----- News & Updates + tab routing -----
  var news = null;
  var TABS = ["bills", "news"];

  function findBill(ref) {
    if (!ref || !data) return null;
    var needle = String(ref).trim().toLowerCase();
    var bills = data.bills || [];
    return bills.filter(function (b) { return String(b.id).toLowerCase() === needle; })[0] ||
      bills.filter(function (b) { return String(b.number || "").toLowerCase() === needle; })[0] ||
      bills.filter(function (b) { return String(b.prefile_id || "").toLowerCase() === needle; })[0] ||
      null;
  }

  function newsPost(p) {
    var html = '<article class="card post" id="post-' + esc(p.id) + '">';
    html += '<div class="post-meta">';
    if (p.date_ct) html += "<time>" + esc(p.date_ct) + (String(p.date_ct).indexOf("CT") === -1 ? " (CT)" : "") + "</time>";
    if (p.category) html += '<span class="badge category">' + esc(p.category) + "</span>";
    html += "</div>";
    html += '<h3 class="post-title">' + esc(p.title) + "</h3>";
    if (p.summary) html += '<p class="lede">' + esc(p.summary) + "</p>";
    (p.body || []).forEach(function (para) { html += "<p>" + esc(para) + "</p>"; });
    var links = "";
    if (p.related_bill) {
      var bill = findBill(p.related_bill);
      var label = bill ? bill.number : p.related_bill;
      var href = bill ? "#bills/" + encodeURIComponent(bill.id) : "#bills";
      links += '<a class="btn secondary" href="' + esc(href) + '">View ' + esc(label) + " on the Bill Tracker</a>";
    }
    if (p.source && p.source.url) {
      links += '<a class="btn secondary" href="' + esc(p.source.url) + '" target="_blank" rel="noopener">Source: ' + esc(p.source.label || "legis.iowa.gov") + "</a>";
    }
    if (links) html += '<div class="post-links">' + links + "</div>";
    html += "</article>";
    return html;
  }

  function renderNews() {
    var list = document.getElementById("news-list");
    if (!news) {
      list.innerHTML = '<div class="empty">News posts could not be loaded right now. Please try again later.</div>';
      return;
    }
    var posts = news.posts || [];
    list.innerHTML = posts.length ? posts.map(newsPost).join("") : '<div class="empty">No news posts yet. Check back soon.</div>';
    var count = document.getElementById("news-count");
    count.textContent = String(posts.length);
    count.hidden = false;
    count.setAttribute("aria-label", posts.length + (posts.length === 1 ? " post" : " posts"));
    if (news.updated_ct) document.getElementById("news-updated").textContent = "News last updated: " + news.updated_ct + ".";
  }

  function setCount(id, n, word) {
    var el = document.getElementById(id);
    el.textContent = String(n);
    el.hidden = false;
    el.setAttribute("aria-label", n + " " + word + (n === 1 ? "" : "s"));
  }

  function parseHash() {
    var h = (location.hash || "").replace(/^#/, "");
    try { h = decodeURIComponent(h); } catch (e) {}
    h = h.trim();
    if (h === "news" || h.indexOf("news/") === 0 || h.indexOf("post-") === 0) {
      return { tab: "news", bill: null, post: h.indexOf("post-") === 0 ? h.slice(5) : (h.indexOf("news/") === 0 ? h.slice(5) : null) };
    }
    if (h.indexOf("bills/") === 0) return { tab: "bills", bill: h.slice(6), post: null };
    if (h.indexOf("bill=") === 0) return { tab: "bills", bill: h.slice(5), post: null };
    if (h && data && document.getElementById(h) && findBill(h)) return { tab: "bills", bill: h, post: null };
    return { tab: "bills", bill: null, post: null };
  }

  function setTab(tab) {
    var onNews = tab === "news";
    TABS.forEach(function (t) {
      var el = document.getElementById("tab-" + t);
      var on = t === tab;
      el.classList.toggle("active", on);
      el.setAttribute("aria-selected", on ? "true" : "false");
      el.tabIndex = on ? 0 : -1;
    });
    document.getElementById("panel-bills").hidden = onNews;
    document.getElementById("panel-news").hidden = !onNews;
    document.title = onNews ? "News & Updates | 2027 Iowa Animal Bill Action Tracker" : "2027 Iowa Animal Bill Action Tracker";
  }

  function resetFilters() {
    state = { stance: "all", stage: "all", chamber: "all", q: "", sort: state.sort };
    setChip("stance-chips", "data-stance", "all");
    setChip("stage-chips", "data-stage", "all");
    document.getElementById("chamber").value = "all";
    document.getElementById("search").value = "";
  }

  function jumpToBill(ref) {
    var bill = findBill(ref);
    if (!bill) return;
    resetFilters();
    render();
    var el = document.getElementById(bill.id);
    if (!el) return;
    el.classList.remove("highlight");
    void el.offsetWidth;
    el.classList.add("highlight");
    el.setAttribute("tabindex", "-1");
    el.scrollIntoView({ block: "start" });
    try { el.focus({ preventScroll: true }); } catch (e) { el.focus(); }
  }

  function applyRoute() {
    var route = parseHash();
    setTab(route.tab);
    if (route.tab === "bills" && route.bill) {
      setTimeout(function () { jumpToBill(route.bill); }, 0);
    } else if (route.tab === "news" && route.post) {
      var el = document.getElementById("post-" + route.post);
      if (el) el.scrollIntoView({ block: "start" });
    } else if (location.hash) {
      window.scrollTo(0, 0);
    }
  }

  function bindTabs() {
    window.addEventListener("hashchange", applyRoute);
    document.querySelector(".tablist").addEventListener("keydown", function (e) {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      var current = document.activeElement && document.activeElement.getAttribute("role") === "tab" ? document.activeElement : null;
      if (!current) return;
      e.preventDefault();
      var other = current.id === "tab-bills" ? document.getElementById("tab-news") : document.getElementById("tab-bills");
      other.focus();
      if (location.hash !== other.getAttribute("href")) location.hash = other.getAttribute("href");
      else applyRoute();
    });
  }

  function startTracker(payload) {
    var app = document.getElementById("app-template");
    var frag = app.content.cloneNode(true);
    var lock = document.getElementById("lock-screen");
    if (lock) lock.remove();
    document.body.insertBefore(frag, document.getElementById("toast"));
    document.body.classList.remove("locked");
    document.title = "2027 Iowa Animal Bill Action Tracker";
    var lockBtn = document.getElementById("lock-btn");
    if (lockBtn) lockBtn.addEventListener("click", lockNow);

    bindTabs();
    try {
      data = payload.bills;
      var meta = data.meta || {};
      if (meta.last_updated) document.getElementById("updated").textContent = "Last updated: " + meta.last_updated + ".";
      bind();
      render();
      setCount("bills-count", (data.bills || []).length, "bill");
    } catch (err) {
      document.getElementById("bill-list").innerHTML = '<div class="empty">Could not load bill data.</div>';
    }
    news = payload.news || null;
    renderNews();
    applyRoute();
  }

  /* ---------- Password protection (Web Crypto: PBKDF2-SHA-256 + AES-GCM-256) ---------- */
  var STORE_KEY = "iowa.tracker.unlockKey.v1";
  var AAD = new TextEncoder().encode("tracker.enc.json.v1");
  var envelopePromise = null;

  function b64ToBytes(s) {
    var bin = atob(s);
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function bytesToB64(buf) {
    var bytes = new Uint8Array(buf);
    var bin = "";
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }
  function loadEnvelope() {
    if (!envelopePromise) {
      envelopePromise = fetch("data/tracker.enc.json", { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
    }
    return envelopePromise;
  }
  function deriveKey(password, env) {
    return crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"])
      .then(function (base) {
        return crypto.subtle.deriveKey(
          { name: "PBKDF2", salt: b64ToBytes(env.salt), iterations: env.iterations, hash: "SHA-256" },
          base, { name: "AES-GCM", length: 256 }, true, ["decrypt"]);
      });
  }
  function importRawKey(b64) {
    return crypto.subtle.importKey("raw", b64ToBytes(b64), { name: "AES-GCM", length: 256 }, true, ["decrypt"]);
  }
  function decryptWith(key, env) {
    return crypto.subtle.decrypt({ name: "AES-GCM", iv: b64ToBytes(env.iv), additionalData: AAD }, key, b64ToBytes(env.ct))
      .then(function (pt) { return JSON.parse(new TextDecoder().decode(pt)); });
  }
  function readStored() {
    var stores = [];
    try { stores.push(sessionStorage); } catch (e) { /* storage unavailable */ }
    try { stores.push(localStorage); } catch (e) { /* storage unavailable */ }
    for (var i = 0; i < stores.length; i++) {
      try {
        var v = stores[i].getItem(STORE_KEY);
        if (v) return JSON.parse(v);
      } catch (e) { /* ignore */ }
    }
    return null;
  }
  function saveStored(record, remember) {
    clearStored();
    try {
      (remember ? localStorage : sessionStorage).setItem(STORE_KEY, JSON.stringify(record));
    } catch (e) { /* storage unavailable; unlock still works for this page view */ }
  }
  function clearStored() {
    try { sessionStorage.removeItem(STORE_KEY); } catch (e) { /* ignore */ }
    try { localStorage.removeItem(STORE_KEY); } catch (e) { /* ignore */ }
  }
  function lockNow() {
    clearStored();
    location.reload();
  }
  function setLockError(msg) {
    var el = document.getElementById("lock-error");
    if (el) el.textContent = msg || "";
  }
  function bindLockForm() {
    var form = document.getElementById("lock-form");
    if (!form) return;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var input = document.getElementById("lock-password");
      var btn = document.getElementById("unlock-btn");
      var remember = document.getElementById("lock-remember").checked;
      var password = input.value;
      setLockError("");
      if (!password) { setLockError("Incorrect password. Please try again."); input.focus(); return; }
      if (!window.crypto || !crypto.subtle) { setLockError("This browser cannot unlock this page. Please use a current browser."); return; }
      btn.disabled = true;
      var env;
      loadEnvelope().then(function (loaded) {
        env = loaded;
        return deriveKey(password, env);
      }).then(function (key) {
        return decryptWith(key, env).then(function (payload) {
          return crypto.subtle.exportKey("raw", key).then(function (raw) {
            saveStored({ salt: env.salt, key: bytesToB64(raw) }, remember);
            input.value = "";
            startTracker(payload);
          });
        });
      }).catch(function (err) {
        btn.disabled = false;
        if (err && /^HTTP|Failed to fetch|NetworkError/i.test(err.message || "")) {
          setLockError("Could not load the page data. Please refresh and try again.");
        } else {
          setLockError("Incorrect password. Please try again.");
        }
        input.select();
      });
    });
    var input = document.getElementById("lock-password");
    if (input) input.focus();
  }
  function init() {
    if (!window.crypto || !crypto.subtle) {
      bindLockForm();
      setLockError("This browser cannot unlock this page. Please use a current browser.");
      return;
    }
    var stored = readStored();
    if (!stored || !stored.key) { bindLockForm(); return; }
    loadEnvelope().then(function (env) {
      if (stored.salt !== env.salt) throw new Error("stale key");
      return importRawKey(stored.key).then(function (key) { return decryptWith(key, env); });
    }).then(function (payload) {
      startTracker(payload);
    }).catch(function () {
      clearStored();
      bindLockForm();
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
