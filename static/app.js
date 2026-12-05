"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
let state = { sid: null, subject: "", provider: "offline", stage: "hint", game: null };

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  return r.json();
}
function post(path, data) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
}
function toast(msg) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 2600);
}
function status(msg) { $("#statusPill").textContent = "● " + msg; }
function providerName(p) { return { offline: "离线导学", openai: "API 模式", ollama: "本地模型" }[p] || p; }

function md(text) {
  return (text || "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/^### (.*)$/gm, "<h3>$1</h3>").replace(/^## (.*)$/gm, "<h3>$1</h3>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

// ---------- 桌宠 ----------
let petTimer = null;
function petSay(text) {
  $("#petBubble").textContent = text;
  $$(".pet-eye").forEach((e) => e.classList.add("blink"));
  setTimeout(() => $$(".pet-eye").forEach((e) => e.classList.remove("blink")), 160);
}
async function petCue(cue, seed) {
  const r = await api("/api/pet?cue=" + encodeURIComponent(cue) + "&seed=" + (seed || 0));
  petSay(r.text);
  return r.text;
}
function startPetIdle() {
  clearInterval(petTimer);
  petTimer = setInterval(() => petCue("idle", Math.floor(Math.random() * 10)), 22000);
}
$("#petCorner").addEventListener("click", () => petCue("idle", Math.floor(Math.random() * 10)));

// ---------- 皮肤 ----------
function applySkin(game) {
  if (!game || !game.skins) return;
  const s = game.skins.find((x) => x.id === game.skin);
  if (s) document.documentElement.style.setProperty("--skin", s.color);
}

// ---------- 初始化 ----------
async function init() {
  const meta = await api("/api/meta");
  state.provider = meta.config.provider;
  state.game = meta.game;
  applySkin(meta.game);

  const opts = meta.subjects.map((s) => `<option value="${s}">${s}</option>`).join("");
  $("#subjectSelect").innerHTML = `<option value="">通用 / 不限学科</option>` + opts;
  $("#examSelect").innerHTML = meta.exams.map((e) => `<option value="${e.code}">${e.name} (${e.score})</option>`).join("");

  renderStages(meta.stages || []);
  fillSettings(meta.config);
  renderGame(meta.game);
  loadBank();
  petCue("idle", 0);
  startPetIdle();
  status("就绪 · " + providerName(state.provider));
}

// ---------- 导航 ----------
async function goto(tab) {
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tab));
  $$(".view").forEach((v) => v.classList.remove("active"));
  $("#view-" + tab).classList.add("active");
  if (tab === "growth") { const g = await api("/api/game"); renderGame(g); applySkin(g); }
  if (tab === "practice") { loadCards(); loadArtifacts(); }
  if (tab === "exam") loadBank();
}
$$(".tab").forEach((tab) => tab.addEventListener("click", () => goto(tab.dataset.tab)));
$$("[data-goto]").forEach((b) => b.addEventListener("click", () => goto(b.dataset.goto)));

// ---------- 游戏化渲染 ----------
function renderGame(g) {
  if (!g) return;
  state.game = g;
  $("#sideLevel").textContent = g.level;
  $("#sidePoints").textContent = g.points + " 分";
  $("#sideLevelBar").style.width = ((120 - g.next_level_points) / 120 * 100) + "%";
  $("#homeStreak").textContent = g.streak;
  $("#homeLongest").textContent = g.longest_streak;
  const checked = g.checked_in;
  $("#checkinBtn").textContent = checked ? "今天已签到 ✓" : "今日签到 +10";
  $("#checkinBtn").disabled = checked;

  $("#homeToday").innerHTML = g.today.map((t) =>
    `<div class="today-item ${t.done >= t.target ? "done" : ""}">
       <span class="tick">${t.done >= t.target ? "✓" : ""}</span>
       <span>${t.label}</span><span class="sub" style="margin-left:auto">${t.done}/${t.target}</span>
     </div>`).join("");

  $("#gPoints").textContent = g.points;
  $("#gLevel").textContent = g.level;
  $("#gNext").textContent = g.next_level_points;
  $("#gStreak").textContent = g.streak;
  $("#gLongest").textContent = g.longest_streak;

  const got = new Set(g.badges);
  $("#badgeList").innerHTML = g.badge_catalog.map((b) =>
    `<div class="badge ${got.has(b.id) ? "got" : ""}"><div class="bi">${b.icon}</div>
       <b>${b.name}</b><small>${b.desc}</small></div>`).join("");

  $("#skinList").innerHTML = g.skins.map((s) =>
    `<div class="skin-chip ${s.id === g.skin ? "active" : ""}" data-skin="${s.id}">
       <span class="skin-dot" style="background:${s.color}"></span>${s.name}</div>`).join("");
  $$(".skin-chip").forEach((el) => el.addEventListener("click", async () => {
    const r = await post("/api/game/skin", { skin: el.dataset.skin });
    if (r.ok) { applySkin(r); renderGame(await api("/api/game")); toast("换好皮肤啦 🎨"); }
  }));
}

