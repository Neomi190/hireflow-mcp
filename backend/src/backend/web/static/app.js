"use strict";
// The page has no data of its own: it asks the local server and draws the answer.
// Text from career sites is always added as text, never as HTML, so it cannot run code here.

const $ = id => document.getElementById(id);
const PAGES = {home: "ראשי", jobs: "משרות", apps: "המועמדויות שלי", companies: "חברות", kits: "ערכות הגשה"};
const STATUS = {applied: "הוגשה", waiting: "ממתינה לתשובה", phone_screen: "שיחה ראשונה", home_assignment: "מבחן בית",
  technical_interview: "ראיון מקצועי", further_interview: "ראיון נוסף", offer: "הצעת עבודה", accepted: "התקבלתי",
  rejected: "נדחתה", withdrawn: "ביטלתי"};
const LANES = [
  {name: "הוגשו", drop: "applied", has: ["applied", "waiting"], color: "sky"},
  {name: "שיחה ראשונה", drop: "phone_screen", has: ["phone_screen"], color: "yellow"},
  {name: "מבחן בית", drop: "home_assignment", has: ["home_assignment"], color: "peach"},
  {name: "ראיונות", drop: "technical_interview", has: ["technical_interview", "further_interview"], color: "lilac"},
  {name: "הצעה", drop: "offer", has: ["offer", "accepted"], color: "mint"},
  {name: "הסתיימו", drop: "rejected", has: ["rejected", "withdrawn"], color: "rule"}];
const ERRORS = {SCAN_RUNNING: "כבר רצה סריקה. חכי שתסתיים ונסי שוב.", ALREADY_APPLIED: "כבר רשום שהגשת למשרה הזאת.",
  SAME_STATUS: "זה כבר הסטטוס שלה.", INVALID_INPUT: "אחד הפרטים לא תקין. בדקי את התאריך ונסי שוב.",
  JOB_NOT_FOUND: "המשרה לא נמצאה. רענני את הדף."};
const filters = {text: "", location: "", company_id: "", for_me: true, entry_level: false, favorites: false, days: "", sort: "match"};
let version = null, code = null, seen = null, busy = false, companyName = "", shown = 30;

