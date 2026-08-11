const BUTTON_META = {
  l2: ["L2", "PTT"],
  dpad_up: ["↑", "Undo"],
  dpad_right: ["→", "Send"],
  dpad_down: ["↓", "Newline"],
  dpad_left: ["←", "Delete"],
  cross: ["×", "Send"],
  circle: ["○", "Cancel"],
  square: ["□", "Navigate"],
  r1: ["R1", "Accept"],
  l1: ["L1", "Undo"],
  triangle: ["△", "Newline"],
};

const SHORTCUTS = [
  "fn", "enter", "delete", "escape", "tab", "space", "cmd+enter", "cmd+z",
  "shift+enter", "shift+tab", "cmd+shift+p", "up", "down", "left", "right",
];

let state = null;
let workingConfig = null;
let eventSource = null;
let audioPeakDb = -90;

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}

function setChip(id, ok, text, warning = false) {
  const element = document.getElementById(id);
  element.classList.toggle("ok", Boolean(ok));
  element.classList.toggle("warn", Boolean(warning && !ok));
  element.lastChild.textContent = text;
}

function toast(message, error = false) {
  const element = document.createElement("div");
  element.className = `toast${error ? " error" : ""}`;
  element.textContent = message;
  $("#toast-stack").append(element);
  setTimeout(() => element.remove(), 4200);
}

function clamp(value, min, max) { return Math.max(min, Math.min(max, value)); }
function dbPercent(db) { return clamp(((db + 60) / 60) * 100, 0, 100); }

function renderState(next) {
  state = next;
  workingConfig = structuredClone(next.config);
  renderController(next.controller);
  renderAudio(next.audio);
  renderKeyboard(next.keyboard);
  renderCodex(next.codex);
  renderStats(next.stats);
  renderConfig(workingConfig);
  (next.events || []).slice(-20).forEach(event => addEvent(event.type, event.payload, event.timestamp));
}

function renderController(controller) {
  if (!controller) return;
  const connected = Boolean(controller.connected);
  setChip("usb-status", connected && controller.transport === "USB", connected ? `${controller.transport} LINK` : "USB WAIT", connected && controller.transport !== "USB");
  $("#controller-offline").classList.toggle("visible", !connected);
  $("#report-rate").textContent = Math.round(controller.report_rate_hz || 0);
  $("#transport-value").textContent = controller.transport || "—";
  $("#battery-value").textContent = controller.battery_percent == null ? "—" : `${controller.battery_percent}%`;

  Object.entries(controller.buttons || {}).forEach(([button, pressed]) => {
    $$(`[data-button="${button}"]`).forEach(element => element.classList.toggle("active", pressed));
  });
  $(".dpad-group").dataset.dpad = controller.dpad || "neutral";

  const left = controller.sticks?.left || { x: 0, y: 0 };
  const right = controller.sticks?.right || { x: 0, y: 0 };
  $("#left-stick").setAttribute("transform", `translate(${316 + left.x * 14} ${300 + left.y * 14})`);
  $("#right-stick").setAttribute("transform", `translate(${604 + right.x * 14} ${300 + right.y * 14})`);

  const l2 = controller.triggers?.l2 || 0;
  $("#l2-value").textContent = String(l2).padStart(3, "0");
  $("#pressure-dial").style.setProperty("--pressure", `${(l2 / 255) * 360}deg`);
  const talking = Boolean(controller.buttons?.l2);
  const micMuted = controller.microphone?.muted !== false;
  $("#ptt-state").classList.toggle("active", talking && !micMuted);
  $("#ptt-state").classList.toggle("blocked", talking && micMuted);
  $("#ptt-state strong").textContent = talking ? (micMuted ? "MUTED" : "TRANSMITTING") : "STANDBY";
  renderMicrophone(controller.microphone || {}, connected);

  const touches = controller.touchpad?.touches || [];
  touches.slice(0, 2).forEach((touch, index) => {
    const dot = $(`#touch-dot-${index + 1}`);
    dot.classList.toggle("visible", Boolean(touch.active));
    if (touch.active) {
      dot.setAttribute("cx", String(373 + clamp(touch.nx, 0, 1) * 174));
      dot.setAttribute("cy", String(130 + clamp(touch.ny, 0, 1) * 94));
    }
  });
  const activeTouches = touches.filter(touch => touch.active);
  $(".touchpad").classList.toggle("touched", activeTouches.length > 0);
  $("#touch-position").textContent = activeTouches.length
    ? activeTouches.map((touch, index) => `T${index + 1} ${String(touch.x).padStart(4, "0")}×${String(touch.y).padStart(4, "0")}`).join("  /  ")
    : "NO CONTACT";
}

