"use strict";

const { createApp, ref, reactive, computed, onMounted, nextTick } = Vue;

/* ================= API 层 ================= */
const api = {
  async json(url, options) {
    const resp = await fetch(url, options);
    let data = {};
    try { data = await resp.json(); } catch (_) { /* 忽略非 JSON */ }
    return { ok: resp.ok, status: resp.status, data };
  },
  get(url) { return this.json(url); },
  post(url, body) {
    return this.json(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
  },
  startChat(task, session) { return this.post("/api/chat", { task, session }); },
  stop(runId) { return this.post("/api/stop/" + runId); },
  sessions() { return this.get("/api/sessions"); },
  sessionEntries(name) { return this.get("/api/session/" + encodeURIComponent(name)); },
  deleteSession(name) { return this.post("/api/session/delete", { name }); },
  config() { return this.get("/api/config"); },
};

/* ================= 工具函数 ================= */
function fmtTime(ts) {
  const d = new Date(ts * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function fmtCost(n) {
  return "$" + (Number(n) || 0).toFixed(6);
}

/* ================= 根组件 ================= */
const App = {
  setup() {
    /* ---- 状态 ---- */
    const session = ref("default");
    const runId = ref(null);
    const es = ref(null);
    const busy = ref(false);
    const items = ref([]);
    const sessions = ref([]);
    const config = reactive({ model: "", approval: "", workspace: "", mock: false });
    const stats = reactive({ rounds: 0, steps: 0, toolTime: 0, prompt: 0, completion: 0, cache: 0, cost: 0 });
    const connText = ref("空闲");
    const connState = ref("");
    const inputText = ref("");
    const chatEl = ref(null);
    let seq = 0;

    const cachePct = computed(() =>
      stats.prompt > 0 ? Math.round((stats.cache / stats.prompt) * 100) + "%" : "—"
    );
    const workspaceName = computed(() => {
      const ws = config.workspace || "";
      return ws.split(/[\\/]/).filter(Boolean).pop() || ws;
    });

    /* ---- 渲染辅助 ---- */
    function scroll() {
      nextTick(() => { if (chatEl.value) chatEl.value.scrollTop = chatEl.value.scrollHeight; });
    }
    function addItem(item) {
      item.id = ++seq;
      items.value.push(item);
      scroll();
    }
    function setStatus(text, cls) {
      connText.value = text;
      connState.value = cls || "";
    }
    function resetStats() {
      stats.rounds = 0; stats.steps = 0; stats.toolTime = 0;
      stats.prompt = 0; stats.completion = 0; stats.cache = 0; stats.cost = 0;
    }

    /* ---- 事件 → 视图 ---- */
    function handleEvent(ev, replay = false) {
      switch (ev.type) {
        case "user":
          if (replay) addItem({ kind: "user", text: ev.content });
          break;
        case "llm":
          stats.rounds += 1;
          if (!replay) {
            addItem({ kind: "chip", cls: "llm", text: `⇄ LLM ${ev.model || ""} · ${ev.elapsed}s` });
          }
          break;
        case "tool":
          stats.steps += 1;
          stats.toolTime += Number(ev.elapsed || 0);
          addItem({
            kind: "tool",
            name: ev.name,
            ok: !!ev.ok,
            elapsed: ev.elapsed,
            open: false,
            argsText: Object.keys(ev.arguments || {}).length ? JSON.stringify(ev.arguments, null, 2) : "",
            output: ev.output || "",
            diffLines: (ev.diff || "").split("\n")
              .filter((l) => l.length)
              .map((l) => {
                let cls = "";
                if (l.startsWith("+")) cls = "add";
                else if (l.startsWith("-")) cls = "del";
                else if (l.startsWith("@") || l.startsWith("diff") || l.startsWith("---") || l.startsWith("+++")) cls = "hdr";
                return { cls, text: l + "\n" };
              }),
          });
          break;
        case "context": {
          const parts = ["dropped_groups", "truncated", "summarized"]
            .filter((k) => ev[k]).map((k) => `${k}=${ev[k]}`);
          addItem({ kind: "chip", cls: "", text: "上下文压缩 " + parts.join(" ") });
          break;
        }
        case "parse_error":
          addItem({ kind: "chip", cls: "warn", text: "输出解析失败，已要求模型重试" });
          break;
        case "error":
          addItem({ kind: "chip", cls: "err", text: ev.message || "发生错误" });
          break;
        case "stop":
          addItem({ kind: "chip", cls: "warn", text: ev.reason || "已停止" });
          break;
        case "usage":
          stats.prompt = ev.prompt_tokens ?? stats.prompt;
          stats.completion = ev.completion_tokens ?? stats.completion;
          stats.cache = ev.cache_hit_tokens ?? stats.cache;
          stats.cost = ev.cost_usd ?? stats.cost;
          break;
        case "final":
          addItem({ kind: "final", text: ev.content || "（无输出）", replay });
          break;
        case "done":
          if (!replay) finishRun();
          break;
      }
    }

    /* ---- 主流程 ---- */
    async function sendTask() {
      const task = inputText.value.trim();
      if (!task || busy.value) return;
      addItem({ kind: "user", text: task });
      inputText.value = "";
      busy.value = true;
      setStatus("运行中", "running");
      const { ok, data } = await api.startChat(task, session.value);
      if (!ok) {
        addItem({ kind: "chip", cls: "err", text: data.error || "启动失败" });
        finishRun();
        return;
      }
      runId.value = data.run_id;
      es.value = new EventSource("/api/events/" + runId.value);
      es.value.onmessage = (e) => {
        try { handleEvent(JSON.parse(e.data)); } catch (_) { /* 忽略坏事件 */ }
      };
      es.value.onerror = () => { /* EventSource 自动重连 */ };
    }

    function finishRun() {
      if (es.value) { es.value.close(); es.value = null; }
      runId.value = null;
      busy.value = false;
      setStatus("空闲", "");
      refreshSessions();
    }

    async function stopRun() {
      if (!runId.value) return;
      setStatus("正在停止", "busy");
      await api.stop(runId.value);
    }

    /* ---- 会话管理 ---- */
    async function refreshSessions() {
      const { ok, data } = await api.sessions();
      if (ok) sessions.value = data.slice().sort((a, b) => b.updated - a.updated);
    }

    async function loadSession(name) {
      const { ok, data } = await api.sessionEntries(name);
      if (!ok || !data.length) return;
      data.forEach((entry) => {
        if (entry.type === "event" && entry.event) handleEvent(entry.event, true);
      });
    }

    async function switchSession(name) {
      if (busy.value) return;
      if (es.value) { es.value.close(); es.value = null; }
      runId.value = null;
      session.value = name;
      items.value = [];
      resetStats();
      setStatus("加载中", "busy");
      await loadSession(name);
      setStatus("空闲", "");
      refreshSessions();
    }

    function newSession() {
      if (busy.value) return;
      switchSession("session-" + Date.now().toString(36));
    }

    async function deleteSession(name) {
      if (busy.value) return;
      await api.deleteSession(name);
      if (name === session.value) {
        session.value = "default";
        items.value = [];
        resetStats();
        await loadSession("default");
      }
      refreshSessions();
    }

    /* ---- 初始化 ---- */
    async function loadConfig() {
      const { ok, data } = await api.config();
      if (!ok) return;
      Object.assign(config, data);
    }

    async function init() {
      await loadConfig();
      await refreshSessions();
      await loadSession(session.value);
    }
    onMounted(init);

    return {
      session, busy, items, sessions, config, stats, cachePct, workspaceName,
      connText, connState, inputText, chatEl,
      sendTask, stopRun, switchSession, newSession, deleteSession, fmtTime, fmtCost,
    };
  },
  template: `
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <span class="brand-logo">▣</span>
        <span class="brand-name">coding-agent</span>
        <span class="brand-tag">HARNESS</span>
      </div>
      <div class="conn">
        <span class="dot" :class="connState"></span>
        <span>{{ connText }}</span>
      </div>
    </header>

    <div class="layout">
      <aside class="sidebar">
        <div class="workspace-card">
          <div class="ws-label">工作区</div>
          <div class="ws-name" :title="config.workspace">{{ workspaceName }}</div>
        </div>
        <div class="sidebar-head">
          <span>会话</span>
          <button class="ghost-btn" type="button" @click="newSession" :disabled="busy">＋ 新会话</button>
        </div>
        <div class="session-list">
          <div v-if="!sessions.length" class="session-sub">暂无会话，点击上方新建</div>
          <div v-for="s in sessions" :key="s.name"
               class="session-item" :class="{ active: s.name === session }"
               @click="switchSession(s.name)">
            <span class="session-ico">💬</span>
            <div class="session-meta">
              <div class="session-name">{{ s.name }}</div>
              <div class="session-sub">{{ s.entries }} 条记录 · {{ fmtTime(s.updated) }}</div>
            </div>
            <button class="session-del" type="button" title="删除会话"
                    @click.stop="deleteSession(s.name)">×</button>
          </div>
        </div>
        <div class="sidebar-foot">
          <span class="badge">模型 {{ config.model }}</span>
          <span class="badge">权限 {{ config.approval }}</span>
        </div>
      </aside>

      <main class="chat-pane">
        <div class="chat" ref="chatEl">
          <div v-if="!items.length" class="empty">
            <div class="empty-logo">▣</div>
            <p class="empty-title">描述你想要构建的内容</p>
            <p class="empty-hint">agent 会自动规划、调用工具并完成它；每一步工具调用都会摊开在时间线上。</p>
          </div>

          <template v-for="it in items" :key="it.id">
            <div v-if="it.kind === 'user'" class="msg user">{{ it.text }}</div>
            <div v-else-if="it.kind === 'final'" class="msg final" :class="{ replay: it.replay }">{{ it.text }}</div>
            <div v-else-if="it.kind === 'chip'" class="chip" :class="it.cls">{{ it.text }}</div>

            <div v-else-if="it.kind === 'tool'" class="tool-card" :class="it.ok ? 'ok' : 'fail'">
              <div class="tool-head" @click="it.open = !it.open">
                <span class="rail"></span>
                <span class="ticon">{{ it.ok ? "✓" : "✕" }}</span>
                <span class="tname">{{ it.name }}</span>
                <span class="tmeta">
                  <i :class="it.ok ? 'ok' : 'fail'">{{ it.ok ? "成功" : "失败" }}</i>
                  <em>{{ it.elapsed }}s</em>
                </span>
              </div>
              <div class="tool-body" v-if="it.open">
                <template v-if="it.argsText">
                  <h5>参数</h5>
                  <pre>{{ it.argsText }}</pre>
                </template>
                <template v-if="it.output">
                  <h5>{{ it.ok ? "结果" : "错误" }}</h5>
                  <pre>{{ it.output }}</pre>
                </template>
                <div v-if="it.diffLines.length" class="diff">
                  <h5>变更 diff</h5>
                  <pre><span v-for="(l, i) in it.diffLines" :key="i" :class="l.cls">{{ l.text }}</span></pre>
                </div>
              </div>
            </div>
          </template>
        </div>
      </main>
    </div>

    <footer class="composer-wrap">
      <div class="stats">
        <span>轮 <b>{{ stats.rounds }}</b></span>
        <span>步 <b>{{ stats.steps }}</b></span>
        <span>工具耗时 <b>{{ stats.toolTime.toFixed(2) }}s</b></span>
        <span>缓存命中 <b>{{ cachePct }}</b></span>
        <span>输出 <b>{{ stats.completion }} tok</b></span>
        <span>成本 <b>{{ fmtCost(stats.cost) }}</b></span>
      </div>
      <div class="composer">
        <textarea v-model="inputText" rows="1" :disabled="busy"
                  placeholder="描述你想要构建的内容…"
                  @keydown.enter.exact.prevent="sendTask"></textarea>
        <div class="composer-actions">
          <button class="btn btn-danger" type="button" :disabled="!busy" @click="stopRun">停止</button>
          <button class="btn btn-primary" type="button" :disabled="busy" @click="sendTask">发送 ↵</button>
        </div>
      </div>
    </footer>
  </div>
  `,
};

createApp(App).mount("#app");
