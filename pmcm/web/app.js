"use strict";

const byId = id => document.getElementById(id);
const login = byId("login");
const projectPicker = byId("projects");
const panel = byId("panel");
let token = "";
let view = "portfolio";
let registry = [];
let rendering = 0;
let openCodeRefresh;

function el(type, text, css) {
  const node = document.createElement(type);
  if (text != null) node.textContent = String(text);
  if (css) node.className = css;
  return node;
}

function notice(text = "") {
  byId("notice").textContent = text;
  byId("notice").hidden = !text;
}

async function request(path, method = "GET", body) {
  const response = await fetch("/api/v1" + path, {
    method, cache: "no-store",
    headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message || "The request could not be completed.");
  return result;
}

function section(title) {
  const result = el("div", null, "card");
  result.append(el("h2", title));
  return result;
}

function status(value) {
  return value == null ? "—" : String(value).replaceAll("_", " ").toLowerCase().replace(/^./, letter => letter.toUpperCase());
}

function totals(values) {
  return Object.entries(values || {}).map(([key, count]) => status(key) + " " + count).join(" · ") || "—";
}

function bytes(value) {
  if (value == null) return "Unavailable";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let index = 0;
  while (Math.abs(value) >= 1000 && index < units.length - 1) {
    value /= 1000;
    index++;
  }
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: index ? 1 : 0 }).format(value) + " " + units[index];
}

function formatDate(value) {
  if (!value) return "—";
  const time = new Date(value);
  return Number.isNaN(time.getTime()) ? value : time.toLocaleString();
}

function paragraph(text) {
  return el("p", text, "muted");
}

function button(label, action, css) {
  const control = el("button", label, css);
  control.type = "button";
  control.addEventListener("click", action);
  return control;
}

function properties(values) {
  const result = el("dl");
  for (const [name, value] of Object.entries(values)) {
    result.append(el("dt", name), el("dd", value ?? "—"));
  }
  return result;
}

function tiles(values) {
  const container = el("div", null, "tiles");
  for (const [name, value] of Object.entries(values)) {
    const tile = el("div", null, "tile");
    tile.append(el("strong", value ?? "—"), el("span", name));
    container.append(tile);
  }
  return container;
}

function detail(title, content) {
  const result = el("details");
  result.append(el("summary", title), typeof content === "string" ? el("pre", content) : content);
  return result;
}

function inlineMarkdown(parent, value) {
  const pattern = /(\x60[^\x60]+\x60|\*\*[^*]+\*\*|\[[^\]]+\]\([^\s)]+\))/g;
  let cursor = 0;
  for (const match of value.matchAll(pattern)) {
    parent.append(document.createTextNode(value.slice(cursor, match.index)));
    const word = match[0];
    if (word.startsWith("**")) parent.append(el("strong", word.slice(2, -2)));
    else if (word.charCodeAt(0) === 96) parent.append(el("code", word.slice(1, -1)));
    else {
      const middle = word.lastIndexOf("](");
      const label = word.slice(1, middle);
      const uri = word.slice(middle + 2, -1);
      let safe = null;
      try {
        const parsed = new URL(uri);
        if (["https:", "http:"].includes(parsed.protocol) && !parsed.username && !parsed.password) safe = parsed.href;
      } catch (_) {
        // Relative or malformed source references remain text.
      }
      if (safe) {
        const link = el("a", label);
        link.href = safe;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        parent.append(link);
      } else parent.append(document.createTextNode(label));
    }
    cursor = match.index + word.length;
  }
  parent.append(document.createTextNode(value.slice(cursor)));
}