// ---------- small helpers ----------
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "value") el.value = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...kids.flat(Infinity).filter(k => k !== null && k !== undefined && k !== false));
  return el;
}
const safeUrl = url => /^https?:\/\//i.test(url || "") ? url : null;
const outside = (url, text, cls) => safeUrl(url) && h("a", {href: url, target: "_blank", rel: "noopener noreferrer", class: cls}, text);
const date = value => new Date(value).toLocaleDateString("he-IL", {day: "numeric", month: "long"});
const dateTime = value => new Date(value).toLocaleString("he-IL", {weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"});
const count = (n, one, many) => n === 1 ? one : `${n.toLocaleString("he-IL")} ${many}`;

function ago(value) {
  if (!value) return null;
  const minutes = Math.max(0, (Date.now() - new Date(value)) / 60000);
  if (minutes < 2) return "ממש עכשיו";
  if (minutes < 60) return `לפני ${Math.round(minutes)} דקות`;
  if (minutes < 120) return "לפני שעה";
  if (minutes < 1440) return `לפני ${Math.floor(minutes / 60)} שעות`;
  return minutes < 2880 ? "אתמול" : `לפני ${Math.floor(minutes / 1440)} ימים`;
}

async function api(path, method = "GET", body) {
  let answer;
  try {
    const response = await fetch(`/api/${path}`, {method, headers: {"X-HireFlow": "1", "Content-Type": "application/json"},
      body: body && JSON.stringify(body)});
    answer = await response.json();
  } catch {
    throw new Error("הדף לא מחובר. בקשי מ-Claude לפתוח שוב את HireFlow, או לחצי לחיצה כפולה על הקובץ HireFlow.cmd.");
  }
  if (!answer.ok) throw new Error(ERRORS[answer.error?.code] || answer.error?.message || "הפעולה לא הצליחה.");
  return answer.data;
}

function toast(text, color = "mint") {
  const el = h("div", {class: `toast c-${color}`}, text);
  $("toasts").append(el);
  while ($("toasts").children.length > 2) $("toasts").firstChild.remove();
  setTimeout(() => el.remove(), 5000);
}

async function attempt(action) {
  try { return await action(); } catch (error) { toast(error.message, "pink"); }
}

async function copy(text, done) {
  await attempt(async () => {
    try { await navigator.clipboard.writeText(text); } catch { throw new Error("ההעתקה נחסמה בדפדפן."); }
    toast(done);
  });
}

function celebrate() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (let i = 0; i < 70; i++) {
    const bit = h("i", {class: "bit"});
    bit.style.background = `var(--${["yellow", "pink", "sky", "mint"][i % 4]})`;
    bit.style.left = `${Math.random() * 100}vw`;
    document.body.append(bit);
    bit.animate([{transform: "translateY(-30px)"}, {transform: `translate(${Math.random() * 160 - 80}px,105vh) rotate(${Math.random() * 900}deg)`}],
      {duration: 1800 + Math.random() * 1500, easing: "cubic-bezier(.3,.2,.7,1)"}).onfinish = () => bit.remove();
  }
}

// ---------- checking the real sites ----------
function progress(text, part) {
  $("progress").hidden = !text;
  $("progress-text").textContent = text || "";
  $("progress-bar").style.width = `${(part || 0) * 100}%`;
}

async function scanAll() {
  if (busy) return;
  busy = true;
  let found = 0, closed = 0, failed = 0, total = 0;
  progress("מתחילה לבדוק את אתרי החברות…");
  await attempt(async () => {
    for (let round = 0; round < 40; round++) {
      const result = await api("scan", "POST");
      found += result.new_jobs; closed += result.closed_jobs; failed += result.failed.length;
      total ||= result.companies_scanned + result.failed.length + result.remaining;
      if (!result.remaining) break;
      progress(`נשארו ${result.remaining} חברות. עד עכשיו ${count(found, "משרה חדשה אחת", "משרות חדשות")}.`, 1 - result.remaining / total);
    }
    toast(total ? `הסריקה הסתיימה: ${count(found, "משרה חדשה אחת", "משרות חדשות")}, ${count(closed, "אחת נסגרה", "נסגרו")}${failed ? `, ${failed} אתרים לא ענו` : ""}.`
      : "כל החברות נבדקו בשעה האחרונה, אין מה לעדכן.");
  });
  progress();
  busy = false;
  render();
}

async function scanCompany(company, button) {
  button.disabled = true;
  await attempt(async () => {
    toast(`בודקת עכשיו את האתר של ${company.name}…`, "sky");
    const result = await api(`companies/${company.id}/scan`, "POST");
    if (result.failed.length) throw new Error(`האתר של ${company.name} לא ענה. המשרות השמורות לא השתנו.`);
    toast(`${company.name} מעודכנת: ${count(result.new_jobs, "משרה חדשה אחת", "חדשות")}, ${count(result.closed_jobs, "אחת נסגרה", "נסגרו")}.`);
  });
  button.disabled = false;
  render();
}

async function checkJob(job, button) {
  button.disabled = true;
  button.textContent = "בודקת באתר…";
  await attempt(async () => {
    const result = await api(`jobs/${job.id}/check`, "POST");
    if (!result.checked) throw new Error("האתר לא ענה, אז לא ידוע אם היא עדיין פתוחה. פתחי את הקישור.");
    if (result.job.is_open) toast(`פתוחה! נבדק ממש עכשיו באתר של ${job.company}.`);
    else toast("המשרה כבר לא מופיעה באתר, סימנתי אותה כסגורה.", "pink");
  });
  render();
}

// ---------- pieces of a job ----------
function circle(animate) {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), path = document.createElementNS(ns, "path");
  svg.setAttribute("viewBox", "0 0 100 40"); svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", `circled${animate ? " draw" : ""}`); svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", "M62 3C30-1 3 6 2 20s28 19 56 17 42-10 40-20S74 1 40 5"); path.setAttribute("pathLength", "1");
  svg.append(path);
  return svg;
}

const isStale = job => job.is_open && job.check_again_before_applying;
const jobLink = job => h("a", {class: "title", href: `#jobs/${job.id}`, dir: "auto"}, job.title, job.is_favorite && circle());
const skillList = skills => skills.length > 0 && h("div", {class: "skills", "aria-label": "מקורות החיים שלך"},
  skills.slice(0, 6).map(s => h("mark", {class: "ltr"}, s)));
const jobCard = (job, cls) => h("article", {class: `${cls}${isStale(job) ? " stale" : ""}`}, jobLink(job),
  h("p", {class: "meta where"}, h("bdi", {class: "firm-name"}, job.company), h("bdi", {}, job.location || "")),
  needs(job) && h("p", {class: "needs"}, needs(job)),
  job.my_status && h("p", {}, h("span", {class: "hl c-sky"}, STATUS[job.my_status])), skillList(job.skills || []));

function highlighted(text, skills) {
  if (!skills.length) return [text];
  const names = [...skills].sort((a, b) => b.length - a.length)
    .map(s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\\\.js$/i, "(?:\\.?js)?"));
  return text.split(new RegExp(`(?<![\\w+#.])((?:${names.join("|")})s?)(?![\\w+#])`, "gi"))
    .map((part, i) => i % 2 ? h("mark", {}, part) : part);
}

