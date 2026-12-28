// Runs inside the page, once, only after a click on the HireFlow icon. It only reads, and changes nothing.
function readJob() {
  const clean = text => (text || "").replace(/[ \t\u00a0]+/g, " ").replace(/\s*\n\s*/g, "\n").trim();
  const meta = name => document.querySelector(`meta[property="${name}"],meta[name="${name}"]`)?.content;
  const asText = html => {
    let doc = new DOMParser().parseFromString(html || "", "text/html");
    if (!doc.body.children.length && /<\w+/.test(doc.body.textContent)) doc = new DOMParser().parseFromString(doc.body.textContent, "text/html");
    doc.querySelectorAll("script,style").forEach(x => x.remove());
    doc.querySelectorAll("br,p,li,div,h1,h2,h3,h4").forEach(x => x.after("\n"));
    return clean(doc.body.textContent);
  };
  // Many sites publish the job as structured data (schema.org JobPosting).
  let posting = null;
  const search = x => {
    if (posting || !x || typeof x !== "object") return;
    if ([x["@type"]].flat().includes("JobPosting")) { posting = x; return; }
    Object.values(x).forEach(search);
  };
  document.querySelectorAll('script[type="application/ld+json"]').forEach(s => { try { search(JSON.parse(s.textContent)); } catch { /* broken data */ } });
  const place = [posting?.jobLocation].flat()[0]?.address;
  const country = place?.addressCountry?.name || place?.addressCountry;
  const company = posting?.hiringOrganization;
  const selected = clean(String(getSelection()));
  const main = document.querySelector("main,article,[role=main]") || document.body;
  return {
    url: location.href,
    title: clean(asText(posting?.title) || document.querySelector("h1")?.innerText || meta("og:title") || document.title).replace(/\n/g, " ").slice(0, 200),
    company: clean(typeof company === "string" ? company : company?.name || meta("og:site_name")).slice(0, 200),
    location: clean(typeof place === "string" ? place : [place?.addressLocality, country].filter(Boolean).join(", ")).slice(0, 200),
    // Text that the user selected wins: she knows best where the job is.
    description: (selected.length > 80 ? selected : asText(posting?.description) || clean(main.innerText)).slice(0, 20000),
  };
}
