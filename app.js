/* 2027 Iowa Animal Bill Action Tracker - static front end. Reads data/bills.json. */
(function () {
  "use strict";

  var state = { stance: "all", stage: "all", chamber: "all", q: "" };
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
    html += '<p class="meta-line"><strong>Status:</strong> ' + esc(bill.status || "") + "</p>";
    if (bill.last_action) html += '<p class="meta-line"><strong>Last action:</strong> ' + esc(bill.last_action) + (bill.last_action_date ? " (" + esc(bill.last_action_date) + ")" : "") + "</p>";
    if (bill.official_url) {
      html += '<p class="meta-line"><a href="' + esc(bill.official_url) + '" target="_blank" rel="noopener">Official bill page on legis.iowa.gov</a>' +
        (bill.official_url_note ? " <span>(" + esc(bill.official_url_note) + ")</span>" : "") + "</p>";
    }
    if (bill.stance_note) html += '<p class="meta-line">' + esc(bill.stance_note) + "</p>";
    html += '<div class="action-block"><h4>' + esc(actionHeading(st)) + "</h4>";
    if (bill.actions && bill.actions.prefiled) html += stageDetails(bill, "prefiled", "Pre-filed", bill.stage === "Pre-filed");
    html += stageDetails(bill, "subcommittee", "Subcommittee", bill.stage === "Subcommittee");
    html += stageDetails(bill, "committee", "Committee", bill.stage === "Committee");
    html += stageDetails(bill, "floor", "Floor", bill.stage === "Floor");
    html += "</div></article>";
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
    var bills = (data.bills || []).filter(matches);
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
    document.getElementById("search").addEventListener("input", function (e) { state.q = e.target.value.trim().toLowerCase(); render(); });
    document.getElementById("bill-list").addEventListener("click", function (e) {
      var b = e.target.closest("[data-copy]"); if (!b) return;
      copyText(b.getAttribute("data-copy")).then(function () { toast("Emails copied"); }, function () { toast("Could not copy. Please copy manually."); });
    });
  }

  function init() {
    fetch("data/bills.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (json) {
        data = json;
        var meta = json.meta || {};
        if (meta.last_updated) document.getElementById("updated").textContent = "Last updated: " + meta.last_updated + ".";
        bind();
        render();
      })
      .catch(function (err) {
        document.getElementById("bill-list").innerHTML = '<div class="empty">Could not load bill data (' + esc(err.message) + "). If you opened this file directly, run a local web server instead.</div>";
      });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