$("#checkinBtn").addEventListener("click", async () => {
  const r = await post("/api/game/checkin", {});
  if (r.ok) { petCue("streak", r.streak); toast("签到成功！连续 " + r.streak + " 天 🔥"); }
  else toast(r.reason);
  renderGame(await api("/api/game"));
});

// ---------- 四阶段 ----------
function renderStages(stages) {
  $("#stageBar").innerHTML = stages.map((s, i) =>
    `<div class="stage-item ${s.id === state.stage ? "active" : ""}" data-stage="${s.id}">
       <span class="si">${s.icon}</span><div><b>${s.name}</b><small>${s.desc}</small></div></div>`).join("");
  $$(".stage-item").forEach((el) => el.addEventListener("click", () => setStage(el.dataset.stage)));
  syncStageBar();
}
function setStage(stage) {
  state.stage = stage;
  $$(".stage-item").forEach((el) => el.classList.toggle("active", el.dataset.stage === stage));
  $$(".stage-stepper .chip[data-stage]").forEach((el) => el.classList.toggle("active", el.dataset.stage === stage));
  const info = { hint: ["💡 提示阶段", "只点出卡住的那一步，不给答案"],
    walk: ["✏️ 演练阶段", "一步步推，关键处配例子"],
    check: ["🛑 检查站", "反过来考你一题"],
    quiz: ["🧪 测验阶段", "出题检验掌握程度"] }[state.stage];
  $("#stageNow").textContent = info[0];
  $("#stageHint").textContent = info[1];
  petCue(state.stage, 0);
}
function syncStageBar() {
  const map = { hint: ["💡 提示阶段", "只点出卡住的那一步，不给答案"],
    walk: ["✏️ 演练阶段", "一步步推，关键处配例子"],
    check: ["🛑 检查站", "反过来考你一题"],
    quiz: ["🧪 测验阶段", "出题检验掌握程度"] };
  const cur = map[state.stage] || map.hint;
  $("#stageNow").textContent = cur[0];
  $("#stageHint").textContent = cur[1];
}
$$(".stage-stepper .chip[data-stage]").forEach((el) => el.addEventListener("click", () => setStage(el.dataset.stage)));
$("#advanceStage").addEventListener("click", () => {
  const order = ["hint", "walk", "check", "quiz"];
  const i = order.indexOf(state.stage);
  setStage(order[Math.min(i + 1, order.length - 1)]);
});

// ---------- 对话 ----------
function renderChat(msgs) {
  const box = $("#chatBox"); box.innerHTML = "";
  msgs.forEach((m) => {
    const d = document.createElement("div");
    d.className = "msg " + m.role; d.innerHTML = md(m.content); box.appendChild(d);
  });
  box.scrollTop = box.scrollHeight;
}
async function send() {
  const input = $("#questionInput");
  const q = input.value.trim();
  if (!q) return;
  if (!state.sid) {
    const r = await post("/api/session/new", { title: q.slice(0, 16), subject: $("#subjectSelect").value });
    state.sid = r.sid;
  }
  const box = $("#chatBox"); $("#chatEmpty")?.remove();
  const u = document.createElement("div"); u.className = "msg user"; u.textContent = q; box.appendChild(u);
  const wait = document.createElement("div"); wait.className = "msg assistant"; wait.textContent = "思考中…"; box.appendChild(wait);
  box.scrollTop = box.scrollHeight; input.value = "";
  status("正在生成…");
  const r = await post("/api/stage/chat", { sid: state.sid, question: q, stage: state.stage, subject: $("#subjectSelect").value });
  wait.innerHTML = `<span class="stage-tag">${r.stage}</span>` + md(r.reply);
  box.scrollTop = box.scrollHeight;
  if (r.unlocked && r.unlocked.length) toast("解锁徽章：" + r.unlocked.map((x) => x.icon + x.name).join("、"));
  petCue(state.stage === "hint" ? "done" : state.stage, q.length);
  renderGame(r.game || await api("/api/game"));
  status("就绪 · " + providerName(state.provider));
}
$("#sendBtn").addEventListener("click", send);
$("#questionInput").addEventListener("keydown", (e) => { if (e.ctrlKey && e.key === "Enter") send(); });