function renderMicrophone(microphone, connected = Boolean(state?.controller?.connected)) {
  const muted = microphone.muted !== false;
  const pending = Boolean(microphone.pending);
  const hardwareReady = connected && Boolean(microphone.hardware_control) && !microphone.error;
  setChip(
    "mute-status",
    hardwareReady && !muted,
    !connected ? "MUTE WAIT" : pending ? "MIC SYNC" : muted ? "MIC MUTED" : "MIC LIVE",
    connected && (muted || Boolean(microphone.error)),
  );
  const panel = $("#hardware-mic");
  panel.classList.toggle("muted", muted);
  $(".mic-button").classList.toggle("muted", muted && connected);
  $("#hardware-mic-label").textContent = pending ? "SYNCING…" : muted ? "MUTED" : "LIVE";
  $("#hardware-mic-detail").textContent = microphone.error
    ? `HID ERROR · ${microphone.error}`
    : muted ? "ORANGE LED ON · AUDIO CUT" : "ORANGE LED OFF · AUDIO OPEN";
  const toggle = $("#mic-toggle");
  toggle.textContent = muted ? "UNMUTE" : "MUTE";
  toggle.disabled = !connected || pending;
}

function renderKeyboard(keyboard) {
  if (!keyboard) return;
  const granted = Boolean(keyboard.accessibility_granted);
  setChip("access-status", granted, granted ? "OUTPUT READY" : "OUTPUT LOCKED", !granted);
}

function renderAudio(audio) {
  if (!audio) return;
  setChip("mic-status", audio.available, audio.available ? "USB MIC READY" : "MIC MISSING", !audio.available);
  $("#audio-device").textContent = audio.available ? `${audio.device_name}  [${audio.device_index}]` : audio.error || "NOT FOUND";
  $("#default-input-name").textContent = audio.default_input_name || "未知";
  $("#default-input-row").classList.toggle("ready", Boolean(audio.is_default));
  $("#set-default-audio").disabled = !audio.available || audio.is_default;
  const db = Number(audio.level_db ?? -90);
  audioPeakDb = audio.recording ? Math.max(audioPeakDb, Number(audio.peak_db ?? -90)) : -90;
  $("#audio-meter").style.width = `${dbPercent(db)}%`;
  $("#audio-peak").style.left = `${dbPercent(audioPeakDb)}%`;
  $("#level-value").textContent = db.toFixed(1).replace("-", "−");
  $("#record-duration").textContent = formatDuration(audio.duration || 0);
  const button = $("#record-button");
  button.classList.toggle("active", Boolean(audio.recording));
  $("span", button).textContent = audio.recording ? "停止并保存" : "开始录音";
  button.disabled = !audio.available;
  if (!audio.recording && audio.last_file) loadRecordings();
}

function renderCodex(codex) {
  if (!codex) return;
  setChip("codex-status", codex.installed, codex.installed ? "CODEX READY" : "CODEX MISSING", !codex.installed);
  $("#codex-version").textContent = codex.version || "NOT FOUND";
  const runButton = $("#codex-run");
  runButton.disabled = !codex.installed || codex.running;
  runButton.textContent = codex.running ? "正在运行…" : "运行只读测试";
  if (codex.running) {
    $("#codex-output").textContent = "Codex 正在处理只读测试…";
  } else if (codex.last_error) {
    $("#codex-output").textContent = `ERROR\n${codex.last_error}`;
  } else if (codex.last_output) {
    $("#codex-output").textContent = codex.last_output;
  }
}

