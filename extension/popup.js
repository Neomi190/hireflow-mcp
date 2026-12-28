"use strict";
const SERVER = "http://127.0.0.1:8765";
const STATUS = {applied: "הוגשה", waiting: "ממתינה לתשובה", phone_screen: "שיחה ראשונה", home_assignment: "מבחן בית",
  technical_interview: "ראיון מקצועי", further_interview: "ראיון נוסף", offer: "הצעת עבודה", accepted: "התקבלתי",
  rejected: "נדחתה", withdrawn: "ביטלתי"};
const ERRORS = {ALREADY_APPLIED: "כבר רשום שהגשת למשרה הזאת.", INVALID_INPUT: "חסר פרט. מלאי תפקיד וחברה."};
const $ = id => document.getElementById(id);
const say = (text, kind = "") => { $("note").textContent = text; $("note").className = kind; };
let page = null, saved = null;

async function api(path, body) {
  let response, answer;
  try {
    response = await fetch(`${SERVER}/api/${path}`, {method: body ? "POST" : "GET",
      headers: {"X-HireFlow": "1", "Content-Type": "application/json"}, body: body && JSON.stringify(body)});
    answer = await response.json();
  } catch {
    throw new Error("HireFlow לא פועל עכשיו. לחצי לחיצה כפולה על הסמל שלו בשולחן העבודה, ופתחי שוב את התוסף.");
  }
  if (answer.ok) return answer.data;
  if (response.status === 404) throw new Error("HireFlow צריך לעבור לגרסה החדשה. לחצי לחיצה כפולה על הסמל שלו בשולחן העבודה.");
  throw new Error(ERRORS[answer.error?.code] || "השמירה לא הצליחה.");
}

async function start() {
  const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
  if (!/^https?:/.test(tab?.url || "") || tab.url.startsWith(SERVER)) return say("פתחי עמוד של משרה באתר, ואז לחצי על התוסף.", "bad");
  try {
    [{result: page}] = await chrome.scripting.executeScript({target: {tabId: tab.id}, func: readJob});
  } catch {
    return say("Chrome לא מאפשר לקרוא את העמוד הזה.", "bad");
  }
  try {
    saved = (await api(`lookup?url=${encodeURIComponent(page.url)}`)).job;
  } catch (error) {
    return say(error.message, "bad");
  }
  for (const key of ["title", "company", "location"]) $(key).value = saved?.[key] || page[key];
  $("form").hidden = false;
  if (saved?.my_status) say(`המשרה כבר שמורה. סטטוס: ${STATUS[saved.my_status]}.`, "known");
  else if (saved) say("המשרה כבר שמורה. אפשר לסמן אותה או לרשום שהגשת.", "known");
  else say(page.company ? "בדקי שהפרטים נכונים, ושמרי." : "לא מצאתי את שם החברה. מלאי אותו ושמרי.");
}

$("form").addEventListener("submit", async event => {
  event.preventDefault();
  const action = event.submitter?.dataset.action || "inbox";
  const buttons = document.querySelectorAll(".btn");
  buttons.forEach(b => { b.disabled = true; });
  try {
    const result = await api("import", {...page, title: $("title").value, company: $("company").value,
      location: $("location").value.trim() || null, action, method: action === "applied" ? new URL(page.url).hostname : null});
    saved = result.job;
    say(action === "applied" ? "נרשם שהגשת. בהצלחה!" : action === "favorite" ? "המשרה שמורה ומסומנת."
      : result.is_new ? "המשרה נשמרה." : "המשרה כבר הייתה שמורה.", "good");
  } catch (error) { say(error.message, "bad"); }
  buttons.forEach(b => { b.disabled = false; });
});

$("open").addEventListener("click", () => chrome.tabs.create({url: `${SERVER}/#${saved ? `jobs/${saved.id}` : "home"}`}));
start();
