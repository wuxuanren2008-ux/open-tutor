"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
let state = { sid: null, subject: "", provider: "offline", stage: "hint", game: null,
              courseId: null, courseStage: "hint" };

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
function providerName(p) { return { offline: "离线导学", openai: "API 模式", ollama: "本地模型", subscription: "订阅账号" }[p] || p; }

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
  state.subscription = meta.config.subscription || "chatgpt";
  state.game = meta.game;
  applySkin(meta.game);

  const opts = meta.subjects.map((s) => `<option value="${s}">${s}</option>`).join("");
  $("#subjectSelect").innerHTML = `<option value="">通用 / 不限学科</option>` + opts;
  $("#examSelect").innerHTML = meta.exams.map((e) => `<option value="${e.code}">${e.name} (${e.score})</option>`).join("");

  renderStages(meta.stages || []);
  renderCourseStages(meta.stages || []);
  fillSettings(meta.config);
  fillQuota(meta.quota);
  renderQuota(meta.quota);
  renderGame(meta.game);
  loadCourseCenter();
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
  if (tab === "home") loadCourseCenter();
  if (tab === "growth") { const g = await api("/api/game"); renderGame(g); applySkin(g); }
  if (tab === "practice") { loadCards(); loadArtifacts(); }
  if (tab === "exam") loadBank();
  if (tab === "settings") renderQuota((await api("/api/quota")));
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
  // 订阅字段
  const kind = cfg.subscription || "chatgpt";
  $("#subKind").value = kind;
  $("#subCredential").value = "";
  $("#subModel").value = cfg.subscription_model || "";
  $("#subBase").value = cfg.subscription_base || "";
  updateSubKind();
  const set = { chatgpt: cfg.chatgpt_token_set, claude: cfg.claude_session_set, gemini: cfg.gemini_cookies_set }[kind];
  $("#subCredential").placeholder = set ? "已保存凭据（留空保留）；填新的则覆盖" : "粘贴登录凭据";
  toggleFields();
}
function toggleFields() {
  const p = $("#providerSelect").value;
  $("#apiFields").style.display = p === "openai" ? "block" : "none";
  $("#ollamaFields").style.display = p === "ollama" ? "block" : "none";
  $("#subscriptionFields").style.display = p === "subscription" ? "block" : "none";
}
function updateSubKind() {
  const kind = $("#subKind").value;
  const label = { chatgpt: "Access Token", claude: "Session Key", gemini: "Cookie 串" }[kind];
  $("#credLabel").textContent = label;
  $("#subBase").placeholder = { chatgpt: "https://chatgpt.com", claude: "https://claude.ai", gemini: "https://gemini.google.com" }[kind];
  ["chatgpt", "claude", "gemini"].forEach((k) => {
    const el = $("#howto-" + k); if (el) el.style.display = k === kind ? "block" : "none";
  });
  const btn = $("#oneClickLogin");
  if (btn) btn.dataset.kind = kind;
}

// ---------- 一键登录（弹窗登录自动回填）----------
let loginPollTimer = null;
$("#oneClickLogin").addEventListener("click", async () => {
  const kind = $("#subKind").value;
  const btn = $("#oneClickLogin");
  btn.disabled = true;
  $("#loginProgress").style.display = "flex";
  $("#loginMsg").textContent = "正在打开登录窗口…";
  $("#subNote").textContent = "";
  const r = await post("/api/sub/login/start", { kind: kind });
  if (!r.token) { $("#loginMsg").textContent = "启动失败"; btn.disabled = false; return; }
  clearInterval(loginPollTimer);
  loginPollTimer = setInterval(async () => {
    try {
      const s = await api("/api/sub/login/status?token=" + r.token);
      $("#loginMsg").textContent = s.note || "处理中…";
      if (s.done) {
        clearInterval(loginPollTimer);
        btn.disabled = false;
        $("#loginProgress").style.display = "none";
        if (s.success) {
          $("#subNote").textContent = "✅ " + s.note;
          const meta = await api("/api/meta");
          fillSettings(meta.config);
          renderQuota(meta.quota);
          petCue("done", 0);
        } else {
          $("#subNote").textContent = "⚠️ " + s.note + " 可展开下方「手动填写凭据」。";
        }
      }
    } catch (e) { /* 轮询中忽略瞬时错误 */ }
  }, 1500);
});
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