function renderStats(stats) {
  if (!stats) return;
  const counts = stats.counts || {};
  const entries = Object.entries(BUTTON_META).filter(([button]) =>
    workingConfig?.controller?.mappings?.[button]?.behavior !== "disabled"
  ).map(([button, meta]) => {
    const configLabel = workingConfig?.controller?.mappings?.[button]?.label || meta[1];
    return [configLabel, Number(counts[configLabel] || 0)];
  });
  [["Mouse Tap", counts["Mouse Tap"] || 0], ["Mouse Click", counts["Mouse Click"] || 0], ["Right Click", counts["Right Click"] || 0], ["Two-finger Scroll", counts["Two-finger Scroll"] || 0]]
    .forEach(entry => entries.push(entry));
  const max = Math.max(1, ...entries.map(entry => entry[1]));
  $("#stats-bars").innerHTML = entries.map(([label, count]) => `
    <div class="stat-row">
      <span>${escapeHtml(label)}</span>
      <div class="stat-track"><i style="width:${(count / max) * 100}%"></i></div>
      <b>${count}</b>
    </div>`).join("");
}

function renderConfig(config) {
  if (!config) return;
  const enabled = Boolean(config.controller.control_enabled);
  $("#control-enabled").checked = enabled;
  $("#output-title").textContent = enabled ? "已武装" : "观察模式";
  $("#output-copy").textContent = enabled ? "实体按键会向当前前台应用发送快捷键" : "读取按键，但不向前台应用发送快捷键";
  const threshold = Number(config.controller.trigger_threshold || 96);
  $("#trigger-threshold").value = threshold;
  $("#threshold-value").textContent = threshold;
  $("#codex-cwd").value = config.codex.cwd || "";
  $("#audio-format").textContent = `${Math.round(config.audio.sample_rate / 1000)}K / ${config.audio.channels === 1 ? "MONO" : "STEREO"}`;
  const touchpad = config.controller.touchpad || {};
  const microphone = config.controller.microphone || {};
  $("#mute-on-connect").checked = microphone.mute_on_connect !== false;
  $("#l2-mic-ptt").checked = microphone.l2_push_to_talk !== false;
  $("#touchpad-mode").value = touchpad.mode || "mouse";
  $("#mouse-sensitivity").value = touchpad.sensitivity ?? 0.75;
  $("#mouse-sensitivity-value").textContent = Number(touchpad.sensitivity ?? 0.75).toFixed(2);
  $("#mouse-acceleration").value = touchpad.acceleration ?? 0.015;
  $("#mouse-acceleration-value").textContent = Number(touchpad.acceleration ?? 0.015).toFixed(3);
  $("#scroll-sensitivity").value = touchpad.scroll_sensitivity ?? 0.12;
  $("#scroll-sensitivity-value").textContent = Number(touchpad.scroll_sensitivity ?? 0.12).toFixed(2);
  $("#tap-to-click").checked = touchpad.tap_to_click !== false;
  $("#two-finger-scroll").checked = touchpad.two_finger_scroll !== false;
  $("#two-finger-click").checked = touchpad.two_finger_right_click !== false;
  $("#scroll-axis-lock").checked = touchpad.scroll_axis_lock !== false;
  $("#scroll-inertia").checked = touchpad.scroll_inertia !== false;
  $("#natural-scroll").checked = touchpad.natural_scroll !== false;
  $("#touch-gesture").textContent = touchpad.mode === "off" ? "TOUCH OUTPUT OFF" : "1F POINTER · 2F CONTINUOUS SCROLL";
  renderMappingRows(config.controller.mappings || {});
  Object.entries(config.controller.mappings || {}).forEach(([button, mapping]) => {
    $$(`[data-map-label="${button}"]`).forEach(element => { element.textContent = mapping.label || button; });
  });
}