function markdown(value) {
  const block = el("div");
  let list = null;
  let fence = null;
  for (const line of String(value ?? "").split(/\r?\n/)) {
    if (line.startsWith("\x60\x60\x60")) {
      if (fence) {
        block.append(el("pre", fence.join("\n")));
        fence = null;
      } else {
        fence = [];
        list = null;
      }
      continue;
    }
    if (fence) {
      fence.push(line);
      continue;
    }
    if (!line.trim()) {
      list = null;
      continue;
    }
    const heading = /^(#{1,6})\s+(.+)$/.exec(line);
    const item = /^\s*(?:([-*+])|(\d+)\.)\s+(.+)$/.exec(line);
    if (heading) {
      list = null;
      const title = el(heading[1].length === 1 ? "h3" : "h4");
      inlineMarkdown(title, heading[2]);
      block.append(title);
    } else if (item) {
      const tag = item[2] ? "OL" : "UL";
      if (!list || list.tagName !== tag) {
        list = el(tag.toLowerCase());
        block.append(list);
      }
      const li = el("li");
      inlineMarkdown(li, item[3]);
      list.append(li);
    } else {
      const lineNode = el("p");
      list = null;
      inlineMarkdown(lineNode, line);
      block.append(lineNode);
    }
  }
  if (fence) block.append(el("pre", fence.join("\n")));
  return block;
}

function listTable(items, columns, empty) {
  if (!items.length) return paragraph(empty);
  const region = el("div", null, "table-scroll");
  const table = el("table");
  const header = el("tr");
  const head = el("thead");
  const body = el("tbody");
  for (const [label] of columns) {
    const th = el("th", label);
    th.scope = "col";
    header.append(th);
  }
  head.append(header);
  for (const item of items) {
    const row = el("tr");
    for (const [, value] of columns) {
      const td = el("td");
      const result = value(item);
      if (result instanceof Node) td.append(result);
      else td.textContent = result ?? "—";
      row.append(td);
    }
    body.append(row);
  }
  table.append(head, body);
  region.append(table);
  return region;
}

function openDetails(title, render, target) {
  return button(title, () => {
    target.replaceChildren(render());
    target.hidden = false;
  }, "link");
}

function browse(items, config) {
  const result = el("div");
  const tools = el("div", null, "inline controls");
  const filter = el("input");
  filter.type = "search";
  filter.placeholder = "Filter " + config.label;
  filter.setAttribute("aria-label", filter.placeholder);
  tools.append(filter);
  let state;
  if (config.state) {
    state = el("select");
    state.setAttribute("aria-label", "Filter by status");
    const all = el("option", "All statuses");
    all.value = "";
    state.append(all);
    for (const value of [...new Set(items.map(config.state))].sort()) {
      if (!value) continue;
      const option = el("option", status(value));
      option.value = value;
      state.append(option);
    }
    tools.append(state);
  }
  const sorting = el("select");
  sorting.setAttribute("aria-label", "Sort " + config.label);
  for (const [name] of config.sort) sorting.append(el("option", name));
  const body = el("div");
  function render() {
    const query = filter.value.trim().toLowerCase();
    const filtered = items.filter(item => (!state?.value || config.state(item) === state.value)
      && (!query || config.search(item).toLowerCase().includes(query)));
    filtered.sort(config.sort[sorting.selectedIndex]?.[1] || config.sort[0][1]);
    body.replaceChildren(listTable(filtered, config.columns, config.empty));
  }
  filter.addEventListener("input", render);
  state?.addEventListener("change", render);
  sorting.addEventListener("change", render);
  tools.append(sorting);
  result.append(tools, body);
  render();
  return result;
}

function cardDetails() {
  const result = el("div", null, "details");
  result.hidden = true;
  return result;
}

function provenance(record) {
  if (!record.provenance) return paragraph("Saved in the local workspace");
  const p = record.provenance;
  return properties({ Source: p.source, "Source SHA-256": p.sha256, "Observed in PMCM": formatDate(p.observed_at),
    ...(p.locally_changed ? { State: "Modified locally" } : {}) });
}

function structured(value, depth = 0) {
  if (value == null) return el("span", "—");
  if (typeof value !== "object") return el("span", value);
  if (depth === 4) return paragraph("Open the original source for more detail.");
  const table = el(Array.isArray(value) ? "ul" : "dl");
  for (const [key, field] of Object.entries(value).slice(0, 50)) {
    if (Array.isArray(value)) {
      const item = el("li");
      item.append(structured(field, depth + 1));
      table.append(item);
    } else {
      const item = el("dd");
      item.append(structured(field, depth + 1));
      table.append(el("dt", status(key)), item);
    }
  }
  return table;
}

function bodyView(record) {
  if (record.kind.startsWith("source_") && record.body.trimStart().startsWith("{")) {
    try {
      return structured(JSON.parse(record.body));
    } catch (_) {
      // Imported content can be plain text or a truncated preview.
    }
  }
  return markdown(record.body);
}

function documentRecord(record) {
  const result = el("div");
  result.append(el("h4", record.title), provenance(record), bodyView(record));
  return result;
}

function formField(form, name, label, {kind = "text", value, required = true} = {}) {
  const wrapper = el("div");
  const caption = el("label", label);
  const input = el("input");
  input.id = name;
  input.type = kind;
  input.required = required;
  if (value != null) input.value = value;
  caption.htmlFor = input.id;
  wrapper.append(caption, input);
  form.append(wrapper);
  return input;
}

async function reloadProjects(selected = projectPicker.value) {
  registry = await request("/projects/summary");
  const empty = el("option", "All projects");
  empty.value = "";
  projectPicker.replaceChildren(empty);
  for (const project of registry) {
    const option = el("option", project.name);
    option.value = project.id;
    projectPicker.append(option);
  }
  projectPicker.value = registry.some(project => project.id === selected) ? selected : "";
}

function selectProject(id, pane = "overview") {
  projectPicker.value = id;
  view = pane;
  return show();
}

const progress = item => item.progress_percent == null ? "No requirements" : item.progress_percent + "%";

const views = {
  async portfolio() {
    const result = section("All projects");
    const create = el("details");
    create.append(el("summary", "Register a project"));
    const form = el("form", null, "formgrid");
    const name = formField(form, "register-name", "Project name");
    const root = formField(form, "register-root", "Absolute project directory");
    const description = formField(form, "register-description", "Description", {required: false});
    const submit = el("button", "Register project");
    form.append(submit);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      submit.disabled = true;
      notice();
      try {
        const project = await request("/projects", "POST", {
          name: name.value, root: root.value, description: description.value,
        });
        await reloadProjects(project.id);
        await selectProject(project.id, "sync");
      } catch (error) {
        notice(error.message);
      } finally {
        submit.disabled = false;
      }
    });
    create.append(form);
    result.append(create, browse(registry, {
      label: "projects", state: item => item.status, search: item => [item.name, item.root, item.description].join(" "),
      sort: [["Name", (a,b) => a.name.localeCompare(b.name)],
        ["Progress", (a,b) => (b.progress_percent ?? -1) - (a.progress_percent ?? -1)]],
      columns: [["Project", item => button(item.name, () => selectProject(item.id), "link")],
        ["Status", item => status(item.status)], ["Verified progress", progress],
        ["Native tasks", item => totals(item.task_status)], ["Source task status", item => totals(item.source_task_status)]],
      empty: "No projects registered yet.",
    }));
    return result;
  },

  async overview(base) {
    const [data, git] = await Promise.all([request(base + "/overview"), request(base + "/git")]);
    const info = data.summary;
    const result = section(data.project.name);
    const verified = info.coverage.verified + " / " + info.total_requirements;
    result.append(tiles({"Verified progress": progress(info), "Verified requirements": verified,
      "Blocked requirements": info.coverage.blocked, "Open requirements": info.coverage.open}));
    result.append(properties({ Root: data.project.root, Status: status(data.project.status),
      "Native task status": totals(info.task_status), "Source-reported requirement status": totals(info.source_coverage) }));
    if (data.project.description) result.append(markdown(data.project.description));
    for (const [name, group] of [["Project overview", data.overview], ["Current state", data.current_state]]) {
      result.append(el("h3", name));
      result.append(group.current ? documentRecord(group.current) : paragraph("No current document."));
      if (group.history.length) {
        const historical = el("div");
        for (const item of group.history) historical.append(detail(item.title + " · " + formatDate(item.created_at),
                                                                    documentRecord(item)));
        result.append(detail("Saved documents · " + group.history.length, historical));
      }
    }
    if (data.next_actions.length) {
      result.append(el("h3", "Source next actions"));
      for (const item of data.next_actions) result.append(markdown(item.body));
    }
    result.append(el("h3", "Git working tree"));
    if (!git.available) result.append(paragraph(git.reason));
    else {
      result.append(properties({ Branch: git.branch || "Detached HEAD", Commit: git.commit,
        "Working tree": git.dirty == null ? "Unavailable" : git.dirty ? "Changes present" : "Clean" }));
      result.append(listTable(git.changes, [["Path", item => item.path], ["Status", item => item.status]], "No listed changes."));
    }
    return result;
  },

  async opencode(base) {
    const data = await request(base + "/integrations/opencode");
    const result = section("OpenCode");
    const current = data.latest;
    const capacity = data.context?.capacity;
    const number = value => value == null ? "Unavailable" : new Intl.NumberFormat().format(value);
    result.append(tiles({"Connection": status(data.connection), "Observed input": number(data.usage.input),
      "Observed output": number(data.usage.output), "Measured savings": number(data.measured_savings)}));
    result.append(properties({
      Project: projectPicker.selectedOptions[0]?.text,
      "OpenCode version": data.client,
      "Last bridge contact": formatDate(data.last_seen),
      "Most recent session": current?.id,
      "Session activity": status(current?.activity),
      "Reported model": current?.model,
      "Eligible task": data.task?.title,
      "Last accepted task": data.verified_task?.title,
      "Latest checkpoint": data.checkpoint,
      "Cache reads": number(data.usage.cache_read),
      "Cache writes": number(data.usage.cache_write),
      "Token source": data.usage_source === "provider_reported" ? "Provider-reported generation steps" : "Unavailable",
    }));
    result.append(el("h3", "Context"));
    if (capacity?.window) {
      const meter = el("meter");
      meter.max = capacity.window;
      meter.value = Math.min(capacity.window, capacity.existing + (data.context.estimated_tokens || 0));
      meter.setAttribute("aria-label", "Estimated OpenCode context usage");
      result.append(meter, properties({
        "Context window": number(capacity.window), "Output reserve": number(capacity.reserved_output),
        "Request context estimate": number(capacity.existing), "Inserted context estimate": number(data.context.estimated_tokens),
        "Capacity source": status(capacity.capacity_source), "Estimate method": "UTF-8 bytes",
        "Observed": formatDate(data.context.observed_at),
      }));
    } else result.append(paragraph("No context sample recorded."));
    result.append(el("h3", "Recovery and next actions"));
    const actions = el("ul");
    for (const action of data.next_actions) actions.append(el("li", action));
    if (data.blocked.length) actions.append(el("li", "Review blocked tasks: " + data.blocked.join(", ")));
    if (current?.activity === "waiting_for_provider") actions.append(el("li", "Check the configured model endpoint before resuming."));
    if (current?.activity === "unconfirmed") actions.append(el("li", "Confirm the previously running OpenCode session before resuming."));
    if (!actions.children.length) actions.append(el("li", "No recovery action recorded."));
    result.append(actions, el("h3", "Recent development events"), listTable(data.events, [
      ["Observed", item => formatDate(item.observed_at)], ["Event", item => item.type],
      ["Session", item => item.session], ["Detail", item => item.file || item.model
        || (item.exit_code == null ? null : "Exit " + item.exit_code)],
    ], "No OpenCode events recorded."));
    result.append(el("h3", "Session history"), listTable(data.sessions, [
      ["Session", item => item.id], ["Activity", item => status(item.activity)],
      ["Reported model", item => item.model], ["Last observed", item => formatDate(item.last_seen)],
    ], "No OpenCode sessions recorded."));
    return result;
  },

  async requirements(base) {
    const data = await request(base + "/requirements/coverage");
    const result = section("Requirements coverage");
    result.append(tiles({Verified: data.counts.verified, Open: data.counts.open, Blocked: data.counts.blocked}),
                  properties({"Source-reported status": totals(data.source_counts)}));
    if (data.total_requirements > data.requirements.length) {
      result.append(paragraph("Showing the first " + data.requirements.length + " requirement records. Coverage includes all requirements."));
    }
    const inspector = cardDetails();
    result.append(browse(data.requirements, {
      label: "requirements", state: item => item.coverage, search: item => item.id + " " + item.body,
      sort: [["Requirement ID", (a,b) => a.id.localeCompare(b.id)],
        ["Coverage", (a,b) => a.coverage.localeCompare(b.coverage)]],
      columns: [["Requirement", item => openDetails(item.id, () => {
        const view = documentRecord(item);
        view.append(properties({ Baseline: item.source, Coverage: status(item.coverage),
          "Source report": status(item.imported_claim?.metadata.status) }));
        view.append(el("h4", "Native task evidence"), listTable(item.tasks, [
          ["Task ID", task => task.id], ["Acceptance", task => status(task.status)],
          ["Implementation", task => task.implementation.join(", ")],
          ["Verification runs", task => task.evidence.length ? button(task.evidence.join(", "), () => selectProject(projectPicker.value, "verification"), "link") : "—"],
        ], "No native evidence linked."));
        if (item.imported_claim) view.append(provenance(item.imported_claim));
        view.append(el("h4", "Source task references"), listTable(item.source_tasks, [
          ["Task", task => task.title], ["Reported status", task => status(task.metadata.status)],
          ["Source", task => task.provenance?.source],
        ], "No source tasks linked."));
        return view;
      }, inspector)], ["Text", item => item.body], ["Coverage", item => status(item.coverage)],
      ["Source report", item => status(item.imported_claim?.metadata.status)]], empty: "No requirements imported.",
    }), inspector);
    return result;
  },

  async tasks(base) {
    const [native, imported] = await Promise.all([request(base + "/tasks"), request(base + "/source/tasks")]);
    const result = section("Task queue");
    const inspector = cardDetails();
    const render = (rows, label, observed) => browse(rows, {
      label, state: item => item.metadata.status, search: item => item.title + " " + item.body,
      sort: [["Priority", (a,b) => (a.metadata.priority ?? 100) - (b.metadata.priority ?? 100)],
        ["Status", (a,b) => String(a.metadata.status).localeCompare(String(b.metadata.status))],
        ["Title", (a,b) => a.title.localeCompare(b.title)]],
      columns: [["Task", item => openDetails(item.title, () => {
        const out = el("div");
        out.append(el("h4", item.title), provenance(item), properties({
          ID: item.metadata.task_id || item.id, Status: status(item.metadata.status),
          Dependencies: (item.metadata.dependencies || []).join(", ") || "None",
          Requirements: (item.metadata.requirements || item.metadata.requirement_ids || []).join(", ") || "None",
          "Next review": item.metadata.reason,
        }));
        const criteria = el("ul");
        for (const criterion of (item.metadata.criteria || item.metadata.acceptance_criteria || [])) {
          criteria.append(el("li", criterion));
        }
        out.append(el("h4", "Acceptance criteria"), criteria);
        if (!observed && item.body) out.append(markdown(item.body));
        return out;
      }, inspector)], ["Status", item => status(item.metadata.status)],
      ["Priority", item => item.metadata.priority], ["Dependencies", item => (item.metadata.dependencies || []).join(", ") || "None"],
      [observed ? "Origin" : "Eligible", item => observed ? "Source report" : item.eligible ? "Yes" : "—"]],
      empty: "No " + label + " recorded.",
    });
    result.append(el("h3", "Native tasks"), render(native, "native tasks", false),
      el("h3", "Imported task history"), render(imported.source_task, "imported tasks", true), inspector);
    for (const item of imported.source_task_summary) result.append(detail(item.title, documentRecord(item)));
    return result;
  },

  async context(base) {
    const data = await request(base + "/context");
    const result = section("Context budget");
    const meter = el("meter");
    meter.max = data.input_ceiling;
    meter.value = Math.min(data.tokens, data.input_ceiling);
    meter.setAttribute("aria-label", "Input context usage");
    result.append(meter, tiles({"Input used": data.tokens, "Available input": data.input_ceiling,
      "Window utilization": data.percent + "%"}), properties({
      "Count method": (data.measured ? "Measured" : "Estimated") + " · " + data.method,
      "Context window": data.window, "Reserved output": data.reserved_output,
    }), detail("Threshold status", properties(Object.fromEntries(Object.entries(data.thresholds)
      .map(([key, value]) => [status(key), value ? "Reached" : "Below threshold"])))));
    return result;
  },

  async search(base) {
    const result = section("Memory search");
    const form = el("form", null, "inline controls");
    const input = el("input");
    input.type = "search";
    input.required = true;
    input.placeholder = "Search project memory";
    input.setAttribute("aria-label", "Search project memory");
    const type = el("select");
    type.setAttribute("aria-label", "Record type");
    for (const [name, label] of [["", "All record types"], ["overview", "Overview"], ["note", "Notes"],
      ["decision", "Decisions"], ["requirement", "Requirements"], ["task", "Native tasks"],
      ["source_task", "Imported tasks"], ["archive_message", "Conversations"]]) {
      const option = el("option", label);
      option.value = name;
      type.append(option);
    }
    const submit = el("button", "Search");
    const hits = el("div");
    const inspector = cardDetails();
    form.append(input, type, submit);
    result.append(form, hits, inspector);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      submit.disabled = true;
      notice();
      inspector.hidden = true;
      try {
        const query = new URLSearchParams({q: input.value});
        if (type.value) query.set("kind", type.value);
        const matches = await request(base + "/search?" + query);
        hits.replaceChildren(browse(matches, {
          label: "matches", search: item => item.title + " " + item.excerpt,
          sort: [["Relevance", (a,b) => b.relevance - a.relevance], ["Title", (a,b) => a.title.localeCompare(b.title)]],
          columns: [["Record", item => button(item.title, async () => {
            try {
              const value = await request(base + "/memory/" + encodeURIComponent(item.kind) + "/" + encodeURIComponent(item.id));
              inspector.replaceChildren(documentRecord(value));
              inspector.hidden = false;
            } catch (error) {
              notice(error.message);
            }
          }, "link")], ["Type", item => status(item.kind)], ["Excerpt", item => item.excerpt],
          ["Source", item => item.source || item.id]], empty: "No matching records.",
        }));
      } catch (error) {
        notice(error.message);
      } finally {
        submit.disabled = false;
      }
    });
    return result;
  },

  async sessions(base) {
    const [sessions, checkpoints, imported] = await Promise.all([
      request(base + "/sessions"), request(base + "/checkpoints"), request(base + "/source/sessions")]);
    const result = section("Sessions and checkpoints");
    result.append(el("h3", "Logical sessions"), listTable(sessions, [
      ["Session", item => item.title], ["Status", item => status(item.metadata.status)],
      ["Started", item => formatDate(item.metadata.started_at)],
      ["Predecessor", item => item.metadata.previous],
    ], "No sessions recorded."));
    result.append(el("h3", "Observed checkpoints"), listTable(checkpoints, [
      ["Created", item => formatDate(item.created_at)], ["Observation", item => status(item.metadata.observation)],
      ["Files", item => Object.keys(item.metadata.snapshot.manifest.files).length],
      ["Commit", item => item.metadata.snapshot.git.commit],
    ], "No checkpoints recorded."));
    return sourceHistory(result, "Imported session and checkpoint history", [...imported.source_session, ...imported.source_checkpoint]);
  },

  async recovery(base) {
    const [data, source] = await Promise.all([request(base + "/recovery"), request(base + "/source/recovery")]);
    const result = section("Recovery");
    const operations = [...data.active_operations, ...data.interrupted_operations, ...data.unconfirmed_operations];
    result.append(tiles({ "Active operations": data.active_operations.length,
      "Expired leases": data.interrupted_operations.length, "Unconfirmed operations": data.unconfirmed_operations.length }));
    result.append(el("h3", "Next actions"));
    if (data.next_actions.length) {
      const list = el("ul");
      for (const action of data.next_actions) list.append(el("li", action));
      result.append(list);
    } else result.append(paragraph("No recovery actions suggested."));
    if (data.blocked.length) result.append(properties({"Blocked task IDs": data.blocked.join(", ")}));
    result.append(listTable(operations, [["Operation", item => item.title], ["Owner", item => item.owner],
      ["State", item => status(item.activity)]], "No open operations."));
    for (const warning of data.warnings) result.append(paragraph(warning));
    const changes = Object.entries(data.changes).flatMap(([name, values]) => values.map(path => [status(name), path]));
    result.append(detail("File changes", listTable(changes, [["Change", item => item[0]], ["File", item => item[1]]],
                                                      "No changes in the current comparison.")));
    return sourceHistory(result, "Imported recovery and handoff", [...source.source_recovery, ...source.source_operation, ...source.handoff]);
  },

  async verification(base) {
    const [data, imported] = await Promise.all([request(base + "/verification"), request(base + "/source/verification")]);
    const result = section("Verification");
    const inspector = cardDetails();
    result.append(properties({"Incomplete native runs": data.incomplete.length}));
    result.append(browse(data.runs, {
      label: "verification runs", state: item => item.metadata.status, search: item => item.title + " " + item.id,
      sort: [["Newest", (a,b) => b.created_at.localeCompare(a.created_at)], ["Label", (a,b) => a.title.localeCompare(b.title)]],
      columns: [["Run", item => openDetails(item.title, () => {
        const info = item.metadata;
        const out = el("div");
        out.append(el("h4", item.title), properties({ ID: item.id, Status: status(info.status),
          "Exit code": info.exit_code, Requirements: (info.requirement_ids || []).join(", "),
          Command: (info.command || []).join(" "), "Started": formatDate(info.started_at) }));
        if (info.stdout) out.append(detail("Standard output", info.stdout));
        if (info.stderr) out.append(detail("Standard error", info.stderr));
        return out;
      }, inspector)], ["Outcome", item => status(item.metadata.status)],
      ["Task", item => item.metadata.task_id], ["Recorded", item => formatDate(item.created_at)]],
      empty: "No native verification evidence recorded.",
    }), inspector);
    return sourceHistory(result, "Imported verification records", imported.source_verification);
  },

  async resources(base) {
    const data = await request(base + "/resources");
    const result = section("Resources");
    result.append(tiles({ "Free disk": bytes(data.disk_free_bytes), "Memory database": bytes(data.database_bytes),
      "Project payload estimate": bytes(data.project_payload_bytes_estimated), "Process peak memory": bytes(data.process_peak_rss_bytes) }));
    for (const warning of data.warnings) result.append(paragraph(warning));
    const form = el("form", null, "formgrid");
    const fields = {};
    for (const [name, label] of Object.entries({
      disk_free_min: "Minimum free disk (bytes)", database_max: "Database size warning (bytes)", rss_max: "Peak memory warning (bytes)",
    })) {
      fields[name] = formField(form, "resource-" + name, label, {kind: "number", value: data.limits[name] ?? 0});
      fields[name].min = 0;
    }
    form.append(el("button", "Save resource limits"));
    form.addEventListener("submit", async event => {
      event.preventDefault();
      try {
        const values = Object.fromEntries(Object.entries(fields).map(([name, input]) => [name, Number(input.value)]));
        await request(base + "/resources", "PUT", values);
        if (view === "resources") await show();
      } catch (error) {
        notice(error.message);
      }
    });
    result.append(el("h3", "Warning thresholds"), form);
    return result;
  },

  async sync(base) {
    const result = section("Project memory sync");
    result.append(paragraph("Preview the registered root’s .project-memory folder. Source reports retain their original status and provenance."));
    const controls = el("div", null, "inline");
    const report = el("div");
    let draft = null;
    async function run(apply) {
      notice();
      preview.disabled = true;
      publish.disabled = true;
      try {
        const data = await request(base + "/memory/sync", "POST",
          {dry_run: !apply, ...(apply && draft ? {expected: draft.fingerprint} : {})});
        draft = data.dry_run ? data : null;
        report.replaceChildren(el("h3", data.applied ? "Memory synchronized" : data.dry_run ? "Import preview" : "Review conflicts"),
          properties({ "Source files": data.files, ...Object.fromEntries(Object.entries(data.counts)
            .map(([key, value]) => [status(key), value])) }));
        if (data.conflicts.length) report.append(listTable(data.conflicts, [["Source", item => item.source],
          ["Conflict", item => item.reason]], ""));
        if (data.skipped.length) report.append(listTable(data.skipped, [["Source", item => item.source],
          ["Skipped", item => item.reason]], ""));
        if (data.missing_sources.length) report.append(detail("Sources missing since the last sync", data.missing_sources.join("\n")));
        if (data.changed_sources.length) report.append(detail("Changed sources", data.changed_sources.join("\n")));
        if (data.applied) await reloadProjects(projectPicker.value);
      } catch (error) {
        draft = null;
        notice(error.message);
      } finally {
        preview.disabled = false;
        publish.disabled = !draft || !!draft.conflicts.length;
      }
    }
    const preview = button("Preview memory changes", () => run(false));
    const publish = button("Apply sync", () => run(true));
    publish.disabled = true;
    controls.append(preview, publish);
    result.append(controls, report);
    return result;
  },
};