// ---------- 订阅账号直连 ----------
$("#subKind").addEventListener("change", async () => {
  updateSubKind();
  // 切换订阅时，凭据框占位按“是否已保存”更新
  const meta = await api("/api/meta");
  const kind = $("#subKind").value;
  const set = { chatgpt: meta.config.chatgpt_token_set, claude: meta.config.claude_session_set, gemini: meta.config.gemini_cookies_set }[kind];
  $("#subCredential").placeholder = set ? "已保存凭据（留空保留）；填新的则覆盖" : "粘贴登录凭据";
  $("#subNote").textContent = "";
});
function subscriptionPatch() {
  const kind = $("#subKind").value;
  const cred = $("#subCredential").value.trim();
  const patch = { provider: "subscription", subscription: kind,
    subscription_model: $("#subModel").value.trim(), subscription_base: $("#subBase").value.trim() };
  if (cred) {
    if (kind === "chatgpt") patch.chatgpt_token = cred;
    else if (kind === "claude") patch.claude_session = cred;
    else if (kind === "gemini") patch.gemini_cookies = cred;
  }
  return patch;
}
$("#saveSub").addEventListener("click", async () => {
  $("#subNote").textContent = "保存中…";
  const r = await post("/api/config", subscriptionPatch());
  state.provider = r.config.provider;
  fillSettings(r.config);
  $("#subNote").textContent = "订阅设置已保存。建议点「测试连接」确认可用。";
  status("就绪 · 订阅账号");
});
$("#testSub").addEventListener("click", async () => {
  // 先把当前填写保存，再测试
  $("#subNote").textContent = "保存并测试中，可能需要几十秒…";
  await post("/api/config", subscriptionPatch());
  const r = await post("/api/test-model", {});
  $("#subNote").textContent = (r.ok ? "✅ " : "⚠️ ") + r.note;
  if (r.ok) petCue("done", 0);
});

// ---------- 本地订阅额度 ----------
function renderQuota(q) {
  if (!q) return;
  if (state.provider === "subscription") {
    const sub = { chatgpt: "ChatGPT", claude: "Claude", gemini: "Gemini" }[state.subscription || "chatgpt"] || "会员";
    $("#qmName").textContent = sub + " 会员";
    $("#qmNum").textContent = "订阅额度";
    $("#qmBar").style.width = "100%";
    $("#qmBar").style.background = "";
    if ($("#quotaDetail")) $("#quotaDetail").innerHTML =
      `<b>${sub} 会员额度</b>：由订阅方管理，本软件不扣本地账本。<br><span class="sub">本地已发起 ${q.local_calls || 0} 次调用</span>`;
    return;
  }
  const num = q.unlimited ? "不限" : `${q.remaining} / ${q.total} ${q.unit_label}`;
  $("#qmName").textContent = q.name || "我的套餐";
  $("#qmNum").textContent = num;
  $("#qmBar").style.width = (q.unlimited ? 8 : q.percent) + "%";
  $("#qmBar").style.background = (!q.unlimited && q.percent >= 90) ? "#ff6b7a" : "";
  if ($("#quotaDetail")) {
    $("#quotaDetail").innerHTML = `<b>${q.name || "我的套餐"}</b> · ${q.unlimited ? "不限额度" : `已用 ${q.used} / ${q.total} ${q.unit_label}，剩余 ${q.remaining} ${q.unit_label}`}<br>
      <span class="sub">${q.note ? "备注：" + q.note + "<br>" : ""}最近扣费：${q.last_charge || "—"}</span>`;
  }
}
function fillQuota(q) {
  if (!q) return;
  $("#quotaName").value = q.name || "";
  $("#quotaTotal").value = q.total || 0;
  $("#quotaUnit").value = q.unit || "token";
  $("#quotaNote").value = q.note || "";
}
$("#saveQuota").addEventListener("click", async () => {
  const patch = { name: $("#quotaName").value.trim(), total: $("#quotaTotal").value,
    unit: $("#quotaUnit").value, note: $("#quotaNote").value.trim() };
  // note 字段这里当作套餐备注；最近扣费由后端另存，不覆盖
  const q = await post("/api/quota/config", patch);
  renderQuota(q); toast("额度设置已保存"); petCue("done", 0);
});
$("#resetQuota").addEventListener("click", async () => {
  const q = await post("/api/quota/reset", {});
  renderQuota(q); toast("已把已用额度清零");
});