function renderMappingRows(mappings) {
  const root = $("#mapping-rows");
  const rowHtml = ([button, [badge, defaultLabel]]) => {
    const mapping = mappings[button] || { label: defaultLabel, shortcut: "enter", behavior: "tap" };
    const options = [...new Set([...SHORTCUTS, mapping.shortcut])].map(value =>
      `<option value="${escapeHtml(value)}"${value === mapping.shortcut ? " selected" : ""}>${escapeHtml(value)}</option>`
    ).join("");
    return `<div class="mapping-row" data-mapping="${button}">
      <span class="input-badge">${badge}</span>
      <input data-field="label" value="${escapeHtml(mapping.label || defaultLabel)}" aria-label="${button} 功能名称" />
      <select data-field="shortcut" aria-label="${button} 快捷键">${options}</select>
      <select data-field="behavior" aria-label="${button} 触发方式">
        <option value="tap"${mapping.behavior === "tap" ? " selected" : ""}>点按</option>
        <option value="hold"${mapping.behavior === "hold" ? " selected" : ""}>按住</option>
        <option value="disabled"${mapping.behavior === "disabled" ? " selected" : ""}>关闭</option>
      </select>
      <button class="test-key" data-test-shortcut="${button}" title="测试快捷键">▶</button>
    </div>`;
  };
  root.innerHTML = Object.entries(BUTTON_META).map(entry => rowHtml(entry)).join("");

  $$(".mapping-row", root).forEach(row => {
    $$(`[data-field]`, row).forEach(input => input.addEventListener("change", () => {
      const button = row.dataset.mapping;
      workingConfig.controller.mappings[button][input.dataset.field] = input.value;
    }));
  });
  $$(`[data-test-shortcut]`, root).forEach(button => button.addEventListener("click", testShortcut));
}

async function testShortcut(event) {
  const button = event.currentTarget.dataset.testShortcut;
  const shortcut = workingConfig.controller.mappings[button].shortcut;
  try {
    await api("/api/action/test", { method: "POST", body: JSON.stringify({ shortcut }) });
    toast(`已发送测试快捷键：${shortcut}`);
  } catch (error) { toast(error.message, true); }
}

async function saveConfig(message = "配置已保存") {
  workingConfig.controller.trigger_threshold = Number($("#trigger-threshold").value);
  workingConfig.controller.control_enabled = $("#control-enabled").checked;
  workingConfig.controller.microphone.mute_on_connect = $("#mute-on-connect").checked;
  workingConfig.controller.microphone.l2_push_to_talk = $("#l2-mic-ptt").checked;
  workingConfig.codex.cwd = $("#codex-cwd").value.trim();
  const saved = await api("/api/config", { method: "POST", body: JSON.stringify(workingConfig) });
  workingConfig = structuredClone(saved);
  renderConfig(workingConfig);
  toast(message);
}

async function loadRecordings() {
  try {
    const payload = await api("/api/recordings");
    const items = payload.recordings || [];
    $("#recording-list").innerHTML = items.length ? items.map(item => `
      <div class="recording-item">
        <div><strong>${escapeHtml(item.name)}</strong><small>${formatBytes(item.size)} · ${new Date(item.created_at * 1000).toLocaleTimeString("zh-CN", { hour12: false })}</small></div>
        <audio controls preload="none" src="${item.url}"></audio>
      </div>`).join("") : '<p class="empty-state">还没有测试录音</p>';
  } catch (error) { console.error(error); }
}

function addEvent(type, payload, timestamp = Date.now() / 1000) {
  if (["controller", "audio_level", "snapshot", "stats", "touch"].includes(type)) return;
  const root = $("#event-list");
  const item = document.createElement("li");
  const summary = summarizeEvent(type, payload);
  item.innerHTML = `<time>${new Date(timestamp * 1000).toLocaleTimeString("zh-CN", { hour12: false })}</time><b>${escapeHtml(type)}</b><span title="${escapeHtml(summary)}">${escapeHtml(summary)}</span>`;
  root.prepend(item);
  while (root.children.length > 40) root.lastElementChild.remove();
}