// ---------- Live 板书 ----------
let liveFrames = [], liveIdx = 0, liveTimer = null, livePlaying = false;
function renderBoardFrames() {
  const canvas = $("#boardCanvas"); canvas.innerHTML = "";
  liveFrames.forEach((f, i) => {
    const d = document.createElement("div"); d.className = "bstep"; d.dataset.i = i;
    d.innerHTML = `<h4>步骤 ${i + 1} · ${f.title}</h4><p><span class="txt"></span><span class="caret"></span></p>`;
    canvas.appendChild(d);
  });
  liveIdx = 0;
}
function playBoard() {
  clearInterval(liveTimer);
  livePlaying = true;
  const step = liveFrames[liveIdx];
  if (!step) { livePlaying = false; $("#boardProgress").textContent = "完成"; petCue("done", 0); return; }
  const el = $(`.bstep[data-i="${liveIdx}"]`);
  el.classList.add("show");
  $("#boardProgress").textContent = `第 ${liveIdx + 1} / ${liveFrames.length} 步`;
  petSay(["我们一步步来 ✏️", "看这一步，想想为什么。", "关键点在这里。", "快到答案了。"][liveIdx % 4]);
  const txtEl = el.querySelector(".txt");
  const chars = Array.from(step.body); let k = 0;
  const speed = Math.max(12, step.duration * 1000 / Math.max(chars.length, 1));
  liveTimer = setInterval(() => {
    txtEl.textContent = chars.slice(0, ++k).join("");
    if (k >= chars.length) {
      clearInterval(liveTimer);
      el.querySelector(".caret")?.remove();
      liveTimer = setTimeout(() => { if (livePlaying) { liveIdx++; playBoard(); } }, 700);
    }
  }, speed);
}
$("#livePlay").addEventListener("click", () => { if (liveFrames.length) playBoard(); else toast("先生成板书"); });
$("#livePause").addEventListener("click", () => { livePlaying = false; clearInterval(liveTimer); clearTimeout(liveTimer); toast("已暂停"); });
$("#liveReplay").addEventListener("click", () => { if (liveFrames.length) { renderBoardFrames(); playBoard(); } });
$("#liveGen").addEventListener("click", async () => {
  const question = $("#liveQuestion").value.trim();
  const answer = $("#liveAnswer").value.trim();
  if (!question && !answer) { toast("请填题目或解答"); return; }
  status("生成板书…");
  $("#boardEmpty")?.remove();
  const r = await post("/api/live/timeline", { question, answer });
  liveFrames = r.frames || [];
  renderBoardFrames(); playBoard();
  petCue("board", 0);
  status("就绪 · " + providerName(state.provider));
  renderGame(await api("/api/game"));
});

// ---------- 备考计划 ----------
async function loadBank() {
  const code = $("#examSelect").value || "MATH";
  const qs = await post("/api/question/bank", { code });
  $("#questionBank").innerHTML = qs.length ? qs.map((x, i) =>
    `<div class="card"><div class="q">${i + 1}. ${md(x.q)}</div>
       <div class="a">提示：点「对话导师」把这道题发给导师，让它一步步引导你。</div></div>`).join("")
    : `<div class="empty">该科目暂无示例题，可在 curriculum.py 里扩展。</div>`;
}
$("#examSelect").addEventListener("change", loadBank);
$("#planGen").addEventListener("click", async () => {
  const exam = $("#examSelect").value;
  const target = $("#planTarget").value.trim() || "目标分";
  const days = parseInt($("#planDays").value, 10);
  const weak = $("#planWeak").value.trim();
  const r = await post("/api/plan", { exam, target, days, weak });
  $("#planResult").className = "";
  $("#planResult").innerHTML =
    `<div class="pred">预测 <b>${r.prediction.score}</b> ${r.prediction.band} · ${r.prediction.note}</div>` +
    r.plan.map((d) => `<div class="pday"><b>第 ${d.day} 天</b><ul>${d.tasks.map((t) => `<li>${t}</li>`).join("")}</ul></div>`).join("");
  petCue("plan", 0);
  toast("计划生成好了 🗓️");
  renderGame(await api("/api/game"));
});