const empty = (title, text, action) => h("div", {class: "empty"}, h("h2", {}, title), h("p", {}, text), action);

// ---------- screens ----------
function setFilters(changes) {
  Object.assign(filters, {text: "", location: "", company_id: "", for_me: false, entry_level: false, favorites: false, days: "", sort: "match"}, changes);
  shown = 30;
}

function openJobs(changes) {
  setFilters(changes);
  if (location.hash === "#jobs") render(); else location.hash = "jobs";
}

async function home() {
  const [data, best] = await Promise.all([api("summary"), api("jobs?for_me=true&limit=8")]);
  const hour = new Date().getHours();
  const hello = hour < 5 ? "לילה טוב" : hour < 12 ? "בוקר טוב" : hour < 18 ? "צהריים טובים" : "ערב טוב";
  const go = (text, color, changes) => h("a", {href: "#jobs", class: `hl c-${color}`, onclick: e => { e.preventDefault(); openJobs(changes); }}, text);
  const lead = h("h1", {class: "lead"}, `${hello}${data.name ? `, ${data.name}` : ""}. `,
    go(count(data.for_me, "משרה אחת מתאימה", "משרות מתאימות"), "yellow", {for_me: true}), " לך, מתוך ",
    go(count(data.open_jobs, "משרה אחת", "משרות"), "sky", {}), ". ",
    data.favorites ? ["סימנת ", go(count(data.favorites, "אחת", "מהן"), "pink", {favorites: true}), ". "] : null,
    data.applications ? ["הגשת ", h("a", {href: "#apps", class: "hl c-mint"}, count(data.applications, "מועמדות אחת", "מועמדויות")), "."] : null);
  return [lead,
    h("div", {class: "fresh"},
      h("p", {}, h("b", {}, data.last_scan ? `הבדיקה האחרונה באתרים: ${ago(data.last_scan)}. ` : "עוד לא נבדקו אתרים. "),
        "רוצה לדעת מה קורה ממש ברגע זה? לחצי על שם של חברה, או על ״לבדוק עכשיו״ בתוך משרה."),
      h("button", {class: "btn main", onclick: scanAll, disabled: busy}, "לבדוק את כל החברות")),
    h("div", {class: "front"},
      h("section", {}, h("h2", {}, "הכי מתאימות לקורות החיים שלך"),
        best.jobs.length ? h("div", {class: "ads"}, best.jobs.map(j => jobCard(j, "ad")))
          : empty("אין כרגע משרות מתאימות", "בדיקה של כל החברות תביא את מה שפורסם באתרים.")),
      h("aside", {class: "side"},
        h("section", {}, h("h2", {}, "ראיונות קרובים"), data.interviews.length
          ? h("ul", {}, data.interviews.map(i => h("li", {}, h("button", {class: "link", onclick: () => openApplication(i.application_id)}, h("bdi", {}, i.company)), h("div", {}, dateTime(i.scheduled_at)))))
          : h("p", {class: "meta"}, "כשייקבע ראיון, הוא יופיע כאן.")),
        h("section", {}, h("h2", {}, "כדאי לשלוח תזכורת"), data.follow_ups.length
          ? h("ul", {}, data.follow_ups.map(a => h("li", {}, h("button", {class: "link", onclick: () => openApplication(a.id)}, h("bdi", {}, a.company)), h("div", {}, `${a.days_waiting} ימים בלי שינוי`))))
          : h("p", {class: "meta"}, "אף חברה לא מתעכבת יותר משבוע.")))),
  ];
}