function summarizeEvent(type, payload = {}) {
  if (type === "button") return `${payload.button} ${payload.pressed ? "DOWN" : "UP"}${payload.mapping?.label ? ` → ${payload.mapping.label}` : ""}`;
  if (type === "pointer") return `${payload.kind}  Δ${payload.dx},${payload.dy}${payload.kind === "click" ? `  ${payload.button}` : ""}`;
  if (type === "connection") return payload.connected ? `${payload.product} / ${payload.transport}` : "controller disconnected";
  if (type === "warning") return `${payload.source}: ${payload.message}`;
  if (type === "config") return "configuration updated";
  if (type === "audio") return payload.recording ? `recording ${payload.current_file}` : payload.last_file ? `saved ${payload.last_file}` : "audio idle";
  if (type === "codex") return payload.running ? "probe started" : payload.last_error ? "probe failed" : "probe finished";
  if (type === "action_test") return payload.shortcut;
  if (type === "microphone") return `${payload.muted ? "MUTED" : "LIVE"} · ${payload.reason || "hardware"}`;
  if (type === "accessibility") return payload.granted ? "permission granted" : "permission pending";
  return JSON.stringify(payload).slice(0, 160);
}

function connectEvents() {
  if (eventSource) eventSource.close();
  eventSource = new EventSource("/api/events");
  const types = ["snapshot", "controller", "connection", "button", "pointer", "microphone", "audio", "audio_level", "stats", "codex", "config", "warning", "accessibility", "action_test"];
  types.forEach(type => eventSource.addEventListener(type, event => {
    const payload = JSON.parse(event.data);
    if (type === "snapshot") return renderState(payload);
    if (type === "controller" || type === "connection") {
      if (state) state.controller = payload;
      renderController(payload);
    }
    if (type === "microphone") {
      if (state?.controller) state.controller.microphone = payload;
      renderMicrophone(payload);
    }
    if (type === "audio" || type === "audio_level") renderAudio(payload);
    if (type === "stats") renderStats(payload);
    if (type === "codex") renderCodex(payload);
    if (type === "config") { workingConfig = structuredClone(payload); renderConfig(workingConfig); }
    if (type === "pointer") {
      const element = $("#touch-gesture");
      const mode = payload.kind === "scroll"
        ? payload.momentum !== "none" ? `2F MOMENTUM ${payload.momentum}` : `2F SCROLL ${payload.phase}`
        : payload.kind === "move" ? "1F POINTER" : `${payload.button.toUpperCase()} CLICK`;
      element.textContent = `${mode.toUpperCase()}  Δ ${payload.dx}, ${payload.dy}`;
      element.classList.remove("detected");
      requestAnimationFrame(() => element.classList.add("detected"));
    }
    if (type === "accessibility") renderKeyboard({ accessibility_granted: payload.granted, available: true });
    addEvent(type, payload);
  }));
  eventSource.onerror = () => setChip("usb-status", false, "SERVICE RETRY", true);
}

function formatDuration(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remainder = (seconds % 60).toFixed(1).padStart(4, "0");
  return `${String(minutes).padStart(2, "0")}:${remainder}`;
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
}