// ---------- 课程中心 ----------
async function loadCourseCenter() {
  const data = await api("/api/academy");
  const box = $("#courseCenter");
  const groups = data.subjects || [];
  if (!groups.length) {
    box.innerHTML = `<div class="course-empty">还没有课程。<br>点右上角「＋ 新建课程」，比如「高等数学」「会计学原理」，再上传讲义就能开始导学。</div>`;
    return;
  }
  box.innerHTML = groups.map((g) => {
    const initial = (g.name || "课").slice(0, 1);
    const cards = g.courses.map((c) => {
      // 导入的课程标题形如「第3课 · 导数」，把序号提出来做成角标
      const m = /^第(\d+)课\s*·\s*(.*)$/.exec(c.title || "");
      const order = m ? `<span class="cc-order">${m[1]}</span>` : "";
      const shown = m ? m[2] : c.title;
      return `<div class="course-card" data-cid="${c.id}">
         <div class="cc-top"><span class="cc-icon">📘</span>${order}<span class="cc-del" data-del="${c.id}">✕</span></div>
         <h4>${shown}</h4>
         <div class="cc-meta">${c.created_at ? c.created_at.slice(0, 10) : ""}</div>
         <div class="cc-docs">📄 ${c.doc_count} 篇讲义</div>
       </div>`;
    }).join("");
    return `<div class="subject-block">
      <div class="subject-title"><span class="subj-icon">${initial}</span>${g.name}</div>
      <div class="course-grid">${cards}</div></div>`;
  }).join("");
  $$(".course-card").forEach((el) => el.addEventListener("click", (e) => {
    if (e.target.dataset.del) { e.stopPropagation(); return; }
    openCourse(el.dataset.cid);
  }));
  $$(".cc-del").forEach((el) => el.addEventListener("click", async (e) => {
    e.stopPropagation();
    if (confirm("删除这门课及其讲义？")) {
      await post("/api/course/delete", { id: el.dataset.del });
      toast("已删除"); loadCourseCenter();
    }
  }));
}

$("#newCourseBtn").addEventListener("click", async () => {
  const meta = await api("/api/meta");
  const subjOpts = meta.subjects.map((s) => `<option value="${s}">${s}</option>`).join("");
  const wrap = document.createElement("div");
  wrap.className = "cardbox";
  wrap.style.marginBottom = "12px";
  wrap.innerHTML = `<div class="new-course-form">
    <input id="ncSubject" list="subjList" placeholder="科目（可输入新的）" style="flex:1">
    <datalist id="subjList">${subjOpts}</datalist>
    <input id="ncTitle" placeholder="课程名，如 第1章 函数极限" style="flex:1.4">
    <button class="primary" id="ncOk">创建</button>
    <button class="ghost" id="ncCancel">取消</button></div>`;
  $("#courseCenter").prepend(wrap);
  $("#ncCancel").addEventListener("click", () => wrap.remove());
  $("#ncOk").addEventListener("click", async () => {
    const subject = $("#ncSubject").value.trim();
    const title = $("#ncTitle").value.trim();
    if (!title) { toast("请填课程名"); return; }
    const r = await post("/api/course/new", { subject, title });
    wrap.remove(); toast("课程已创建"); openCourse(r.id);
  });
  $("#ncSubject").focus();
});

// ---------- 导入文件夹：每篇讲义 → 一课 ----------
const IMPORT_EXT = [".txt", ".md", ".markdown", ".json", ".csv", ".html", ".htm", ".xml", ".docx", ".pdf"];
const IMPORT_MAX_FILES = 300;

function importPanel(html) {
  const p = $("#importPanel");
  p.hidden = false;
  p.innerHTML = html;
  return p;
}

function readFileB64(file) {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => resolve("");
    reader.readAsDataURL(file);
  });
}

$("#importFolderBtn").addEventListener("click", () => {
  const p = $("#importPanel");
  p.hidden = false;
  p.innerHTML = `<div class="import-row">
      <b>导入文件夹</b>
      <span class="sub">选一个文件夹，里面每篇讲义会变成一课，按「第1课 → 第2课 → …」顺序排列。</span>
      <button class="primary sm" id="importPick">选择文件夹</button>
      <button class="ghost sm" id="importCancel">取消</button>
    </div>
    <div class="sub import-tip">支持 ${IMPORT_EXT.join(" ")}；其他类型会跳过。单次最多 ${IMPORT_MAX_FILES} 个文件。</div>`;
  $("#importPick").addEventListener("click", () => $("#importFolderInput").click());
  $("#importCancel").addEventListener("click", () => { p.hidden = true; p.innerHTML = ""; });
});

