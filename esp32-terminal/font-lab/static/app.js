const state = {
  fonts: [],
  filter: "all",
  query: "",
  selected: null,
  selectedGlyphs: null,
  loadedFaces: new Set(),
  theme: [],
  animationVariant: 2,
  commands: [],
  commandCursor: 0,
};

const DEFAULT_THEME = [
  "#dde5e5", "#62d0b8", "#8ca8c9", "#e7ae5c", "#76c7ff", "#d7a6e6", "#a8d984",
  "#ebcb8b", "#f08a90", "#9ba7ad", "#62d0b8", "#e7ae5c", "#ff6b6b", "#77838a",
];
const ROLE_LABELS = [
  "正文", "用户", "主机", "当前目录", "命令", "标识符", "选项",
  "字符串", "数字", "运算符", "成功", "警告", "错误", "弱信息",
];

const grid = document.querySelector("#font-grid");
const brightness = document.querySelector("#brightness");
const brightnessValue = document.querySelector("#brightness-value");
const applyButton = document.querySelector("#apply");
const playAnimationButton = document.querySelector("#play-animation");
const commandInput = document.querySelector("#command-input");
const commandForm = document.querySelector("#command-form");
const pixelPreview = document.querySelector("#pixel-preview");
const previewContext = pixelPreview.getContext("2d");
let brightnessTimer;
let toastTimer;

function toast(message) {
  const node = document.querySelector("#toast");
  node.textContent = message;
  node.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("show"), 2200);
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  let payload;
  try { payload = await response.json(); } catch { payload = {}; }
  if (!response.ok) throw new Error(payload.error || `请求失败 ${response.status}`);
  return payload;
}

function fontKey(font) {
  return `FluxLab_${font.id.replaceAll("-", "_")}`;
}

async function loadFace(font, previewNode) {
  if (state.loadedFaces.has(font.id)) return;
  const face = new FontFace(fontKey(font), `url(/font/${font.id})`);
  await face.load();
  document.fonts.add(face);
  state.loadedFaces.add(font.id);
  if (previewNode) {
    previewNode.style.fontFamily = `'${fontKey(font)}', monospace`;
    previewNode.closest(".font-card")?.querySelector(".load-state")?.replaceChildren("READY");
  }
}

const observer = new IntersectionObserver((entries) => {
  entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    observer.unobserve(entry.target);
    const font = state.fonts.find((item) => item.id === entry.target.dataset.id);
    const preview = entry.target.querySelector(".outline-preview");
    loadFace(font, preview).catch(() => {
      entry.target.querySelector(".load-state").textContent = "OFFLINE";
    });
  });
}, { rootMargin: "240px" });

function matches(font) {
  const haystack = `${font.family} ${font.variant} ${font.tags.join(" ")}`.toLowerCase();
  return (state.filter === "all" || font.tags.includes(state.filter)) && haystack.includes(state.query);
}

function renderCards() {
  grid.replaceChildren();
  const visible = state.fonts.filter(matches);
  for (const font of visible) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = `font-card${state.selected?.id === font.id ? " selected" : ""}`;
    card.dataset.id = font.id;
    card.innerHTML = `
      <span class="card-meta"><span class="card-title"></span><span class="card-variant"></span></span>
      <span class="outline-preview">FluxOS  Aa09_</span>
      <span class="card-foot"><span>${font.tags.slice(0, 2).join(" / ")}</span><span class="load-state">LOAD</span></span>`;
    card.querySelector(".card-title").textContent = font.family;
    card.querySelector(".card-variant").textContent = font.variant;
    card.addEventListener("click", () => selectFont(font, card));
    grid.append(card);
    observer.observe(card);
  }
  if (!visible.length) {
    const empty = document.createElement("p");
    empty.className = "selection-state";
    empty.textContent = "没有匹配的字体";
    grid.append(empty);
  }
}