// ---------- 练习场 ----------
async function loadCards() {
  const cards = await api("/api/cards?due=0");
  $("#cardList").innerHTML = cards.length ? cards.map((c) =>
    `<div class="card" data-id="${c.id}"><div class="q">${md(c.question)}</div>
       <div class="a">${md(c.answer)}</div>
       <div class="row"><button class="ghost act" data-q="1">忘了</button>
         <button class="ghost act" data-q="3">模糊</button>
         <button class="ghost act" data-q="5">记住了</button>
         <span class="meta">复习 ${c.reps} 次 · 间隔 ${c.interval} 天</span>
         <button class="ghost delc" data-id="${c.id}">删除</button></div></div>`).join("")
    : `<div class="empty">还没有卡片。用上方按钮从对话生成抽认卡。</div>`;
  $$(".card .act").forEach((b) => b.addEventListener("click", async () => {
    const id = b.closest(".card").dataset.id;
    await post("/api/card/review", { id: Number(id), quality: Number(b.dataset.q) });
    await post("/api/game/bump", { action: "review" });
    toast("已记录，下次复习已排期"); loadCards(); renderGame(await api("/api/game"));
  }));
  $$(".card .delc").forEach((b) => b.addEventListener("click", async () => {
    await post("/api/card/delete", { id: Number(b.dataset.id) }); loadCards();
  }));
}
$("#loadCards").addEventListener("click", loadCards);
async function loadArtifacts() {
  if (!state.sid) { $("#artifactList").innerHTML = `<div class="empty">先去对话导师聊几句，再来生成产物。</div>`; return; }
  const list = await api("/api/artifacts?sid=" + state.sid);
  $("#artifactList").innerHTML = list.length ? list.map((a) =>
    `<div class="artifact"><h4>${a.title} · v${a.version}</h4><pre>${md(a.content)}</pre></div>`).join("")
    : `<div class="empty">还没有产物。点上方按钮生成。</div>`;
}
$$(".practice-actions button").forEach((b) => b.addEventListener("click", async () => {
  if (!state.sid) { toast("请先去对话导师建会话"); return; }
  status("生成中…");
  await post("/api/artifact", { sid: state.sid, kind: b.dataset.kind, subject: $("#subjectSelect").value });
  await post("/api/game/bump", { action: "artifact" });
  await loadArtifacts(); toast("已生成"); status("就绪");
  renderGame(await api("/api/game"));
}));

// ---------- 设置 ----------
function fillSettings(cfg) {
  $("#providerSelect").value = cfg.provider;
  $("#baseUrl").value = cfg.base_url || "";
  $("#apiKey").value = "";
  $("#apiKey").placeholder = cfg.api_key_set ? "已设置密钥（留空保留）" : "输入 API Key";
  $("#modelName").value = cfg.model || "";
  $("#ollamaUrl").value = cfg.ollama_base_url || "";
  $("#ollamaModel").value = cfg.ollama_model || "";
  toggleFields();
}
function toggleFields() {
  const p = $("#providerSelect").value;
  $("#apiFields").style.display = p === "openai" ? "block" : "none";
  $("#ollamaFields").style.display = p === "ollama" ? "block" : "none";
}
$("#providerSelect").addEventListener("change", toggleFields);
$("#saveConfig").addEventListener("click", async () => {
  const patch = { provider: $("#providerSelect").value, base_url: $("#baseUrl").value.trim(),
    api_key: $("#apiKey").value.trim(), model: $("#modelName").value.trim(),
    ollama_base_url: $("#ollamaUrl").value.trim(), ollama_model: $("#ollamaModel").value.trim() };
  $("#configNote").textContent = "测试中…";
  const r = await post("/api/config", patch);
  state.provider = r.config.provider;
  $("#configNote").textContent = (r.ok ? "✅ " : "⚠️ ") + r.note;
  status("就绪 · " + providerName(state.provider));
  fillSettings(r.config);
  if (r.ok) petCue("done", 0);
});

init();