async function jobsScreen(id) {
  const query = new URLSearchParams({limit: shown});
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
  const [found, job] = await Promise.all([api(`jobs?${query}`), id ? api(`jobs/${id}`) : null]);
  if (filters.company_id && found.jobs.length) companyName = found.jobs[0].company;
  const change = (key, value) => { filters[key] = value; shown = 30; render(); };
  const check = (key, text) => h("label", {class: "check"}, h("input", {type: "checkbox", checked: filters[key], onchange: e => change(key, e.target.checked)}), text);
  const select = (key, options, label) => {
    const el = h("select", {"aria-label": label, onchange: e => change(key, e.target.value)}, options.map(([v, t]) => h("option", {value: v}, t)));
    if (filters[key] && !options.some(([v]) => v === filters[key])) el.append(h("option", {value: filters[key]}, key === "days" ? `נמצאו ב-${filters[key]} הימים האחרונים` : filters[key]));
    el.value = filters[key];
    return el;
  };
  let timer;
  const bar = h("form", {class: "filters", onsubmit: e => e.preventDefault()},
    h("input", {type: "search", id: "search", placeholder: "חיפוש תפקיד, חברה או מילה", "aria-label": "חיפוש", value: filters.text,
      oninput: e => { filters.text = e.target.value; clearTimeout(timer); timer = setTimeout(() => { shown = 30; render(); }, 350); }}),
    select("location", [["", "כל הארץ"], ["center", "המרכז"], ["ירושלים", "ירושלים"], ["תל אביב", "תל אביב"], ["הרצליה", "הרצליה"], ["רמת גן", "רמת גן"], ["פתח תקווה", "פתח תקווה"], ["חיפה", "חיפה"], ["באר שבע", "באר שבע"]], "מקום"),
    select("days", [["", "מכל הזמנים"], ["1", "נמצאו היום"], ["7", "נמצאו השבוע"]], "מתי נמצאו"),
    select("sort", [["match", "הקרובות אליי קודם"], ["new", "החדשות קודם"]], "סדר"),
    check("for_me", "מתאימות לי"), check("entry_level", "סטודנט וג׳וניור"), check("favorites", "רק המסומנות"),
    filters.company_id && h("button", {type: "button", class: "link", onclick: () => change("company_id", "")}, `רק ${companyName || "חברה אחת"}, להציג את כולן`));
  const list = h("div", {}, h("p", {class: "meta"}, count(found.total, "משרה אחת", "משרות")),
    found.jobs.map(j => { const row = jobCard(j, `row${j.id === Number(id) ? " on" : ""}`); return row; }),
    found.total > found.jobs.length && h("button", {class: "btn", onclick: () => { shown = Math.min(100, shown + 35); render(); }, disabled: shown >= 100},
      shown >= 100 ? "כדי לראות עוד, צמצמי את החיפוש" : "עוד משרות"),
    !found.total && empty("לא נמצאו משרות", "נסי להוריד סינון, או לבדוק שוב את אתרי החברות."));
  return [bar, h("div", {class: "split"}, list, job ? detail(job)
    : h("div", {class: "empty"}, h("h2", {}, "בחרי משרה מהרשימה"), h("p", {}, "הפרטים יופיעו כאן. מילים שמופיעות גם בקורות החיים שלך מודגשות בצהוב. משרה דהויה לא נבדקה באתר ביממה האחרונה.")))];
}

const lines = (title, items, cls) => items.length > 0 && h("section", {class: cls}, h("h2", {}, title), h("ul", {}, items.map(x => h("li", {}, x))));

function brief(job, ask) {
  if (job.brief) return h("div", {class: "brief"}, job.brief.about && h("section", {}, h("h2", {}, "תקציר המשרה"), h("p", {}, job.brief.about)),
    lines("מה חייבים", job.brief.must), lines("מה נותן יתרון", job.brief.advantage),
    lines("מה לשנות בקורות החיים למשרה הזאת", job.brief.cv_changes, "cv"));
  const {facts, raise_up, missing} = job.quick || {facts: [], raise_up: [], missing: []};
  return h("div", {class: "brief"},
    h("section", {}, h("h2", {}, "תקציר המשרה"), h("dl", {}, facts.map(f => [h("dt", {}, f.label), h("dd", {}, f.text)])),
      h("p", {class: "small"}, "תקציר אוטומטי לפי מילים שכתובות במודעה, ולכן הוא יכול לפספס.")),
    lines("מה לשנות בקורות החיים למשרה הזאת", [
      raise_up.length > 0 && `להעלות לראש המיומנויות: ${raise_up.join(", ")}`,
      missing.length > 0 && `כתוב במודעה ולא בקורות החיים שלך: ${missing.join(", ")}. להוסיף רק מה שאת באמת מכירה.`,
    ].filter(Boolean), "cv"),
    h("div", {class: "actions"}, h("button", {class: "btn", onclick: () => copy(`תשתמש ב-HireFlow. קרא את ${ask} ואת קורות החיים שלי, ושמור למשרה תקציר בעברית: על המשרה, דרישות חובה, יתרונות, ומה לשנות בקורות החיים.`, "הבקשה הועתקה. הדביקי אותה ב-Claude.")}, "לתקציר מלא מ-Claude")));
}

const needs = job => job.brief?.must.length ? job.brief.must.slice(0, 3).join("; ")
  : (job.quick?.facts || []).filter(f => ["ניסיון", "תואר"].includes(f.label)).map(f => `${f.label}: ${f.text}`).join("; ");