$("#importFolderInput").addEventListener("change", async (e) => {
  const picked = Array.from(e.target.files || []);
  e.target.value = "";
  if (!picked.length) return;

  const supported = picked.filter((f) => IMPORT_EXT.includes(("." + f.name.split(".").pop()).toLowerCase()));
  if (!supported.length) {
    importPanel(`<div class="import-row"><b>没有可导入的文件</b>
      <span class="sub">所选文件夹里没有 ${IMPORT_EXT.join(" / ")} 类型的讲义。</span>
      <button class="ghost sm" id="importClose">知道了</button></div>`);
    $("#importClose").addEventListener("click", () => { $("#importPanel").hidden = true; });
    return;
  }
  if (supported.length > IMPORT_MAX_FILES) {
    importPanel(`<div class="import-row"><b>文件太多</b>
      <span class="sub">选中 ${supported.length} 个可用文件，单次最多 ${IMPORT_MAX_FILES} 个。请先整理文件夹或分批导入。</span>
      <button class="ghost sm" id="importClose">知道了</button></div>`);
    $("#importClose").addEventListener("click", () => { $("#importPanel").hidden = true; });
    return;
  }

  // 科目名默认取所选文件夹的顶层名（webkitRelativePath 第一段）
  const rel = supported[0].webkitRelativePath || "";
  const folderName = rel.includes("/") ? rel.split("/")[0] : "";
  const meta = await api("/api/meta");
  const subjOpts = (meta.subjects || []).map((s) => `<option value="${s}">${s}</option>`).join("");
  importPanel(`<div class="import-row">
      <b>准备导入 ${supported.length} 篇讲义</b>
      <span class="sub">每篇会变成一课，标题自动加「第N课 · 」。科目默认取文件夹名，可改。</span>
    </div>
    <div class="import-row">
      <input id="importSubject" list="importSubjList" value="${folderName || "导入课程"}" placeholder="科目名" style="flex:1">
      <datalist id="importSubjList">${subjOpts}</datalist>
      <button class="primary sm" id="importGo">开始导入</button>
      <button class="ghost sm" id="importAbort">取消</button>
    </div>
    <div id="importProgress" class="import-progress" hidden>
      <div class="import-bar"><span id="importBarFill"></span></div>
      <div class="sub" id="importStatus">准备中…</div>
    </div>`);
  $("#importAbort").addEventListener("click", () => { $("#importPanel").hidden = true; });

  $("#importGo").addEventListener("click", async () => {
    const subject = ($("#importSubject").value || "").trim();
    $("#importGo").disabled = true;
    $("#importAbort").disabled = true;
    $("#importProgress").hidden = false;
    const fill = $("#importBarFill");
    const label = $("#importStatus");

    const files = [];
    for (let i = 0; i < supported.length; i++) {
      const f = supported[i];
      const b64 = await readFileB64(f);
      files.push({ path: f.webkitRelativePath || f.name, content_b64: b64 });
      const pct = Math.round(((i + 1) / supported.length) * 70);
      fill.style.width = pct + "%";
      label.textContent = `读取文件 ${i + 1} / ${supported.length}：${f.name}`;
    }
    fill.style.width = "75%";
    label.textContent = "正在解析并建课…";
    status("导入文件夹…");

    const r = await post("/api/course/import", { files, subject });
    fill.style.width = "100%";

    if (r.error) {
      label.textContent = "导入失败：" + r.error;
      $("#importGo").disabled = false;
      $("#importAbort").disabled = false;
      status("就绪");
      return;
    }

    const skipped = r.skipped_files || [];
    importPanel(`<div class="import-row">
        <b>导入完成：成功 ${r.imported} 课${r.skipped ? "，跳过 " + r.skipped + " 个" : ""}</b>
        <span class="sub">科目：${(r.subjects || []).join("、") || subject || "导入课程"}</span>
        <button class="ghost sm" id="importClose">收起</button>
      </div>
      ${(r.courses || []).length ? `<ol class="import-list">${r.courses.map((c) =>
        `<li><b>${c.title}</b><span class="sub">${c.chars} 字 · ${c.source}</span></li>`).join("")}</ol>` : ""}
      ${skipped.length ? `<div class="sub import-tip">已跳过：${skipped.map((s) =>
        `${s.name}（${s.reason}）`).join("；")}</div>` : ""}`);
    $("#importClose").addEventListener("click", () => { $("#importPanel").hidden = true; });
    status("就绪");
    toast(`已导入 ${r.imported} 课`);
    petCue("board", 0);
    loadCourseCenter();
  });
});

