"use strict";

const login = document.getElementById("login");
const tokenInput = document.getElementById("token");
const workspace = document.getElementById("workspace");
const panel = document.getElementById("panel");
const select = document.getElementById("projects");
const notice = document.getElementById("notice");
let credential = "";
let view = "overview";
let renderVersion = 0;

function node(element, value) {
  const result = document.createElement(element);
  if (value !== undefined) result.textContent = value;
  return result;
}

function message(value = "") {
  notice.textContent = value;
  notice.hidden = !value;
}

async function request(path, method = "GET", payload) {
  const response = await fetch("/api/v1" + path, {
    method,
    headers: { Authorization: "Bearer " + credential, "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message || "The request could not be completed.");
  return result;
}

function section(title) {
  const result = node("div");
  result.append(node("h2", title));
  return result;
}

function properties(values) {
  const pairs = node("dl");
  for (const [key, value] of Object.entries(values)) {
    pairs.append(node("dt", key), node("dd", String(value ?? "Unavailable")));
  }
  return pairs;
}

function detail(title, data) {
  const item = node("details");
  item.append(node("summary", title), node("pre", typeof data === "string" ? data : JSON.stringify(data, null, 2)));
  return item;
}

function showRecords(target, values, label, render) {
  if (!values.length) target.append(node("p", label));
  for (const entry of values) target.append(render(entry));
}

function humanBytes(value) {
  return value == null ? "Unavailable" : new Intl.NumberFormat().format(value) + " bytes";
}

const views = {
  async overview(base) {
    const data = await request(base);
    const result = section(data.name);
    result.append(properties({ Status: data.status, Root: data.root }));
    if (data.description) result.append(node("p", data.description));
    showRecords(result, [...data.overview, ...data.current_state], "No overview or current-state records.",
      record => detail(record.title, record.body));
    return result;
  },
  async requirements(base) {
    const data = await request(base + "/requirements/coverage");
    const result = section("Requirements coverage");
    result.append(properties({ Verified: data.counts.verified, Open: data.counts.open, Blocked: data.counts.blocked }));
    showRecords(result, data.requirements, "No requirements imported.", record => detail(
      record.id + " · " + record.coverage, {
        text: record.body, source: record.source, parent: record.metadata.parent, tasks: record.tasks,
      }));
    return result;
  },
  async tasks(base) {
    const data = await request(base + "/tasks");
    const result = section("Task queue");
    showRecords(result, data, "No tasks created.", task => detail(
      task.title + " · " + task.metadata.status + (task.eligible ? " · Eligible" : ""), task.metadata));
    return result;
  },
  async context(base) {
    const data = await request(base + "/context");
    const result = section("Context budget");
    const meter = node("meter");
    meter.max = data.input_ceiling;
    meter.value = Math.min(data.tokens, data.input_ceiling);
    meter.setAttribute("aria-label", "Input context usage");
    result.append(meter, properties({
      "Input used": data.tokens + " / " + data.input_ceiling + " (" + data.percent + "%)",
      "Count method": (data.measured ? "Measured" : "Estimated") + " · " + data.method,
      Window: data.window, "Reserved output": data.reserved_output,
    }), detail("Active thresholds", data.thresholds));
    return result;
  },
  async search(base) {
    const result = section("Memory search");
    const form = node("form");
    form.className = "inline";
    const query = node("input");
    query.type = "search";
    query.placeholder = "Search project memory";
    query.setAttribute("aria-label", "Search project memory");
    query.required = true;
    const button = node("button", "Search");
    const hits = node("div");
    form.append(query, button);
    result.append(form, hits);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      button.disabled = true;
      message();
      try {
        const matches = await request(base + "/search?q=" + encodeURIComponent(query.value));
        hits.replaceChildren();
        showRecords(hits, matches, "No matching records.", match => {
          const item = node("details");
          item.append(node("summary", match.title), node("p", match.excerpt),
            node("p", match.source || match.kind + "/" + match.id));
          item.addEventListener("toggle", async () => {
            if (!item.open || item.dataset.loaded) return;
            try {
              const record = await request(base + "/memory/" + encodeURIComponent(match.kind) + "/" + encodeURIComponent(match.id));
              item.append(node("pre", record.body));
              item.dataset.loaded = "yes";
            } catch (error) {
              message(error.message);
            }
          });
          return item;
        });
      } catch (error) {
        message(error.message);
      } finally {
        button.disabled = false;
      }
    });
    return result;
  },
  async sessions(base) {
    const [sessions, checkpoints] = await Promise.all([request(base + "/sessions"), request(base + "/checkpoints")]);
    const result = section("Sessions and checkpoints");
    result.append(node("h3", "Sessions"));
    showRecords(result, sessions, "No sessions recorded.", item => detail(item.title + " · " + item.metadata.status, item.metadata));
    result.append(node("h3", "Checkpoints"));
    showRecords(result, checkpoints, "No checkpoints recorded.", item => detail(item.created_at, item.metadata));
    return result;
  },
  async recovery(base) {
    const data = await request(base + "/recovery");
    const result = section("Recovery");
    result.append(properties({ Checkpoint: data.checkpoint_id || "None", "Open operations": data.interrupted_operations.length }));
    const list = node("ul");
    showRecords(list, data.next_actions, "", action => node("li", action));
    if (data.next_actions.length) result.append(node("h3", "Next actions"), list);
    else result.append(node("p", "No recovery actions suggested."));
    result.append(detail("File changes", data.changes), detail("Open operations", data.interrupted_operations));
    return result;
  },
  async verification(base) {
    const data = await request(base + "/verification");
    const result = section("Verification");
    result.append(properties({ "Incomplete runs": data.incomplete.length }));
    showRecords(result, data.runs, "No verification evidence recorded.", item => detail(item.title + " · " + item.metadata.status, item.metadata));
    return result;
  },
  async resources(base) {
    const data = await request(base + "/resources");
    const result = section("Resources");
    result.append(properties({
      "Free disk": humanBytes(data.disk_free_bytes),
      "Database size": humanBytes(data.database_bytes),
      "Project payload estimate": humanBytes(data.project_payload_bytes_estimated),
      "Process peak memory": humanBytes(data.process_peak_rss_bytes),
    }));
    for (const warning of data.warnings) result.append(node("p", warning));
    const form = node("form");
    const labels = {
      disk_free_min: "Minimum free disk (bytes)",
      database_max: "Database size warning (bytes)",
      rss_max: "Peak memory warning (bytes)",
    };
    const fields = {};
    for (const [name, label] of Object.entries(labels)) {
      const wrapper = node("p");
      const caption = node("label", label);
      const input = node("input");
      caption.htmlFor = "resource-" + name;
      input.id = caption.htmlFor;
      input.type = "number";
      input.min = 0;
      input.required = true;
      input.value = data.limits[name] ?? 0;
      fields[name] = input;
      wrapper.append(caption, input);
      form.append(wrapper);
    }
    form.append(node("button", "Save resource limits"));
    form.addEventListener("submit", async event => {
      event.preventDefault();
      try {
        const limits = Object.fromEntries(Object.entries(fields).map(([name, input]) => [name, Number(input.value)]));
        await request(base + "/resources", "PUT", limits);
        if (view === "resources" && base === "/projects/" + encodeURIComponent(select.value)) await show();
      } catch (error) {
        message(error.message);
      }
    });
    result.append(node("h3", "Warning thresholds"), form);
    return result;
  },
};

async function show() {
  const current = ++renderVersion;
  message();
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (!select.value) {
    panel.replaceChildren(node("h2", "No projects registered"), node("p", "Register a project with pmcm project add."));
    return;
  }
  panel.replaceChildren(node("p", "Loading project data…"));
  try {
    const result = await views[view]("/projects/" + encodeURIComponent(select.value));
    if (current === renderVersion) panel.replaceChildren(result);
  } catch (error) {
    if (current === renderVersion) panel.replaceChildren(node("h2", "Unable to load"), node("p", error.message));
  }
}

login.addEventListener("submit", async event => {
  event.preventDefault();
  credential = tokenInput.value.trim();
  message();
  try {
    const projects = await request("/projects");
    select.replaceChildren();
    for (const project of projects) {
      const option = node("option", project.name);
      option.value = project.id;
      select.append(option);
    }
    login.hidden = true;
    tokenInput.value = "";
    workspace.hidden = false;
    await show();
  } catch (error) {
    credential = "";
    message(error.message);
  }
});

select.addEventListener("change", show);
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => {
    view = button.dataset.view;
    return show();
  });
}