function detail(job) {
  const seen = ago(job.last_seen_on_site);
  const company = {id: job.company_id, name: job.company};
  const state = !job.is_open ? h("p", {class: "state closed"}, h("b", {}, "נסגרה. "), "היא כבר לא מופיעה באתר החברה.")
    : h("p", {class: `state${isStale(job) ? " old" : ""}`}, h("b", {}, seen ? `פתוחה, נראתה באתר ${seen}. ` : "נשמרה ידנית, לא נבדקה באתר. "),
      job.can_scan ? "רוצה תשובה נכונה לשנייה הזאת? לחצי ״לבדוק עכשיו״." : "כדי לוודא, פתחי את הקישור.");
  const mark = h("button", {class: "btn", "aria-pressed": String(job.is_favorite), onclick: () => attempt(async () => {
    await api(`jobs/${job.id}/favorite`, "POST", {value: !job.is_favorite}); await render(); if (!job.is_favorite) document.querySelector(".detail .circled")?.classList.add("draw");
  })}, job.is_favorite ? "להוריד סימון" : "לסמן");
  const ask = `משרה מספר ${job.id} (${job.title}, ${job.company})`;
  return h("article", {class: "detail"},
    h("h1", {}, h("bdi", {class: "title"}, job.title, job.is_favorite && circle())),
    h("p", {class: "where"}, job.can_scan ? h("button", {class: "link", title: "לבדוק עכשיו את כל המשרות של החברה", onclick: e => scanCompany(company, e.currentTarget)}, h("bdi", {}, job.company)) : h("bdi", {}, job.company),
      h("bdi", {}, job.location || "")),
    state,
    h("div", {class: "actions"}, job.can_scan && h("button", {class: "btn main", onclick: e => checkJob(job, e.currentTarget)}, "לבדוק עכשיו"),
      outside(job.url, "למשרה באתר", "btn"), mark,
      job.application_id ? h("button", {class: "btn", onclick: () => openApplication(job.application_id)}, STATUS[job.my_status]) : h("button", {class: "btn", onclick: () => applyDialog(job)}, "הגשתי")),
    brief(job, ask),
    job.skills.length > 0 && h("p", {}, "מקורות החיים שלך: ", job.skills.map(s => [h("mark", {class: "ltr"}, s), " "])),
    job.description ? h("details", {open: !job.brief}, h("summary", {}, "המודעה המלאה"), h("div", {class: "desc"}, highlighted(job.description, job.skills))) : h("p", {class: "desc"}, "התיאור לא נשמר אצלנו. הוא מופיע באתר החברה."),
    h("div", {class: "ask"}, h("p", {}, "להמשיך עם Claude? העתיקי בקשה מוכנה והדביקי אותה בשיחה:"),
      h("div", {class: "actions"},
        h("button", {class: "btn", onclick: () => copy(`תשתמש ב-HireFlow. קרא את ${ask} ואת קורות החיים שלי, ותגיד לי בכנות מה מתאים, מה חסר והאם כדאי להגיש.`, "הבקשה הועתקה. הדביקי אותה ב-Claude.")}, "האם היא מתאימה לי?"),
        h("button", {class: "btn", onclick: () => copy(`תשתמש ב-HireFlow ותכין לי ערכת הגשה עבור ${ask}.`, "הבקשה הועתקה. הדביקי אותה ב-Claude.")}, "להכין ערכת הגשה"))));
}

async function appsScreen() {
  const all = await api("applications");
  const head = h("div", {class: "head"}, h("div", {}, h("h1", {}, "המועמדויות שלי"), h("p", {}, "גררי פתק לעמודה אחרת כשמשהו מתקדם, או לחצי עליו לפרטים. כל שינוי נשמר בהיסטוריה.")));
  if (!all.length) return [head, empty("עוד לא נרשמה מועמדות", "אחרי שהגשת באתר של חברה, לחצי ״הגשתי״ בתוך המשרה והיא תופיע כאן.", h("a", {class: "btn main", href: "#jobs"}, "לבחור משרה"))];
  return [head, h("div", {class: "board"}, LANES.map(lane => {
    const items = all.filter(a => lane.has.includes(a.status));
    return h("section", {class: "lane", ondragover: e => { e.preventDefault(); e.currentTarget.classList.add("over"); },
      ondragleave: e => e.currentTarget.classList.remove("over"),
      ondrop: e => { e.preventDefault(); e.currentTarget.classList.remove("over");
        const item = all.find(a => a.id === Number(e.dataTransfer.getData("text/plain"))); if (item && !lane.has.includes(item.status)) setStatus(item.id, lane.drop); }},
      h("h2", {}, lane.name, h("span", {}, items.length)),
      items.map(a => h("button", {class: `slip c-${lane.color}`, draggable: "true", ondragstart: e => e.dataTransfer.setData("text/plain", a.id), onclick: () => openApplication(a.id)},
        h("b", {}, h("bdi", {}, a.company)), h("bdi", {}, a.title), h("small", {}, `${STATUS[a.status]}, ${date(a.status_since)}`), !a.job_is_open && h("small", {}, "המשרה ירדה מהאתר"))));
  }))];
}