function decodeGlyphs(base64Text) {
  const binary = atob(base64Text);
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function glyphOn(glyphs, char, x, y) {
  let code = char.charCodeAt(0);
  if (code < 32 || code > 126) code = 63;
  const offset = (code - 32) * 48 + y * 2 + Math.floor(x / 8);
  return (glyphs[offset] & (1 << (7 - (x % 8)))) !== 0;
}

function themeColor(role) {
  return state.theme[role]?.color || DEFAULT_THEME[role] || DEFAULT_THEME[0];
}

function drawLine(glyphs, text, row, color = themeColor(0), startColumn = 0) {
  const startX = 0;
  const startY = row * 24;
  previewContext.fillStyle = color;
  for (let index = 0; index < text.length && startColumn + index < 30; index++) {
    for (let y = 0; y < 24; y++) {
      for (let x = 0; x < 12; x++) {
        if (glyphOn(glyphs, text[index], x, y)) {
          previewContext.fillRect(startX + (startColumn + index) * 12 + x, startY + y, 1, 1);
        }
      }
    }
  }
  return startColumn + text.length;
}

function drawSegments(glyphs, segments, row, startColumn = 0) {
  let column = startColumn;
  for (const [text, role] of segments) column = drawLine(glyphs, text, row, themeColor(role), column);
}

function drawPixelPreview(glyphs) {
  previewContext.imageSmoothingEnabled = false;
  previewContext.fillStyle = "#07080a";
  previewContext.fillRect(0, 0, pixelPreview.width, pixelPreview.height);
  previewContext.fillStyle = "#34434a";
  previewContext.fillRect(0, 0, pixelPreview.width, 24);
  drawSegments(glyphs, [["01:13:42", 0], [" S1 ", 13], ["/home/guest ", 3], ["guest", 1]], 0);
  drawLine(glyphs, "EXECUTION", 1, themeColor(4), 1);
  drawLine(glyphs, "HIST", 1, themeColor(5), 25);
  for (let row = 1; row <= 5; row++) drawLine(glyphs, "|", row, themeColor(13), 24);
  drawSegments(glyphs, [["SUCCESS", 10], [" hot reload", 0]], 2);
  drawSegments(glyphs, [["A7", 13], [".", 4]], 2, 25);
  drawSegments(glyphs, [["loaded ", 0], ["terminal.fx", 5]], 3);
  drawSegments(glyphs, [["3C", 13], [".", 4]], 3, 25);
  drawSegments(glyphs, [["watch ", 0], ["/home/guest/src", 3]], 4);
  drawLine(glyphs, "08OK", 4, themeColor(10), 25);
  drawSegments(glyphs, [["task ", 4], ["A7", 8], [" -> foreground", 0]], 5);
  drawLine(glyphs, "06OK", 5, themeColor(10), 25);
  drawLine(glyphs, "------------------------------", 6, themeColor(13));
  previewContext.fillStyle = themeColor(0);
  previewContext.fillRect(12, 7 * 24 + 4, 10, 18);
}

function renderTheme() {
  const themeGrid = document.querySelector("#theme-grid");
  themeGrid.replaceChildren();
  state.theme.forEach((item, role) => {
    const label = document.createElement("label");
    label.className = "color-control";
    const picker = document.createElement("input");
    picker.type = "color";
    picker.value = item.color;
    picker.setAttribute("aria-label", `${ROLE_LABELS[role]}颜色`);
    const text = document.createElement("span");
    text.textContent = ROLE_LABELS[role];
    picker.addEventListener("input", () => {
      state.theme[role].color = picker.value;
      if (state.selectedGlyphs) drawPixelPreview(state.selectedGlyphs);
    });
    picker.addEventListener("change", async () => {
      try {
        await api("/api/theme", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ role, color: picker.value }),
        });
      } catch (error) { toast(error.message); }
    });
    label.append(picker, text);
    themeGrid.append(label);
  });
}

async function selectFont(font, card = null) {
  state.selected = font;
  state.selectedGlyphs = null;
  document.querySelectorAll(".font-card.selected").forEach((node) => node.classList.remove("selected"));
  card?.classList.add("selected");
  document.querySelector("#selected-name").textContent = `${font.family} ${font.variant}`;
  document.querySelector("#selected-source").textContent = font.source === "local" ? "OFFICIAL" : font.source.toUpperCase();
  document.querySelector("#selection-state").textContent = "正在下载并生成 ESP32 栅格字模...";
  applyButton.disabled = true;
  try {
    await loadFace(font, card?.querySelector(".outline-preview"));
    const prepared = await api(`/api/prepare?id=${encodeURIComponent(font.id)}`);
    state.selectedGlyphs = decodeGlyphs(prepared.glyphs);
    drawPixelPreview(state.selectedGlyphs);
    document.querySelector("#selection-state").textContent = "已生成真实 12×24 单色字模，可以应用到屏幕";
    applyButton.disabled = false;
  } catch (error) {
    document.querySelector("#selection-state").textContent = error.message;
    toast(error.message);
  }
}

applyButton.addEventListener("click", async () => {
  if (!state.selected || !state.selectedGlyphs) return;
  applyButton.disabled = true;
  applyButton.textContent = "正在发送...";
  try {
    const result = await api("/api/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: state.selected.id }),
    });
    document.querySelector("#current-font").textContent = result.name;
    toast("已应用到 FluxTerm");
  } catch (error) {
    toast(error.message);
  } finally {
    applyButton.disabled = false;
    applyButton.textContent = "应用到屏幕";
  }
});

brightness.addEventListener("input", () => {
  brightnessValue.value = `${brightness.value}%`;
  clearTimeout(brightnessTimer);
  brightnessTimer = setTimeout(async () => {
    try {
      await api("/api/brightness", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ percent: Number(brightness.value) }),
      });
    } catch (error) { toast(error.message); }
  }, 140);
});