function sourceHistory(result, title, entries) {
  result.append(el("h3", title), listTable(entries, [
    ["Record", item => detail(item.title, documentRecord(item))],
    ["Reported status", item => status(item.metadata.status || item.metadata.verification_status || item.metadata.development_status)],
    ["Source", item => item.provenance.source],
    ["Observed", item => formatDate(item.provenance.observed_at)],
  ], "No source history imported."));
  return result;
}

async function show() {
  clearTimeout(openCodeRefresh);
  const at = ++rendering;
  notice();
  for (const nav of document.querySelectorAll("[data-view]")) {
    if (nav.dataset.view === view) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
  }
  const id = projectPicker.value;
  if (view !== "portfolio" && !id) {
    const result = section("Select a project");
    result.append(paragraph("Choose a project to see its workspace."));
    panel.replaceChildren(result);
    return;
  }
  panel.replaceChildren(paragraph("Loading project data…"));
  try {
    const result = await views[view]("/projects/" + encodeURIComponent(id));
    if (at === rendering) {
      panel.replaceChildren(result);
      if (view === "opencode") {
        openCodeRefresh = setTimeout(() => {
          if (view === "opencode" && !byId("workspace").hidden) show();
        }, 15000);
      }
    }
  } catch (error) {
    if (at === rendering) {
      const result = section("Unable to load");
      result.append(paragraph(error.message));
      panel.replaceChildren(result);
    }
  }
}

login.addEventListener("submit", async event => {
  event.preventDefault();
  token = byId("token").value.trim();
  notice();
  try {
    await reloadProjects("");
    byId("workspace").hidden = false;
    byId("disconnect").hidden = false;
    byId("token").value = "";
    login.hidden = true;
    view = "portfolio";
    await show();
  } catch (error) {
    token = "";
    notice(error.message);
  }
});

byId("disconnect").addEventListener("click", () => {
  clearTimeout(openCodeRefresh);
  ++rendering;
  token = "";
  registry = [];
  panel.replaceChildren();
  notice();
  byId("workspace").hidden = true;
  byId("disconnect").hidden = true;
  login.hidden = false;
  byId("token").focus();
});

projectPicker.addEventListener("change", () => {
  view = projectPicker.value ? "overview" : "portfolio";
  return show();
});
for (const nav of document.querySelectorAll("[data-view]")) nav.addEventListener("click", () => {
  view = nav.dataset.view;
  return show();
});