function bindControls() {
  $("#trigger-threshold").addEventListener("input", event => {
    $("#threshold-value").textContent = event.target.value;
    if (workingConfig) workingConfig.controller.trigger_threshold = Number(event.target.value);
  });
  const bindMouseRange = (id, key, digits) => {
    $(id).addEventListener("input", event => {
      const value = Number(event.target.value);
      workingConfig.controller.touchpad[key] = value;
      $(`${id}-value`).textContent = value.toFixed(digits);
    });
  };
  bindMouseRange("#mouse-sensitivity", "sensitivity", 2);
  bindMouseRange("#mouse-acceleration", "acceleration", 3);
  bindMouseRange("#scroll-sensitivity", "scroll_sensitivity", 2);
  $("#touchpad-mode").addEventListener("change", event => { workingConfig.controller.touchpad.mode = event.target.value; });
  $("#tap-to-click").addEventListener("change", event => { workingConfig.controller.touchpad.tap_to_click = event.target.checked; });
  $("#two-finger-scroll").addEventListener("change", event => { workingConfig.controller.touchpad.two_finger_scroll = event.target.checked; });
  $("#two-finger-click").addEventListener("change", event => { workingConfig.controller.touchpad.two_finger_right_click = event.target.checked; });
  $("#scroll-axis-lock").addEventListener("change", event => { workingConfig.controller.touchpad.scroll_axis_lock = event.target.checked; });
  $("#scroll-inertia").addEventListener("change", event => { workingConfig.controller.touchpad.scroll_inertia = event.target.checked; });
  $("#natural-scroll").addEventListener("change", event => { workingConfig.controller.touchpad.natural_scroll = event.target.checked; });
  $("#mute-on-connect").addEventListener("change", event => { workingConfig.controller.microphone.mute_on_connect = event.target.checked; });
  $("#l2-mic-ptt").addEventListener("change", event => { workingConfig.controller.microphone.l2_push_to_talk = event.target.checked; });
  $("#mic-toggle").addEventListener("click", async () => {
    const muted = state?.controller?.microphone?.muted !== false;
    try {
      const result = await api("/api/microphone/mute", { method: "POST", body: JSON.stringify({ muted: !muted }) });
      if (state?.controller) state.controller.microphone = result;
      renderMicrophone(result);
      toast(!muted ? "DualSense 麦克风已硬件静音" : "DualSense 麦克风已解除静音");
    } catch (error) { toast(error.message, true); }
  });
  $("#save-config").addEventListener("click", () => saveConfig().catch(error => toast(error.message, true)));
  $("#control-enabled").addEventListener("change", async event => {
    if (event.target.checked && !state?.keyboard?.accessibility_granted) {
      toast("控制输出已武装，但 macOS 辅助功能权限尚未授权", true);
    }
    try { await saveConfig(event.target.checked ? "控制输出已武装" : "已切回观察模式"); }
    catch (error) { toast(error.message, true); }
  });
  $("#request-access").addEventListener("click", async () => {
    try {
      const result = await api("/api/accessibility/request", { method: "POST", body: "{}" });
      toast(result.granted ? "辅助功能权限已生效" : "请在系统设置中允许当前终端/Codex 控制电脑");
      setTimeout(refreshState, 1200);
    } catch (error) { toast(error.message, true); }
  });
  $("#refresh-audio").addEventListener("click", async () => {
    try {
      const result = await api("/api/audio/refresh", { method: "POST", body: "{}" });
      renderAudio(result.audio);
      toast("音频设备已刷新");
    } catch (error) { toast(error.message, true); }
  });
  $("#set-default-audio").addEventListener("click", async () => {
    try {
      const result = await api("/api/audio/default", { method: "POST", body: "{}" });
      if (state) state.audio = result;
      renderAudio(result);
      toast("DualSense 已设为 macOS 默认输入，豆包会使用手柄麦克风");
    } catch (error) { toast(error.message, true); }
  });
  $("#record-button").addEventListener("click", async () => {
    const recording = Boolean(state?.audio?.recording || $("#record-button").classList.contains("active"));
    try {
      audioPeakDb = -90;
      const result = await api(recording ? "/api/record/stop" : "/api/record/start", { method: "POST", body: "{}" });
      if (state) state.audio = result;
      renderAudio(result);
      if (recording) setTimeout(loadRecordings, 500);
    } catch (error) { toast(error.message, true); }
  });
  $("#codex-run").addEventListener("click", async () => {
    workingConfig.codex.cwd = $("#codex-cwd").value.trim();
    try {
      await saveConfig("Codex 工作目录已保存");
      const result = await api("/api/codex/test", { method: "POST", body: JSON.stringify({ prompt: $("#codex-prompt").value }) });
      renderCodex(result);
    } catch (error) { toast(error.message, true); }
  });
  $("#clear-events").addEventListener("click", () => { $("#event-list").innerHTML = ""; });
}

async function refreshState() {
  try { renderState(await api("/api/state")); }
  catch (error) { toast(`无法连接控制服务：${error.message}`, true); }
}

document.addEventListener("DOMContentLoaded", async () => {
  bindControls();
  await refreshState();
  await loadRecordings();
  connectEvents();
  setInterval(() => { $("#service-clock").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false }); }, 1000);
});