async function playAnimation(variant) {
  playAnimationButton.disabled = true;
  try {
    await api("/api/animate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ variant }),
    });
    toast("动画已播放");
  } catch (error) {
    toast(error.message);
  } finally {
    setTimeout(() => { playAnimationButton.disabled = false; }, 260);
  }
}

playAnimationButton.addEventListener("click", () => playAnimation(state.animationVariant));
document.querySelector("#animation-variants").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-variant]");
  if (!button) return;
  state.animationVariant = Number(button.dataset.variant);
  document.querySelectorAll("#animation-variants button").forEach((node) => {
    node.classList.toggle("active", node === button);
  });
  playAnimation(state.animationVariant);
});

async function runCommand(rawCommand) {
  const command = rawCommand.trim();
  if (!command || command.length > 120 || /[\r\n]/.test(command)) {
    toast("请输入有效命令");
    return;
  }
  const submit = commandForm.querySelector("button[type='submit']");
  submit.disabled = true;
  try {
    await api("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command }),
    });
    commandInput.value = command;
    if (state.commands.at(-1) !== command) state.commands.push(command);
    if (state.commands.length > 64) state.commands.shift();
    state.commandCursor = state.commands.length;
    toast(`已运行 ${command}`);
  } catch (error) {
    toast(error.message);
  } finally {
    submit.disabled = false;
  }
}

document.querySelector("#quick-commands").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-command]");
  if (button) runCommand(button.dataset.command);
});
commandForm.addEventListener("submit", (event) => {
  event.preventDefault();
  runCommand(commandInput.value);
});
commandInput.addEventListener("keydown", (event) => {
  if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
  if (!state.commands.length) return;
  event.preventDefault();
  const delta = event.key === "ArrowUp" ? -1 : 1;
  state.commandCursor = Math.max(0, Math.min(state.commands.length, state.commandCursor + delta));
  commandInput.value = state.commandCursor === state.commands.length
    ? ""
    : state.commands[state.commandCursor];
  commandInput.setSelectionRange(commandInput.value.length, commandInput.value.length);
});

document.querySelector("#search").addEventListener("input", (event) => {
  state.query = event.target.value.trim().toLowerCase();
  renderCards();
});
document.querySelector("#filters").addEventListener("click", (event) => {
  const button = event.target.closest(".filter");
  if (!button) return;
  state.filter = button.dataset.filter;
  document.querySelectorAll(".filter").forEach((node) => node.classList.toggle("active", node === button));
  renderCards();
});

document.querySelector("#custom-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = event.currentTarget.querySelector("button");
  submit.disabled = true;
  submit.textContent = "正在下载...";
  try {
    const payload = await api("/api/prepare-custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.querySelector("#custom-name").value,
        url: document.querySelector("#custom-url").value,
      }),
    });
    state.fonts.unshift(payload.font);
    renderCards();
    await selectFont(payload.font, document.querySelector(`[data-id="${payload.font.id}"]`));
  } catch (error) { toast(error.message); }
  finally {
    submit.disabled = false;
    submit.textContent = "下载并预览";
  }
});

document.querySelector("#reset-theme").addEventListener("click", async () => {
  const resetButton = document.querySelector("#reset-theme");
  resetButton.disabled = true;
  try {
    for (let role = 0; role < DEFAULT_THEME.length; role++) {
      state.theme[role].color = DEFAULT_THEME[role];
      await api("/api/theme", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role, color: DEFAULT_THEME[role] }),
      });
    }
    renderTheme();
    if (state.selectedGlyphs) drawPixelPreview(state.selectedGlyphs);
    toast("已恢复默认语义配色");
  } catch (error) { toast(error.message); }
  finally { resetButton.disabled = false; }
});

async function refreshBoard() {
  const status = document.querySelector("#board-status");
  try {
    const board = await api("/api/state");
    status.className = "board-status online";
    status.lastElementChild.textContent = "FluxTerm 在线";
    brightness.value = board.brightness;
    brightnessValue.value = `${board.brightness}%`;
    document.querySelector("#current-font").textContent = board.styleName;
    state.animationVariant = Number.isInteger(board.animation) ? board.animation : 2;
    document.querySelectorAll("#animation-variants button").forEach((node) => {
      node.classList.toggle("active", Number(node.dataset.variant) === state.animationVariant);
    });
  } catch {
    status.className = "board-status offline";
    status.lastElementChild.textContent = "FluxTerm 离线";
  }
}

async function init() {
  try {
    const theme = await api("/api/theme");
    state.theme = theme.colors;
  } catch {
    state.theme = DEFAULT_THEME.map((color, role) => ({ role, color }));
  }
  renderTheme();
  try {
    const catalog = await api("/api/catalog");
    state.fonts = catalog.fonts;
    renderCards();
  } catch (error) { toast(error.message); }
  drawPixelPreview(new Uint8Array(95 * 48));
  await refreshBoard();
  setInterval(refreshBoard, 10000);
}

init();