async function setStatus(id, status) {
  await attempt(async () => {
    await api(`applications/${id}/status`, "POST", {status});
    toast(`עודכן: ${STATUS[status]}.`);
    if (["offer", "accepted"].includes(status)) celebrate();
  });
  render();
}

async function companiesScreen() {
  const all = await api("companies");
  const list = h("div", {class: "index"});
  const draw = text => list.replaceChildren(...all.filter(c => c.name.toLowerCase().includes(text.trim().toLowerCase())).map(c => h("div", {class: "firm"},
    c.can_scan ? h("button", {class: "title", onclick: e => scanCompany(c, e.currentTarget)}, h("bdi", {}, c.name)) : h("span", {class: "title"}, h("bdi", {}, c.name)),
    h("div", {class: "meta"}, c.jobs > 0 && h("button", {class: "link", onclick: () => { companyName = c.name; openJobs({company_id: String(c.id)}); }}, count(c.jobs, "משרה אחת", "משרות")),
      c.entry_level > 0 && h("span", {class: "hl"}, `${c.entry_level} למתחילות`), outside(c.careers_url, "לאתר"),
      h("span", {}, c.can_scan ? (c.last_scan ? `נבדקה ${ago(c.last_scan)}` : "עוד לא נבדקה") : "בודקים ידנית באתר")))));
  draw("");
  return [h("div", {class: "head"}, h("div", {}, h("h1", {}, "חברות"), h("p", {}, "לחצי על שם של חברה, והמשרות שלה ייבדקו באתר ממש עכשיו.")),
    h("div", {class: "actions"}, h("input", {type: "search", placeholder: "חיפוש חברה", "aria-label": "חיפוש חברה", oninput: e => draw(e.target.value)}),
      h("button", {class: "btn", onclick: scheduleDialog}, "לתזמן חיפוש חברות חדשות"),
      h("button", {class: "btn main", onclick: scanAll, disabled: busy}, "לבדוק את כל החברות"))), list];
}

async function kitsScreen() {
  const all = await api("kits");
  const head = h("div", {class: "head"}, h("div", {}, h("h1", {}, "ערכות הגשה"), h("p", {}, "Claude כותב אותן, ואת בודקת ושולחת. שום דבר לא נשלח מכאן.")));
  if (!all.length) return [head, empty("עוד אין ערכות", "פתחי משרה שמעניינת אותך ולחצי ״להכין ערכת הגשה״. הבקשה תועתק, ותוכלי להדביק אותה ב-Claude.", h("a", {class: "btn main", href: "#jobs"}, "לבחור משרה"))];
  return [head, all.map(k => h("article", {class: "kit"},
    h("div", {}, h("h2", {}, h("bdi", {}, k.title)), h("p", {class: "meta"}, h("bdi", {}, k.company), `, גרסה ${k.version}, ${date(k.created_at)}`),
      h("div", {class: "actions", style: null}, h("a", {class: "btn main", href: `/api/kits/${k.id}/resume`}, "קורות חיים ב-Word"), h("a", {class: "btn", href: `#jobs/${k.job_id}`}, "למשרה"))),
    h("div", {}, h("h3", {}, "הודעה למגייסת"), h("p", {class: "text"}, k.recruiter_message), h("button", {class: "link", onclick: () => copy(k.recruiter_message, "ההודעה הועתקה.")}, "להעתיק את ההודעה"),
      h("h3", {}, "מה מתאים ומה חסר"), h("p", {class: "text"}, k.match_summary))))];
}

// ---------- dialogs ----------
function openDialog(...content) {
  $("dialog").replaceChildren(...content.flat().filter(Boolean));
  if (!$("dialog").open) $("dialog").showModal();
}
const closeDialog = () => $("dialog").close();
const field = (label, input) => h("label", {class: "field"}, label, input);
const values = form => Object.fromEntries([...new FormData(form)].filter(([, v]) => v));

function applyDialog(job) {
  const today = new Date().toLocaleDateString("en-CA");
  openDialog(h("h2", {}, "הגשת מועמדות?"), h("p", {}, h("bdi", {}, job.title), ", ", h("bdi", {}, job.company)),
    h("p", {class: "meta"}, "זה רק רישום אצלך. שום דבר לא נשלח לחברה."),
    h("form", {onsubmit: e => { e.preventDefault(); const body = {...values(e.target), job_id: job.id}; attempt(async () => {
      await api("applications", "POST", body); closeDialog(); toast("נרשם. בהצלחה!"); render(); }); }},
      field("מתי הגשת", h("input", {type: "date", name: "applied_on", value: today, max: today, required: true})),
      field("איך", h("input", {name: "method", placeholder: "אתר החברה, מייל, חברה מביאה חברה"})),
      field("איש או אשת קשר", h("input", {name: "contact"})),
      h("div", {class: "actions"}, h("button", {class: "btn main"}, "לרשום שהגשתי"), h("button", {type: "button", class: "btn", onclick: closeDialog}, "ביטול"))));
}

