"use strict";
const el = id => document.getElementById(id);
const lines = text => text.split("\n").filter(Boolean);
const node = (tag, text, className) => {
  const item = document.createElement(tag);
  item.textContent = text;
  if (className) item.className = className;
  return item;
};
let weeks = [], current, editing;
async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || "API returned HTTP " + response.status);
  }
  return response.json();
}
function list(title, text) {
  const section = node("section", "");
  const items = node("ul", "");
  lines(text).forEach(line => items.append(node("li", line)));
  section.append(node("h3", title), items);
  if (!items.children.length) section.append(node("small", "No entries yet."));
  return section;
}
function draw() {
  el("count").textContent = weeks.length;
  for (const key of ["topics", "labs"]) {
    el(key + "Count").textContent = weeks.reduce((sum, w) => sum + lines(w[key]).length, 0);
  }
  const query = el("search").value.trim().toLowerCase();
  const visible = weeks.filter(w => ["Week " + w.week, w.title, w.topics, w.labs].join(" ").toLowerCase().includes(query));
  const selected = visible.find(w => w.week === current) || visible[0];
  current = selected?.week;
  el("archive").replaceChildren();
  for (const w of visible) {
    const b = node("button", "", "week");
    b.append(node("small", "WEEK " + w.week), node("span", w.title));
    b.setAttribute("aria-current", String(current === w.week));
    b.onclick = () => { current = w.week; draw(); };
    el("archive").append(b);
  }
  const detail = el("detail");
  detail.replaceChildren();
  if (!selected) { detail.textContent = "No matching weeks."; return; }
  const feature = node("div", "", "feature");
  const edit = node("button", "Edit update");
  edit.onclick = () => openEditor(selected);
  const remove = node("button", "Delete week", "delete");
  remove.onclick = async () => {
    if (!confirm("Delete Week " + selected.week + " (" + selected.title + ")?")) return;
    remove.disabled = true;
    try {
      await request("/api/weeks/" + selected.week, {method: "DELETE"});
      await refresh();
      el("status").textContent = "Week " + selected.week + " deleted.";
    } catch (error) {
      el("status").textContent = error.message;
      remove.disabled = false;
    }
  };
  const actions = node("div", "", "actions");
  actions.append(edit, remove);
  feature.append(node("div", "WEEK " + current + (selected.sample ? " / SAMPLE ENTRY" : ""), "kicker"), node("h2", selected.title), actions);
  const cards = node("div", "", "lists");
  cards.append(list("Studied topics", selected.topics), list("Practicals done", selected.labs));
  detail.append(feature, cards);
}
function openEditor(w) {
  editing = Boolean(w);
  el("entry").reset();
  el("formtitle").textContent = editing ? "Edit week" : "Add week";
  el("num").value = w?.week ?? (Math.max(0, ...weeks.map(item => item.week)) + 1);
  el("num").disabled = editing;
  for (const key of ["title", "topics", "labs"]) el(key).value = w?.[key] || "";
  el("error").textContent = "";
  el("editor").showModal();
}
async function refresh() {
  weeks = await request("/api/weeks");
  draw();
}
el("add").disabled = true;
el("add").onclick = () => openEditor();
el("close").onclick = () => el("editor").close();
el("search").oninput = draw;
el("entry").onsubmit = async event => {
  event.preventDefault();
  const week = Number(el("num").value);
  if (!editing && weeks.some(w => w.week === week)) {
    el("error").textContent = "That week already exists. Select it and choose Edit update.";
    return;
  }
  el("save").disabled = true;
  try {
    const body = Object.fromEntries(["title", "topics", "labs"].map(key => [key, el(key).value]));
    await request("/api/weeks/" + week, { method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body) });
    current = week;
    el("search").value = "";
    await refresh();
    el("editor").close();
    el("status").textContent = "Week " + week + " saved.";
  } catch (error) { el("error").textContent = error.message; }
  finally { el("save").disabled = false; }
};
refresh().then(() => { el("add").disabled = false; }).catch(error => {
  el("status").textContent = "Could not load journal. " + error.message + ". Refresh after restoring the API.";
});

el("import").onclick = () => {
  el("importForm").reset();
  el("importError").textContent = "";
  el("importDialog").showModal();
};
el("cancelImport").onclick = () => el("importDialog").close();
el("importForm").onsubmit = async event => {
  event.preventDefault();
  const file = el("workbook").files[0];
  if (!file || !file.name.toLowerCase().endsWith(".xlsx") || file.size > 1048576) {
    el("importError").textContent = "Choose an .xlsx file up to 1 MiB.";
    return;
  }
  el("submitImport").disabled = true;
  try {
    const result = await request("/api/weeks/import", {method: "POST", body: file});
    el("search").value = "";
    await refresh();
    el("importDialog").close();
    el("status").textContent = "Imported " + result.imported + " week(s).";
  } catch (error) { el("importError").textContent = error.message; }
  finally { el("submitImport").disabled = false; }
};
