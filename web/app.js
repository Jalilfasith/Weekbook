"use strict";
const $ = (id) => document.getElementById(id);
const n = (tag, text = "", cls = "") => {
  const e = document.createElement(tag);
  e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const lines = (s) => (s || "").split("\n").filter(Boolean);
let session = { user: null, csrf: "" },
  weeks = [],
  settings = {},
  interns = [],
  currentIntern = null,
  view = "interns",
  selectedWeek = null,
  renderVersion = 0;
const home = u => u.is_admin ? "#admin" : u.mentor ? "#resources" : u.journal_id ? "#manage/"+u.journal_id : "#profile";
const canManage = () => Boolean(currentIntern && view === "manage/" + currentIntern.id &&
  (session.user?.is_admin || session.user?.journal_id === currentIntern.id));
function anchor(text, href, cls="") {
  const a=n("a",text,cls);
  a.href=href;
  return a;
}
function welcome(main) {
  const panel=n("section","","welcome");
  const intro=n("div","","welcome-copy");
  intro.append(n("div","WEEKBOOK   /   LEARNING JOURNAL","eyebrow"),
    n("h1","Your week, in one place."),
    n("p","Record what you learned, share what you built and find your mentor’s resources."));
  const choices=n("div","","choices");
  for (const [label,desc,href] of [
    ["Mentor View","Browse published journals without signing in.","#interns"],
    ["Intern Login","Update your weeks, profile and Excel records.","#intern-login"],
    ["Admin Login","Review requests and manage the programme.","#admin-login"]]) {
    const link=anchor("",href,"choice");
    link.append(n("strong",label),n("span",desc),n("b","↗"));
    choices.append(link);
  }
  choices.append(anchor("Request an account","#register"),anchor("Mentor sign-in for sharing","#mentor-login"));
  panel.append(intro,choices);
  main.append(panel);
}
function profileEditor(main,p) {
  const f=n("form","","card narrow");
  if(p.picture) {
    const image=n("img"); image.src=p.picture; image.alt="Current photo"; image.className="avatar";
    f.append(image,button("Remove photo",async()=>{await api("/profile/photo","DELETE"); await render();},"secondary"));
  }
  const file=field(f,"photo","Public photo · PNG under 1 MiB, up to 2048 × 2048","","file");
  file.accept="image/png";
  for(const [key,label] of [["full_name","Full name"],["department","Department"],["designation","Designation"],["contact","Private contact number"],["github","Public GitHub username or profile URL"]])
    field(f,key,label,p[key],"text",key==="full_name");
  f.append(n("p","Your name, photo, department, designation and GitHub link appear in Mentor View."));
  formActions(f,"Save profile",async data=>{
    delete data.photo;
    const png=file.files[0];
    if(png && (png.type!=="image/png" || png.size>1048576)) throw new Error("Choose a PNG under 1 MiB.");
    await api("/profile","PUT",data);
    if(png) {
      try { await api("/profile/photo","PUT",png); }
      catch(e) { throw new Error("Profile saved. Photo upload failed. "+e.message); }
    }
    await render(); toast("Profile saved.");
  });
  main.append(f);
}
function reviewList(main,rows) {
  const area=card("Account requests · "+rows.length);
  if(!rows.length) area.append(n("p","No requests waiting for review."));
  for(const row of rows) {
    const item=n("div","","review");
    item.append(n("strong",row.name+" · "+row.login), n("p",row.email+" · Requested access — "+row.requested));
    for(const [action,title] of [["approve","Approve intern"],["mentor","Approve mentor"],["reject","Reject"]])
      item.append(button(title,()=>confirmAction(title+" — "+row.login+"?",async()=>{
        await api("/admin/requests/"+row.id+"/"+action,"POST");
        await render();
      }),action==="approve"?"":"secondary"));
    area.append(item);
  }
  main.append(area);
}
function showResources(main,rows) {
  heading("Resource library","Guides, videos and practice links shared with approved interns.");
  if(session.user.mentor || session.user.is_admin)
    main.append(button("Share a resource",()=>{
      const f=modal("Share a resource");
      field(f,"title","Title","","text",true);
      field(f,"url","HTTPS link","","url",true);
      field(f,"category","Topic, e.g. Docker","","text",true);
      field(f,"notes","Notes","","textarea");
      formActions(f,"Share",async data=>{
        await api("/resources","POST",data); $("modal").close(); await render();
      },true);
    }));
  const grid=n("div","","intern-grid");
  const draw=(query="")=>{
    grid.replaceChildren();
    for(const r of rows.filter(r=>[r.title,r.notes,r.category,r.full_name].join(" ").toLowerCase().includes(query.toLowerCase()))) {
      const c=card(r.title);
      const link=anchor("Open resource ↗",r.url,"button");
      link.target="_blank"; link.rel="noopener noreferrer";
      c.append(n("p",r.category+" · "+(r.full_name||"Weekbook")),n("p",r.notes),link);
      if(session.user.is_admin || r.mine) c.append(button("Remove",()=>confirmAction("Remove this link?",async()=>{
        await api("/resources/"+r.id,"DELETE"); await render();
      }),"secondary"));
      grid.append(c);
    }
    if(!grid.children.length) grid.append(n("p",query?"No matching resources.":"No links shared yet."));
  };
  searchBar("Search by topic, title or mentor",draw); main.append(grid); draw();
}
const weekPath = (suffix = "") =>
  "/interns/" + currentIntern.id + "/weeks" + suffix;
function toast(message) {
  $("toast").textContent = message;
  $("toast").classList.add("show");
  setTimeout(() => $("toast").classList.remove("show"), 6000);
}
let pendingRefresh;
async function renew() {
  if (!pendingRefresh) {
    pendingRefresh = api("/refresh", "POST", undefined, false)
      .then(value => session = value)
      .finally(() => pendingRefresh = null);
  }
  return pendingRefresh;
}
async function api(path, method = "GET", data, retry = true) {
  const headers = {};
  if (method !== "GET") headers["X-CSRF-Token"] = session.csrf;
  let body;
  if (data instanceof File) body = data;
  else if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(data);
  }
  const r = await fetch("/api" + path, { method, headers, body });
  if (r.status === 401 && path !== "/login") {
    if (retry && session.user && path !== "/logout") {
      await renew();
      return api(path, method, data, false);
    }
    session = {user:null, csrf:""};
    weeks = [];
    currentIntern = null;
    $("modal").close();
    $("main").replaceChildren();
    location.hash = "login";
  }
  if (!r.ok) {
    const e = await r.json();
    throw new Error(e.error || "Request failed.");
  }
  return r.json();
}
function button(text, action, cls = "") {
  const b = n("button", text, cls);
  b.type = "button";
  b.onclick = () =>
    Promise.resolve()
      .then(action)
      .catch((e) => toast(e.message));
  return b;
}
function heading(title, description) {
  const box = n("div", "", "page-heading");
  box.append(
    n(
      "p",
      "WEEKBOOK / " +
        (session.user?.is_admin
          ? "ADMINISTRATION"
          : session.user
            ? session.user.mentor ? "MENTOR" : session.user.journal_id ? "INTERN" : "ACCOUNT"
            : "MENTOR VIEW"),
      "eyebrow",
    ),
    n("h1", title),
    n("p", description),
  );
  $("main").append(box);
}
function card(title) {
  const c = n("section", "", "card");
  if (title) c.append(n("h2", title));
  return c;
}
function nav() {
  const items = [["interns", "Mentor View"]];
  if (session.user) {
    if (session.user.is_admin) items.push(["admin", "Admin Panel"]);
    if (session.user.is_admin) items.push(["settings","Settings"],["feedback","Feedback"]);
    if(session.user.journal_id) items.unshift(["manage/"+session.user.journal_id,"My Weekbook"],["exchange/"+session.user.journal_id,"Excel"]);
    if(session.user.journal_id || session.user.is_admin || session.user.mentor) items.push(["resources","Resources"]);
    items.push(["profile", "My Profile"]);
  } else items.push(["login", "Login"], ["register", "Register"]);
  $("nav").replaceChildren();
  for (const [key, label] of items) {
    const a = n("a", label);
    a.href = "#" + key;
    a.setAttribute("aria-current", String(view === key));
    $("nav").append(a);
  }
  if (session.user)
    $("nav").append(
      button("Logout", async () => {
        session = await api("/logout", "POST");
        weeks = [];
        currentIntern = null;
        $("modal").close();
        location.hash = "login";
        await render();
        toast("You have been signed out.");
      }),
    );
  $("identity").textContent = session.user
    ? session.user.full_name +
      (session.user.is_admin ? " · Admin" : session.user.mentor ? " · Mentor" : session.user.journal_id ? " · Intern" : " · Read-only")
    : (view==="interns" || view.startsWith("intern/") ? "Mentor view" : "Welcome");
  const quick = $("quick-login");
  quick.textContent = session.user ? (session.user.is_admin?"Admin Panel":session.user.mentor?"Resources":session.user.journal_id?"My Weekbook":"My Profile") : "Login";
  quick.href = session.user ? home(session.user) : "#login";
}
function metrics(items) {
  const row = n("div", "", "metrics");
  for (const [label, value] of items) {
    const c = n("div");
    c.append(n("strong", String(value)), n("span", label));
    row.append(c);
  }
  $("main").append(row);
}
function textSection(label, text, parent) {
  const s = n("section");
  s.append(n("h3", label));
  if (!text) s.append(n("p", "No entries yet.", "muted"));
  else {
    const ul = n("ul");
    for (const line of lines(text)) ul.append(n("li", line));
    s.append(ul);
  }
  parent.append(s);
}
function linkSection(label, text, parent) {
  if (!text) return;
  const s = n("section");
  s.append(n("h3", label));
  for (const url of lines(text)) {
    if (!url.startsWith("https://")) continue;
    const a = n("a", url);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    s.append(a, n("br"));
  }
  parent.append(s);
}
function weekCard(w, manage = false) {
  const endpoint = weekPath("/" + w.week);
  const c = n("article");
  const feature = n("div", "", "feature");
  feature.append(
    n(
      "div",
      "WEEK " +
        w.week +
        (w.sample ? " / SAMPLE ENTRY" : "") +
        (w.published ? "" : " / DRAFT"),
      "kicker",
    ),
    n("h2", w.title),
  );
  feature.append(n("p", w.status));
  if (manage) {
    const actions = n("div", "", "actions");
    actions.append(
      button("Edit update", () => editWeek(w)),
      button(
        "Delete week",
        () =>
          confirmAction("Delete Week " + w.week + "?", async () => {
            await api(endpoint, "DELETE");
            selectedWeek = null;
            await refresh();
            toast("Week deleted.");
          }),
        "delete",
      ),
    );
    feature.append(actions);
  }
  c.append(feature);
  const lists = n("div", "", "lists");
  textSection("Studied topics", w.topics, lists);
  textSection("Practicals done", w.labs, lists);
  if (w.theory) textSection("Theoretical knowledge", w.theory, lists);
  if (w.tools) textSection("Tools and technologies", w.tools, lists);
  linkSection("Repositories", w.repositories, lists);
  linkSection("Supporting attachments", w.attachments, lists);
  c.append(lists);
  return c;
}
function archive(manage = false) {
  const layout = n("section", "", "layout");
  const aside = n("aside");
  aside.append(n("h2", "Weekly archive"));
  const search = n("input");
  search.type = "search";
  search.placeholder = "Search your journal";
  search.setAttribute("aria-label", "Search weeks, topics and practicals");
  const status = n("select");
  status.setAttribute("aria-label", "Filter learning status");
  ["All", "Planned", "In progress", "Completed"].forEach((v) =>
    status.append(n("option", v)),
  );
  const navigation = n("nav");
  navigation.setAttribute("aria-label", "Select week");
  const detail = n("div");
  detail.setAttribute("aria-live", "polite");
  aside.append(search, status, navigation);
  layout.append(aside, detail);
  $("main").append(layout);
  const draw = () => {
    const visible = weeks.filter(
      (w) =>
        (manage || w.published) &&
        JSON.stringify(w).toLowerCase().includes(search.value.toLowerCase()) &&
        (status.value === "All" || w.status === status.value),
    );
    const selected = visible.find((w) => w.week === selectedWeek) || visible[0];
    selectedWeek = selected?.week;
    navigation.replaceChildren();
    detail.replaceChildren();
    for (const w of visible) {
      const b = button(
        "",
        () => {
          selectedWeek = w.week;
          draw();
        },
        "week",
      );
      b.append(n("small", "WEEK " + w.week), n("span", w.title));
      b.setAttribute("aria-current", String(w.week === selectedWeek));
      navigation.append(b);
    }
    if (selected) detail.append(weekCard(selected, manage));
    else detail.append(n("p", "No matching weeks."));
  };
  search.oninput = status.onchange = draw;
  draw();
}
function field(
  form,
  key,
  label,
  value = "",
  type = "text",
  required = false,
  options = null,
) {
  const wrap = n("label", label);
  let input;
  if (options) {
    input = n("select");
    for (const option of options) {
      const opt = n("option", option);
      opt.value = option;
      input.append(opt);
    }
  } else input = n(type === "textarea" ? "textarea" : "input");
  input.name = key;
  if (!options && type !== "textarea") input.type = type;
  if (type === "checkbox") input.checked = !!value;
  else input.value = value ?? "";
  input.required = required;
  if (type === "textarea") input.rows = 4;
  if (type === "password") input.autocomplete = "new-password";
  wrap.append(input);
  form.append(wrap);
  return input;
}
function formData(form) {
  return Object.fromEntries(
    [...form.elements]
      .filter((e) => e.name)
      .map((e) => [e.name, e.type === "checkbox" ? e.checked : e.value]),
  );
}
function formActions(form, label, submit, cancel = false) {
  const error = n("p", "", "error");
  error.setAttribute("role", "alert");
  const actions = n("div", "", "actions");
  const save = n("button", label);
  save.type = "submit";
  actions.append(save);
  if (cancel)
    actions.append(button("Cancel", () => $("modal").close(), "secondary"));
  form.append(error, actions);
  form.onsubmit = async (e) => {
    e.preventDefault();
    save.disabled = true;
    error.textContent = "";
    try {
      await submit(formData(form));
    } catch (err) {
      error.textContent = err.message;
    } finally {
      save.disabled = false;
    }
  };
}
function modal(title) {
  const m = $("modal");
  m.replaceChildren(n("h2", title));
  m.firstChild.id = "modalTitle";
  const form = n("form");
  m.append(form);
  m.showModal();
  return form;
}
function confirmAction(title, action) {
  const f = modal(title);
  f.append(n("p", "This action cannot be undone."));
  formActions(
    f,
    "Confirm",
    async () => {
      await action();
      $("modal").close();
    },
    true,
  );
}
function editWeek(w = {}) {
  const endpoint = weekPath();
  const f = modal(w.week ? "Edit week" : "Add week");
  const num = field(
    f,
    "week",
    "Week number",
    w.week || Math.max(0, ...weeks.map((x) => x.week)) + 1,
    "number",
    true,
  );
  num.min = 1;
  num.max = 999;
  num.readOnly = !!w.week;
  for (const [k, label] of [
    ["title", "Week title"],
    ["topics", "Learning topics (one per line)"],
    ["labs", "Hands-on activities"],
    ["theory", "Theoretical knowledge"],
    ["tools", "Tools and technologies (one per line)"],
    ["repositories", "GitHub / repository links (HTTPS, one per line)"],
    ["attachments", "Supporting attachment links (HTTPS, one per line)"],
  ])
    field(
      f,
      k,
      label,
      w[k] || "",
      k === "title" ? "text" : "textarea",
      k === "title",
    );
  field(
    f,
    "status",
    "Learning status",
    w.status || "In progress",
    "text",
    false,
    ["Planned", "In progress", "Completed"],
  );
  field(f, "published", "Publish for mentors", w.published ?? true, "checkbox");
  formActions(
    f,
    "Save week",
    async (data) => {
      if (!w.week && weeks.some((x) => x.week === Number(data.week)))
        throw new Error("That week exists. Use Edit week.");
      await api(endpoint + "/" + data.week, "PUT", data);
      selectedWeek = Number(data.week);
      $("modal").close();
      await refresh();
      toast("Week saved.");
    },
    true,
  );
}
function searchBar(placeholder, callback, withStatus = false) {
  const row = n("div", "", "filters");
  const input = n("input");
  input.type = "search";
  input.placeholder = placeholder;
  input.setAttribute("aria-label", placeholder);
  row.append(input);
  let select;
  if (withStatus) {
    select = n("select");
    select.setAttribute("aria-label", "Filter status");
    for (const s of ["All", "Planned", "In progress", "Completed"])
      select.append(n("option", s));
    row.append(select);
    select.onchange = () => callback(input.value, select.value);
  }
  input.oninput = () => callback(input.value, select?.value);
  $("main").append(row);
}
function randomSecret() {
  const bytes = new Uint8Array(18);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
function credentialReceipt(userId, password) {
  const f = modal("Credentials ready");
  f.append(
    n(
      "p",
      "Share these credentials privately with the intern. The password cannot be retrieved after closing this window.",
    ),
  );
  const user = field(f, "receipt_user", "User ID", userId);
  user.readOnly = true;
  const secret = field(
    f,
    "receipt_password",
    "Initial / new password",
    password,
  );
  secret.readOnly = true;
  f.append(
    button("Copy credentials", async () => {
      if (!navigator.clipboard)
        throw new Error("Select and copy the fields manually.");
      await navigator.clipboard.writeText(
        "User ID: " + userId + "\nPassword: " + password,
      );
      toast("Credentials copied. Share them privately.");
    }),
    button(
      "Done",
      () => {
        $("modal").close();
      },
      "secondary",
    ),
  );
  f.onsubmit = (e) => e.preventDefault();
}
function editIntern(intern = {}) {
  const f = modal(intern.id ? "Edit intern" : "Create intern");
  const name = field(
    f,
    "full_name",
    "Full name",
    intern.full_name || "",
    "text",
    true,
  );
  const userId = field(
    f,
    "user_id",
    "User ID",
    intern.user_id || "",
    "text",
    true,
  );
  userId.maxLength = 80;
  userId.pattern = "[A-Za-z0-9][A-Za-z0-9._-]{0,79}";
  if (!intern.id)
    f.append(
      button(
        "Generate user ID",
        () => {
          const base =
            name.value
              .normalize("NFKD")
              .replace(/[^a-zA-Z0-9]+/g, ".")
              .replace(/^\.+|\.+$/g, "")
              .toLowerCase()
              .slice(0, 60) || "intern";
          userId.value = base + "." + randomSecret().slice(0, 8);
        },
        "secondary",
      ),
    );
  const password = field(
    f,
    "password",
    intern.id ? "New password (leave blank to keep)" : "Initial password",
    intern.id ? "" : randomSecret(),
    "password",
    !intern.id,
  );
  password.minLength = 12;
  password.maxLength = 128;
  f.append(
    button(
      "Generate password",
      () => {
        password.value = randomSecret();
      },
      "secondary",
    ),
    button(
      "Show / hide password",
      () => {
        password.type = password.type === "password" ? "text" : "password";
      },
      "secondary",
    ),
  );
  for (const [key, label, type] of [
    ["designation", "Designation", "text"],
    ["department", "Department", "text"],
    ["email", "Email address", "email"],
    ["contact", "Contact number", "tel"],
    ["picture", "Profile picture URL (HTTPS)", "url"],
  ])
    field(f, key, label, intern[key] || "", type);
  if (intern.id) {
    field(f, "active", "Account active", intern.active, "checkbox");
    f.append(
      n(
        "p",
        "Deactivating hides this intern’s Weekbook and blocks sign-in while preserving every week. Saving changes ends their current sessions.",
      ),
    );
  }
  formActions(
    f,
    intern.id ? "Save changes" : "Create account",
    async (data) => {
      await api(
        "/admin/interns" + (intern.id ? "/" + intern.id : ""),
        intern.id ? "PUT" : "POST",
        data,
      );
      await render();
      if (data.password) credentialReceipt(data.user_id, data.password);
      else $("modal").close();
      toast(intern.id ? "Intern account updated." : "Intern account created.");
    },
    true,
  );
}
function deleteIntern(intern) {
  const f = modal("Delete " + intern.full_name + "?");
  f.append(
    n(
      "p",
      `This permanently deletes the account and all ${intern.weeks} weekly records. Deactivate the account instead if you want to preserve its progress.`,
    ),
  );
  field(
    f,
    "confirm_user_id",
    "Type user ID " + intern.user_id + " to confirm",
    "",
    "text",
    true,
  );
  formActions(
    f,
    "Permanently delete",
    async (data) => {
      if (data.confirm_user_id !== intern.user_id)
        throw new Error("The user ID does not match.");
      await api("/admin/interns/" + intern.id, "DELETE", data);
      $("modal").close();
      await render();
      toast("Intern and weekly records deleted.");
    },
    true,
  );
}
function drawJournal() {
  const main = $("main");
  const intro = n("section", "", "intro"),
    title = n("div");
  title.append(
    n(
      "div",
      `${currentIntern.full_name.toUpperCase()} / ${(currentIntern.designation || "INTERN").toUpperCase()}`,
      "eyebrow",
    ),
  );
  const h = n(
    "h1",
    currentIntern.full_name + "’s Weekbook",
  );
  h.append(n("span", "."));
  title.append(
    h,
    n(
      "p",
      canManage()
        ? settings.introduction
        : "Published learning progress · Read-only mentor view",
    ),
  );
  intro.append(title);
  if (canManage()) {
    const actions = n("div", "", "actions");
    actions.append(
      button(
        "Import Excel",
        () => {
          location.hash = "exchange/" + currentIntern.id;
        },
        "secondary",
      ),
      button("+ Add week", () => editWeek()),
    );
    intro.append(actions);
  }
  main.append(intro);
  const visible = weeks;
  metrics([
    ["Weeks logged", visible.length],
    [
      "Topics studied",
      visible.reduce((sum, w) => sum + lines(w.topics).length, 0),
    ],
    [
      "Practicals done",
      visible.reduce((sum, w) => sum + lines(w.labs).length, 0),
    ],
  ]);
  archive(canManage());
  const timeline = card("Weekly progress timeline");
  for (const w of [...visible].reverse())
    timeline.append(
      n(
        "p",
        `Week ${w.week} · ${w.title} · ${w.status}${w.published ? "" : " · Draft"}`,
      ),
    );
  if (!visible.length)
    timeline.append(
      n(
        "p",
        canManage()
          ? "Add your first week to start tracking your learning."
          : "No published progress yet.",
      ),
    );
  main.append(timeline);
}
async function render() {
  const version = ++renderVersion;
  view = location.hash.slice(1) || "login";
  if (view === "dashboard") view = "admin";
  if (view === "my") view = "profile";
  nav();
  const main = $("main");
  main.replaceChildren(n("p", "Loading…", "loading"));
  main.setAttribute("aria-busy", "true");
  try {
    // Refresh identity so expired/revoked sessions never retain edit controls.
    const latest = await api("/session");
    if (version !== renderVersion) return;
    session = latest;
    if (session.refreshable) await renew();
    if (version !== renderVersion) return;
    const authPage = ["login","intern-login","admin-login","mentor-login","register"].includes(view);
    const publicPage = view === "interns" || /^intern\/[1-9]\d*$/.test(view);
    if (authPage && session.user) {
      location.replace(home(session.user));
      return;
    }
    if (!authPage && !publicPage) {
      if (!session.user) { location.replace("#login"); return; }
      const u=session.user;
      const own=u.journal_id && ["manage/"+u.journal_id,"exchange/"+u.journal_id].includes(view);
      const resources=view==="resources" && (u.mentor || u.journal_id);
      if (view !== "profile" && !u.is_admin && !own && !resources) {
        location.replace("#profile");
        toast("Administrator access required.");
        return;
      }
    }
    const records = await api("/interns");
    if (version !== renderVersion) return;
    interns = records;
    nav();
    main.replaceChildren();
    if (view === "login") {
      welcome(main);
    } else if (view === "resources") {
      const rows=await api("/resources");
      if(version===renderVersion) showResources(main,rows);
    } else if (view === "interns") {
      currentIntern = null;
      weeks = [];
      heading(
        "Meet the interns",
        "Choose an intern to view their published learning progress. Mentors do not need to sign in.",
      );
      const list = n("div", "", "intern-grid");
      const draw = (query = "") => {
        list.replaceChildren();
        for (const person of interns.filter((p) =>
          [p.full_name, p.designation, p.department]
            .join(" ")
            .toLowerCase()
            .includes(query.toLowerCase()),
        )) {
          const c = card(person.full_name);
          if (person.picture) {
            const image = n("img");
            image.src = person.picture;
            image.alt = person.full_name;
            image.className = "avatar";
            image.referrerPolicy = "no-referrer";
            c.prepend(image);
          }
          c.append(
            n(
              "p",
              [person.designation, person.department]
                .filter(Boolean)
                .join(" · "),
            ),
            n(
              "p",
              `${person.weeks} published week${person.weeks === 1 ? "" : "s"}`,
            ),
          );
          const link = n("a", "View progress", "button");
          link.href = "#intern/" + person.id;
          c.append(link);
          if(person.github) c.append(anchor("GitHub ↗","https://github.com/"+person.github,"github-link"));
          list.append(c);
        }
        if (!list.children.length)
          list.append(
            n(
              "p",
              query
                ? "No matching interns."
                : "Intern Weekbooks will appear here when accounts are created.",
            ),
          );
      };
      searchBar("Search interns by name or department", draw);
      main.append(list);
      draw();
    } else if (/^(intern|manage)\/[1-9]\d*$/.test(view)) {
      const jid = Number(view.split("/")[1]);
      const person = interns.find((p) => p.id === jid);
      if (!person) {
        heading(
          "Weekbook unavailable",
          "The intern may be inactive or this Weekbook no longer exists.",
        );
        return;
      }
      const loaded = await api("/interns/" + jid + "/weeks" + (view.startsWith("manage/") ? "?manage=1" : ""));
      if (version !== renderVersion) return;
      if (currentIntern?.id !== jid) selectedWeek = null;
      currentIntern = person;
      weeks = loaded;
      drawJournal();
    } else if (["intern-login","admin-login","mentor-login"].includes(view)) {
      const portal=view.split("-")[0];
      heading(({admin:"Admin Login",intern:"Intern Login",mentor:"Mentor Login"})[portal],"Sign in with your approved account.");
      const f = n("form", "", "card narrow");
      field(f, "user_id", "Username or email", "", "text", true).autocomplete = "username";
      field(f, "password", "Password", "", "password", true).autocomplete = "current-password";
      formActions(f, "Login", async data => {
        session = await api("/login", "POST", {...data,portal});
        currentIntern = null;
        selectedWeek = null;
        location.replace(home(session.user));
      });
      const link = n("a","Register a new account");
      link.href = "#register";
      if(portal!=="admin") f.append(link);
      f.append(anchor("Choose another role","#login","github-link"));
      main.append(f);
    } else if (view === "register") {
      heading("Register", "An administrator must approve your request before you can sign in. Use at least 12 characters with letters and numbers.");
      const f = n("form", "", "card narrow");
      field(f,"full_name","Full name","","text",true).maxLength = 120;
      field(f,"requested","Requested access","intern","text",true,["intern","mentor"]);
      field(f,"email","Email address","","email",true).maxLength = 254;
      field(f,"username","Username","","text",true).pattern = "[A-Za-z0-9][A-Za-z0-9._\\-]{2,79}";
      for (const [key,label] of [["password","Password"],["confirm_password","Confirm password"]]) {
        const input = field(f,key,label,"","password",true);
        input.minLength = 12;
        input.maxLength = 128;
      }
      formActions(f,"Request access",async data => {
        if (!data.full_name.trim()) throw new Error("Enter your full name.");
        if (data.password !== data.confirm_password) throw new Error("Passwords do not match.");
        if (!/\p{L}/u.test(data.password) || !/\d/.test(data.password)) throw new Error("Include letters and numbers.");
        const result = await api("/register","POST",data);
        location.replace("#login");
        toast(result.message);
      });
      const link = n("a","Back to login");
      link.href = "#login";
      f.append(link);
      main.append(f);
    } else if (view === "settings") {
      heading("Settings","Update the application title and learning introduction.");
      const f = n("form","","card narrow");
      field(f,"title","Title",settings.title,"text",true);
      field(f,"introduction","Introduction",settings.introduction,"textarea",true);
      formActions(f,"Save settings",async data => {
        settings = await api("/settings","PUT",data);
        document.title = settings.title;
        toast("Settings saved.");
      });
      main.append(f);
    } else if (view === "admin") {
      heading(
        "Manage interns",
        "Create accounts, update intern details, reset passwords, or manage access. Existing passwords are never displayed.",
      );
      const requests=await api("/admin/requests");
      if(version!==renderVersion) return;
      reviewList(main,requests);
      main.append(button("Create intern", () => editIntern()));
      const rows = await api("/admin/interns");
      if (version !== renderVersion) return;
      const legacy = await api("/admin/legacy");
      if (version !== renderVersion) return;
      if (legacy) {
        const preserved = card("Preserved Weekbook");
        preserved.append(
          n(
            "p",
            `${legacy.full_name} has ${legacy.weeks} existing weeks. Link these records to the correct intern’s empty account; existing progress will not be overwritten.`,
          ),
        );
        if (rows.length) {
          const f = n("form");
          const wrap = n("label", "Intern account to receive these records");
          const select = n("select");
          select.name = "intern_id";
          select.required = true;
          const blank = n("option", "Choose the correct intern");
          blank.value = "";
          select.append(blank);
          for (const row of rows) {
            const option = n(
              "option",
              row.full_name + " (" + row.user_id + ")",
            );
            option.value = String(row.id);
            select.append(option);
          }
          wrap.append(select);
          f.append(wrap);
          formActions(f, "Link existing records", async (data) => {
            const target = rows.find(
              (row) => row.id === Number(data.intern_id),
            );
            if (!target) throw new Error("Choose an intern.");
            confirmAction(
              "Link " +
                legacy.full_name +
                "’s records to " +
                target.user_id +
                "?",
              async () => {
                await api(
                  "/admin/interns/" + target.id + "/assign-legacy",
                  "POST",
                  { confirm_user_id: target.user_id },
                );
                await render();
                toast("Existing Weekbook linked. No progress was replaced.");
              },
            );
          });
          preserved.append(f);
        } else
          preserved.append(
            n(
              "p",
              "Create the correct intern account first, then link the existing records here.",
            ),
          );
        main.append(preserved);
      }

      const tableWrap = n("div", "", "table-wrap");
      const draw = (query = "") => {
        tableWrap.replaceChildren();
        const filtered = rows.filter((row) =>
          [row.full_name, row.user_id, row.department]
            .join(" ")
            .toLowerCase()
            .includes(query.toLowerCase()),
        );
        if (!filtered.length) {
          tableWrap.append(
            n(
              "p",
              query
                ? "No matching interns."
                : "No intern accounts yet. Choose Create intern to add one.",
            ),
          );
          return;
        }
        const table = n("table");
        const head = n("thead"),
          headRow = n("tr");
        [
          "Intern",
          "User ID",
          "Department",
          "Status",
          "Weeks",
          "Actions",
        ].forEach((label) => {
          const th = n("th", label);
          th.scope = "col";
          headRow.append(th);
        });
        head.append(headRow);
        const body = n("tbody");
        for (const row of filtered) {
          const tr = n("tr");
          for (const value of [
            row.full_name,
            row.user_id,
            row.department || "—",
            row.active ? "Active" : "Inactive",
            String(row.weeks),
          ])
            tr.append(n("td", value));
          const actions = n("td");
          actions.append(
            button("Edit", () => editIntern(row), "secondary"),
            button("Delete", () => deleteIntern(row), "secondary"),
          );
          if (row.active) actions.prepend(button("Manage weeks", () => {
            location.hash = "manage/" + row.journal_id;
          }));
          tr.append(actions);
          body.append(tr);
        }
        table.append(head, body);
        tableWrap.append(table);
      };
      searchBar("Search interns by name, user ID, or department", draw);
      main.append(tableWrap);
      draw();
    } else if (view === "profile") {
      if (!session.user) {
        heading(
          "Intern sign-in required",
          "Sign in to view your private profile.",
        );
        main.append(
          button("Intern Login", () => {
            location.hash = "login";
          }),
        );
        return;
      }
      heading(
        "My profile",
        "Your email address and contact number are not shown to mentors or other interns.",
      );
      const p = session.user;
      if(p.journal_id) { profileEditor(main,p); return; }
      if(!p.mentor && !p.is_admin) main.append(button("Request intern access",async()=>{
        toast((await api("/request-access","POST")).message);
      }));
      const c = card(p.full_name);
      for (const [key, label] of [
        ["user_id", "User ID"],
        ["designation", "Designation"],
        ["department", "Department"],
        ["email", "Email address"],
        ["contact", "Contact number"],
      ])
        c.append(n("p", label + ": " + (p[key] || "—")));
      c.append(
        n(
          "p",
          "Contact the person who issued your account to request profile or password changes.",
        ),
      );
      main.append(c);
    } else if (/^exchange\/[1-9]\d*$/.test(view)) {
      const target = interns.find(p => p.id === Number(view.split("/")[1]));
      if (!target) throw new Error("Weekbook unavailable.");
      heading("Import and export", "Manage learning records for " + target.full_name);
      const endpoint = "/interns/" + target.id + "/weeks";
      const c = card("Excel workbooks");
      const template = n("a", "Download Excel template");
      template.href = "/weekbook-template.xlsx";
      template.download = "";
      c.append(
        template,
        n(
          "p",
          "Matching week numbers update your existing entries. Original four-column workbooks preserve extended fields. New imported weeks are published unless the Published column is 0.",
        ),
      );
      const f = n("form");
      const file = field(
        f,
        "workbook",
        "Workbook (.xlsx, up to 1 MiB)",
        "",
        "file",
        true,
      );
      file.accept = ".xlsx";
      formActions(f, "Review import", async () => {
        const workbook = file.files[0];
        if (
          !workbook ||
          !workbook.name.toLowerCase().endsWith(".xlsx") ||
          workbook.size > 1048576
        )
          throw new Error("Select an .xlsx workbook up to 1 MiB.");
        confirmAction("Import into " + target.full_name + "’s Weekbook?", async () => {
          const r = await api(endpoint + "/import", "POST", workbook);
          $("modal").close();
          await render();
          toast(`Imported ${r.imported} weeks for ${target.full_name}.`);
        });
      });
      const link = n("a", "Export weeks to Excel", "button");
      link.href = "/api" + endpoint + "/export";
      c.append(f, link);
      main.append(c);
    } else if (view === "feedback") {
      heading(
        "Share your feedback",
        "This form sends private feedback to the Weekbook operator. Feedback is never displayed publicly.",
      );
      const f = n("form", "", "card narrow");
      field(f, "name", "Name", session.user?.full_name || "", "text", true);
      field(
        f,
        "email",
        "Email address",
        session.user?.email || "",
        "email",
        true,
      );
      field(f, "contact", "Contact number", session.user?.contact || "", "tel");
      field(f, "category", "Category", "General", "text", true, [
        "General",
        "Learning content",
        "Technical issue",
        "Suggestion",
      ]);
      field(f, "message", "Feedback message", "", "textarea", true);
      formActions(f, "Send private feedback", async (data) => {
        const result = await api("/feedback", "POST", data);
        f.reset();
        toast(result.message);
      });
      main.append(f);
    } else
      heading(
        "Page not found",
        "Choose Interns to browse published progress.",
      );
  } catch (error) {
    if (version === renderVersion) {
      main.replaceChildren(n("p", error.message, "error"));
    }
  } finally {
    if (version === renderVersion) main.setAttribute("aria-busy", "false");
  }
}
async function refresh() {
  await render();
}
$("modal").addEventListener("close", () => {
  $("modal").replaceChildren();
});
$("toggle").onclick = () => {
  const collapsed = document.body.classList.toggle("collapsed");
  $("toggle").setAttribute("aria-expanded", String(!collapsed));
};
window.addEventListener("hashchange", () => {
  $("modal").close();
  render();
});
(async () => {
  try {
    settings = await api("/settings");
    document.title = settings.title + " · Intern Learning";
    await render();
  } catch (error) {
    $("main").textContent = "Unable to load Weekbook. " + error.message;
  }
})();


// Revalidate restored tabs and avoid leaving private DOM in the back-forward cache.
window.addEventListener("pagehide", () => {
  $("modal").close();
  $("main").replaceChildren();
  $("nav").replaceChildren();
  $("identity").textContent = "";
});
window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
setInterval(async () => {
  if (!session.user || document.hidden) return;
  try {
    const latest = await api("/session");
    if (latest.refreshable) await renew();
    else if (!latest.user || latest.user.id !== session.user?.id ||
             latest.user.is_admin !== session.user?.is_admin) location.reload();
  } catch { toast("Unable to verify the session. Please reconnect."); }
}, 60000);