async function openCourse(cid) {
  const data = await api("/api/course?id=" + encodeURIComponent(cid));
  if (data.error) { toast(data.error); return; }
  state.courseId = cid;
  $("#courseTitle").textContent = data.course.title;
  $("#courseSub").textContent = data.course.subject + " · 上传的讲义会作为这节课的课本";
  renderDocList(data.documents || []);
  const box = $("#courseChat"); box.innerHTML = "";
  (data.messages || []).forEach((m) => {
    const d = document.createElement("div");
    d.className = "msg " + m.role; d.innerHTML = md(m.content); box.appendChild(d);
  });
  if (!(data.messages || []).length) $("#courseChatEmpty")?.remove();
  box.scrollTop = box.scrollHeight;
  state.courseStage = "hint";
  syncCourseStage();
  await goto("course");
}

function renderDocList(docs) {
  $("#docList").innerHTML = docs.length ? docs.map((d) =>
    `<div class="doc-item"><span class="dn">📄 ${d.filename}</span>
       <span class="dm">${d.chars}字</span><span class="dx" data-del="${d.id}">✕</span></div>`).join("")
    : `<div class="sub">还没上传讲义。点下面按钮上传。</div>`;
  $$(".doc-item .dx").forEach((el) => el.addEventListener("click", async () => {
    await post("/api/document/delete", { id: Number(el.dataset.del) });
    renderDocList(await (await api("/api/course?id=" + state.courseId)).documents);
    toast("已删除讲义");
  }));
}

$("#docUpload").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  status("解析文稿…");
  const b64 = await new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.readAsDataURL(file);
  });
  const r = await post("/api/document/upload", { course_id: state.courseId, filename: file.name, content_b64: b64 });
  e.target.value = "";
  if (r.error) { toast(r.error); status("就绪"); return; }
  renderDocList(await (await api("/api/course?id=" + state.courseId)).documents);
  toast("已上传：" + (r.note || file.name)); petCue("board", 0); status("就绪");
});

function renderCourseStages(stages) {
  $("#courseStageBar").innerHTML = stages.map((s) =>
    `<div class="stage-item ${s.id === state.courseStage ? "active" : ""}" data-stage="${s.id}">
       <span class="si">${s.icon}</span><div><b>${s.name}</b><small>${s.desc}</small></div></div>`).join("");
  $$("#courseStageBar .stage-item").forEach((el) => el.addEventListener("click", () => setCourseStage(el.dataset.stage)));
}
function setCourseStage(stage) {
  state.courseStage = stage;
  $$("#courseStageBar .stage-item").forEach((el) => el.classList.toggle("active", el.dataset.stage === stage));
  $$("#courseStepper .chip[data-stage]").forEach((el) => el.classList.toggle("active", el.dataset.stage === stage));
  const info = { hint: "💡 提示阶段", walk: "✏️ 演练阶段", check: "🛑 检查站", quiz: "🧪 测验阶段" };
  $("#courseStageNow").textContent = info[stage] || info.hint;
  petCue(stage, 0);
}
function syncCourseStage() { setCourseStage(state.courseStage); }
$$("#courseStepper .chip[data-stage]").forEach((el) => el.addEventListener("click", () => setCourseStage(el.dataset.stage)));

async function sendCourse() {
  const input = $("#courseInput");
  const q = input.value.trim();
  if (!q || !state.courseId) return;
  const box = $("#courseChat"); $("#courseChatEmpty")?.remove();
  const u = document.createElement("div"); u.className = "msg user"; u.textContent = q; box.appendChild(u);
  const wait = document.createElement("div"); wait.className = "msg assistant"; wait.textContent = "结合讲义思考中…"; box.appendChild(wait);
  box.scrollTop = box.scrollHeight; input.value = ""; status("正在生成…");
  const r = await post("/api/course/chat", { course_id: state.courseId, question: q, stage: state.courseStage });
  if (r.error) { wait.textContent = "⚠️ " + r.error; if (r.quota) renderQuota(r.quota); status("就绪"); return; }
  wait.innerHTML = `<span class="stage-tag">${state.courseStage}</span>` + md(r.reply);
  box.scrollTop = box.scrollHeight;
  if (r.quota) renderQuota(r.quota);
  $("#courseQuotaNote").textContent = r.charged ? "已扣本地额度" : "本次不扣费";
  petCue(state.courseStage === "hint" ? "done" : state.courseStage, q.length);
  status("就绪 · " + providerName(state.provider));
}
$("#courseSend").addEventListener("click", sendCourse);
$("#courseInput").addEventListener("keydown", (e) => { if (e.ctrlKey && e.key === "Enter") sendCourse(); });
$("#courseBack").addEventListener("click", () => goto("home"));
$("#courseDelete").addEventListener("click", async () => {
  if (!state.courseId || !confirm("删除这门课及其讲义？")) return;
  await post("/api/course/delete", { id: state.courseId });
  toast("已删除"); state.courseId = null; goto("home");
});

init();