// The page cannot schedule by itself: Claude does. It prepares the request, and the user pastes it in Claude.
const WEEKDAYS = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"];
function scheduleRequest({often, day, weekday, time}) {
  const existing = "אם כבר יש לי משימה מתוזמנת לחיפוש חברות חדשות, ";
  if (often === "stop") return `${existing}כבה אותה בלי למחוק אותה, ואשר לי שהיא כבויה.`;
  const search = "חפש באינטרנט חברות בכל הארץ שעוד לא נמצאות ברשימה שלי ב-HireFlow, ושיש להן משרות סטודנט או ג'וניור שמתאימות לי. "
    + "הצג עד 15 חברות: תחום, אזור, למה החברה רלוונטית וקישור לדף הקריירה. אל תגיש מועמדות ואל תוסיף חברות בלי לשאול אותי.";
  const list = "קודם קרא את הרשימה העדכנית עם list_companies";
  if (often === "once") return `${search}\n${list}. זה חיפוש חד-פעמי עכשיו, בלי לתזמן.`;
  const when = often === "week" ? `בכל שבוע, ביום ${WEEKDAYS[weekday]} בשעה ${time}` : `בכל חודש, ב-${day} בחודש בשעה ${time}`;
  return `תזמן לי משימה קבועה ${when}, לפי שעון ישראל.\nמה המשימה עושה: ${search}\n${list}, ושמור אותה בתוך המשימה.\n${existing}עדכן אותה ואל תיצור עוד אחת.`;
}

function scheduleDialog() {
  const day = field("באיזה יום בחודש", h("select", {name: "day"}, Array.from({length: 28}, (_, i) => h("option", {value: String(i + 1), selected: i === 2}, String(i + 1)))));
  const weekday = field("באיזה יום בשבוע", h("select", {name: "weekday"}, WEEKDAYS.map((name, i) => h("option", {value: String(i)}, `יום ${name}`))));
  const time = field("באיזו שעה", h("input", {type: "time", name: "time", value: "11:17", required: true}));
  const show = often => { day.hidden = often !== "month"; weekday.hidden = often !== "week"; time.hidden = !["month", "week"].includes(often); };
  const often = h("select", {name: "often", onchange: e => show(e.target.value)}, h("option", {value: "month"}, "פעם בחודש"), h("option", {value: "week"}, "פעם בשבוע"),
    h("option", {value: "once"}, "פעם אחת, עכשיו"), h("option", {value: "stop"}, "לעצור את החיפוש הקבוע"));
  show("month");
  openDialog(h("h2", {}, "חיפוש חברות חדשות"), h("p", {}, "Claude יחפש באינטרנט חברות שעוד אין לך ברשימה, ושיש להן משרות שמתאימות לך."),
    h("form", {onsubmit: async e => { e.preventDefault(); const text = scheduleRequest(values(e.target)); await copy(text, "הבקשה הועתקה. הדביקי אותה ב-Claude ושלחי."); closeDialog(); }},
      field("כל כמה זמן", often), day, weekday, time,
      h("p", {class: "small"}, "הכפתור מעתיק בקשה מוכנה. התזמון ייקבע רק אחרי שתדביקי אותה ב-Claude ותשלחי."),
      h("div", {class: "actions"}, h("button", {class: "btn main"}, "להעתיק את הבקשה"), h("button", {type: "button", class: "btn", onclick: closeDialog}, "ביטול"))));
}

async function openApplication(id) {
  const a = await attempt(() => api(`applications/${id}`));
  if (!a) return;
  const status = h("select", {onchange: async e => { await setStatus(id, e.target.value); openApplication(id); }}, Object.entries(STATUS).map(([v, t]) => h("option", {value: v}, t)));
  status.value = a.status;
  openDialog(h("h2", {}, h("bdi", {}, a.title)), h("p", {}, h("bdi", {}, a.company), `, הוגשה ב-${date(a.applied_on)}${a.method ? ` דרך ${a.method}` : ""}`),
    a.contact && h("p", {}, `איש קשר: ${a.contact}`), a.notes && h("p", {class: "text"}, a.notes), field("סטטוס", status),
    h("section", {}, h("h3", {}, "מה קרה עד עכשיו"), h("ol", {class: "history"}, a.history.map(x => h("li", {}, `${STATUS[x.status]}, ${date(x.changed_on)}${x.note ? `. ${x.note}` : ""}`)))),
    h("section", {}, h("h3", {}, "ראיונות"), a.interviews.map(i => h("p", {class: "text"}, h("b", {}, dateTime(i.scheduled_at)), i.notes ? `\n${i.notes}` : "", i.questions ? `\nשאלות: ${i.questions}` : "")),
      h("form", {onsubmit: e => { e.preventDefault(); const body = values(e.target); attempt(async () => { await api(`applications/${id}/interviews`, "POST", body); toast("הראיון נשמר."); render(); openApplication(id); }); }},
        field("מועד", h("input", {type: "datetime-local", name: "scheduled_at", required: true})), field("הערות", h("input", {name: "notes", placeholder: "כתובת, קישור, שם המראיינת"})),
        h("div", {class: "actions"}, h("button", {class: "btn"}, "להוסיף ראיון")))),
    h("section", {class: "actions"}, h("button", {class: "btn main", onclick: closeDialog}, "סגירה"), h("a", {class: "btn", href: `#jobs/${a.job_id}`, onclick: closeDialog}, "למשרה"),
      h("button", {class: "link", onclick: () => confirm("למחוק את הרישום ואת כל ההיסטוריה שלו? אי אפשר לשחזר.") && attempt(async () => { await api(`applications/${id}`, "DELETE"); closeDialog(); toast("הרישום נמחק."); render(); })}, "נרשמה בטעות, למחוק")));
}

// ---------- drawing the page ----------
let turn = 0;
async function render() {
  // Claude opens addresses such as #jobs?company_id=5. Take the filters once, then the user is free to change them.
  const [place, wanted] = location.hash.slice(1).split("?");
  if (wanted) {
    const changes = Object.fromEntries([...new URLSearchParams(wanted)].filter(([key]) => key in filters));
    setFilters({...changes, for_me: changes.for_me === "true", entry_level: changes.entry_level === "true", favorites: changes.favorites === "true"});
    history.replaceState(null, "", `#${place}`);
  }
  const [page, id] = place.split("/");
  const mine = ++turn;
  if (page === "apps" && id) { history.replaceState(null, "", "#apps"); openApplication(Number(id)); }
  const current = PAGES[page] ? page : "home";
  $("nav").replaceChildren(...Object.entries(PAGES).map(([key, name]) => h("a", {href: `#${key}`, "aria-current": key === current && "page"}, name)));
  document.title = current === "home" ? "HireFlow" : `${PAGES[current]} | HireFlow`;
  try {
    version = (await api("state")).version;  // first, so that a change during the drawing is not missed
    const content = await {home, jobs: () => jobsScreen(id), apps: appsScreen, companies: companiesScreen, kits: kitsScreen}[current]();
    if (mine !== turn) return;
    const typing = document.activeElement?.id === "search" ? document.activeElement.selectionStart : null;
    $("main").replaceChildren(...content.flat().filter(Boolean));
    if (typing !== null && $("search")) { $("search").focus(); $("search").setSelectionRange(typing, typing); }
  } catch (error) {
    version = null;  // so the page keeps trying
    if (mine === turn) $("main").replaceChildren(empty("הנתונים לא נטענו", error.message, h("button", {class: "btn main", onclick: render}, "לנסות שוב")));
  }
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("theme").textContent = theme === "dark" ? "מצב יום" : "מצב לילה";
  try { localStorage.setItem("theme", theme); } catch { /* the page works without it */ }
}

addEventListener("hashchange", () => { render(); if (!location.hash.startsWith("#jobs/") || innerWidth <= 1000) scrollTo(0, 0); });
$("theme").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
$("today").textContent = new Date().toLocaleDateString("he-IL", {weekday: "long", day: "numeric", month: "long"});
let saved = null;
try { saved = localStorage.getItem("theme"); } catch { /* first visit */ }
setTheme(saved || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
render();

// When Claude saves something or shows something, the page follows by itself.
async function follow() {
  const free = !document.hidden && !$("dialog").open;
  let state;
  try { state = await api(`state?visible=${free ? 1 : 0}`); } catch { version = null; return; }  // closed: keep trying
  if (code && state.code !== code) return location.reload();  // HireFlow was updated
  code = state.code;
  const show = seen === null ? state.just_now && state.seq > 0 : state.seq > seen;
  if (!free) return;  // later, when the user comes back
  seen = state.seq;
  if (show && location.hash !== `#${state.place}`) { location.hash = state.place; return; }
  if (state.version !== version && !busy) render();
}
setInterval(follow, 2000);
document.addEventListener("visibilitychange", () => document.hidden || follow());
follow();
