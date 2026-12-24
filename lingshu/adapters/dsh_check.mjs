/** 安装自检。仅由 dsh-bridge check 在临时用户目录内调用，不加载用户 profile。 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { toolDefinitions } from "./dsh_session.mjs";
import * as plugin from "./dsh_plugin.mjs";

const [root, binary, home, stamp] = process.argv.slice(2);
assert.equal(home, join(process.cwd(), "synthetic"));
assert.equal(process.env.DSH_HOME, process.cwd());
const prepared = JSON.parse(readFileSync(0, "utf8"));
assert.equal(prepared.name, new URL("./dsh_host.mjs", import.meta.url).href);
assert.equal(prepared.config.bindingFile, join(process.cwd(), "demo.lsbind"));
assert.equal(prepared.config.dshRoot, root);
assert.equal(prepared.config.binary, binary);
const { Context, Session, beforePrompt, Prompt, Tools, Native } = await plugin.hostModules(root);
const require = createRequire(join(root, "package.json"));
/** 功能名：定位自检的宿主部件。适用条件：固定安装位置。
 * 子功能：复用原生会话和智能体循环。不适用条件：加载用户配置和外部模型。 */
const load = id => import(pathToFileURL(require.resolve("@deepseek-ai/" + id)).href);
const [{ default: Commands }, { default: Projections }, { default: Agents }, { default: Loop },
  { createUserMessage }] = await Promise.all([
  "dsh-commands", "dsh-session-projection", "dsh-agent", "dsh-agent-loop", "dsh-llm",
].map(load));
const ctx = new Context(), fibers = [];
const signal = AbortSignal.timeout(90000);
const query = "展馆时刻";
let serial = 0;

/** 功能名：建立隔离的原生会话。适用条件：临时用户目录和虚构身份。
 * 子功能：由真实循环创建智能体并接收输入。不适用条件：恢复真实用户资料。 */
function actor(id) {
  return ctx.agentLoop.create(id, { provider: "offline", model: "fixture" }, { cwd: process.cwd() });
}

let turns = 0;
/** 功能名：在模型边界给出固定答复。适用条件：合成问题进入 DSH 循环。
 * 子功能：检查私有回调内容没有混入本轮输入。不适用条件：测量真实模型回答质量。 */
async function* stream(request) {
  assert.ok(!JSON.stringify(request.messages).includes("合成展馆周二开放"));
  turns++;
  yield { type: "block-start", index: 0, blockType: "text" };
  yield { type: "text-delta", index: 0, text: "收到" };
  yield { type: "block-end", index: 0, block: { type: "text", text: "收到" } };
  yield { type: "finish", reason: "stop" };
}

/** 功能名：注入离线答复。适用条件：自检专用的全新上下文。
 * 子功能：只注册固定答复，不读取服务密钥。不适用条件：装入现有宿主。 */
function offline(inner) {
  inner.provide("llm", { prepareCall: async config => ({ config, adapterDefaults: {}, stream }) });
}

/** 功能名：调用原生执行器。适用条件：自检进程已装配合成会话。
 * 子功能：断言拒绝与成功分支。不适用条件：调用实际模型或旧记忆。 */
async function call(agent, operation, args, denied = false) {
  const calls = [{ type: "tool-call", id: "trial-" + ++serial,
    name: "lingshu_" + operation, arguments: JSON.stringify(args) }];
  const batch = await ctx.tools.execute({ agent, calls, signal });
  const result = batch.results[0].result;
  assert.equal(Boolean(result.isError), denied);
  return result.value;
}

/** 功能名：用临时审核人核对一笔合成写入。适用条件：自检中的独立本机窗口。
 * 子功能：核对列表、版本、提交凭据和回执。不适用条件：签发真实授权或自动核准业务资料。 */
async function review(url, id) {
  const { origin } = new URL(url);
  const page = await fetch(url, { signal, redirect: "error" });
  const secret = (await page.text()).match(/name="lingshu-session" content="([a-f0-9]{64})"/)[1];
  /** 功能名：调用本机页面。适用条件：已打开临时复核页。
   * 子功能：携带同源标记和本页会话。不适用条件：远程调用。 */
  async function post(action, params) {
    const r = await fetch(origin + "/api", {
      method: "POST", headers: { Origin: origin, "Content-Type": "application/json", "X-Lingshu": secret },
      body: JSON.stringify({ op: "managed", action, params }), signal, redirect: "error",
    });
    assert.equal(r.ok, true);
    return r.json();
  }
  const pageData = await post("list", { verification: "unverified" });
  assert.equal(pageData.review_scope, "project:demo");
  assert.deepEqual(pageData.scopes, { "project:demo": ["review"] });
  assert.equal(pageData.hits.length, 1);
  const [hit] = pageData.hits;
  assert.equal(hit.id, id);
  assert.equal(hit.excerpt, "合成展馆周二开放。");
  const { receipt } = await post("verify", { confirmed: true, data: {
    token: "evidence", scope: hit.scope, id, expected: hit.version, basis: "合成时刻表", evidence: "demo-3",
  } });
  assert.equal(receipt.committed_state, "verified");
  return receipt.version;
}

try {
  const { default: Approval } = await load("dsh-user-approval");
  for (const item of [Session, ...beforePrompt, Prompt, Tools, Native, Commands,
    ...(beforePrompt.length ? [] : [Projections]), Approval, Agents, offline, Loop]) {
    const fiber = ctx.plugin(item);
    fibers.push(fiber);
    await fiber;
  }
  // 有同名命令时保留原服务。再用宿主真实注册器验证中途失败可以原位重装。
  const drop = ctx.commands.register({ name: "lingshu-review", description: "合成占位",
    recordInput: false, handler: () => ({ kind: "success", text: "合成" }) });
  try {
    const prior = ctx.commands.find(undefined, "lingshu-review");
    assert.throws(() => plugin.mount(ctx, {}, { binary }), /command_conflict/);
    assert.equal(ctx.commands.find(undefined, "lingshu-review"), prior);
    assert.ok(!toolDefinitions(ctx.tools).some(t => t.name.startsWith("lingshu_")));
  } finally {
    await drop();
  }
  const partial = {
    tools: ctx.tools, sessions: ctx.sessions, commands: ctx.commands, logger: ctx.logger,
    /** 功能名：模拟后置监听不可用。适用条件：隔离宿主自检。
     * 子功能：前置注册用原生服务，准入监听失败。不适用条件：向真实会话发事件。 */
    on(event, ...args) {
      if (event === "agent/pre-step") throw new Error("listener_failed");
      return ctx.on(event, ...args);
    },
  };
  assert.throws(() => plugin.mount(partial, {}, { binary }), /listener_failed/);
  assert.ok(!ctx.commands.find(undefined, "lingshu-review"));
  assert.ok(!toolDefinitions(ctx.tools).some(t => t.name.startsWith("lingshu_")));

  /** 功能名：计数装配钩子。适用条件：宿主可展示活动钩子。
   * 子功能：直接关闭后应回到原计数。不适用条件：替宿主卸载其他插件。 */
  const countHooks = () => ctx.fiber?.getEffects?.().filter(e => e.label === "lingshu.dispatch").length;
  const before = countHooks();
  const direct = plugin.mount(ctx, {}, { binary });
  if (before !== undefined) assert.equal(countHooks(), before + 1);
  await direct.close();
  assert.equal(countHooks(), before);
  assert.ok(!ctx.commands.find(undefined, "lingshu-review"));
  assert.ok(!toolDefinitions(ctx.tools).some(t => t.name.startsWith("lingshu_")));

  const entry = ctx.plugin(plugin, { dshRoot: root, binary, write: true });
  fibers.push(entry);
  await entry;
  const writer = await actor("writer"), judge = await actor("reviewer"), other = await actor("other");
  const base = { home, stamp, account: "example", subject: "author", recordScope: "project:demo" };
  const events = [];
  let url;
  await call(writer, "read", { query }, true);
  ctx.lingshu.bind(writer, { ...base, write: true, routes: [["开馆", query]], onRecall: e => events.push(e) });
  let failOpen = false;
  ctx.lingshu.bind(judge, { ...base, subject: "judge", openReview: value => {
    if (failOpen) throw new Error("session_denied");
    url = value;
  } });
  ctx.lingshu.bind(other, { ...base, recordScope: "session:other" });
  const item = { token: "first", part: "library", title: query, content: "合成展馆周二开放。" };
  const { receipt } = await call(writer, "write", item);
  assert.equal(receipt.committed_state, "unverified");
  assert.ok((await call(writer, "write", item)).receipt.duplicate);
  assert.equal((await call(writer, "read", { query })).hits[0].use, "reference_only");
  await call(judge, "write", item, true);
  await call(other, "get", { id: receipt.id }, true);
  const warmed = await ctx.lingshu.preload(writer, query);
  assert.equal((await warmed()).hits.length, 0);
  /** 功能名：向原生收件箱交付合成提问。适用条件：本机自检。
   * 子功能：等待本次循环结束并检查实际答复次数。不适用条件：外部模型生成。 */
  async function turn(text = "何时开馆？") {
    const before = turns;
    writer.followup(createUserMessage({ source: { kind: "user" }, content: [{ type: "text", text }] }));
    await writer.whenIdle();
    assert.equal(turns, before + 1);
  }
  await turn();
  assert.equal(events.length, 0);
  assert.equal((await ctx.commands.execute(writer, "/lingshu-review", [], signal)).result.kind, "error");
  const response = await ctx.commands.execute(judge, "/lingshu-review", [], signal);
  assert.equal(response.result.kind, "success");
  assert.ok(url && !response.result.text.includes(url));
  const prior = url;
  failOpen = true;
  assert.equal((await ctx.commands.execute(judge, "/lingshu-review", [], signal)).result.kind, "error");
  failOpen = false;
  url = undefined;
  assert.equal((await ctx.commands.execute(judge, "/lingshu-review", [], signal)).result.kind, "success");
  assert.equal(url, prior);
  const version = await review(url, receipt.id);
  await turn("今天聊点别的");
  assert.equal(events.length, 0);
  await turn();
  assert.equal(events.length, 1);
  assert.equal(events[0].result.hits[0].version, version);
  assert.equal((await warmed()).hits[0].version, version);
  await call(writer, "withdraw", { id: receipt.id, expected: version, token: "stop" });
  await turn();
  assert.equal(events.length, 1);
  assert.equal((await warmed()).hits.length, 0);
  await ctx.lingshu.revoke(writer);
  await assert.rejects(async () => warmed());
  await call(writer, "read", { query }, true);
  await ctx.lingshu.revoke(judge);
  await assert.rejects(fetch(url, { signal: AbortSignal.timeout(3000), redirect: "error" }),
    err => ["ECONNREFUSED", "ECONNRESET", "UND_ERR_SOCKET"].includes(err.cause?.code));
  await fibers.pop().dispose();
  assert.ok(!toolDefinitions(ctx.tools).some(t => t.name.startsWith("lingshu_")));
  assert.ok(!ctx.commands.list(judge).some(c => c.name === "lingshu-review"));

  // 第二次加载只使用命令行生成的条目，宿主不再编写绑定代码。
  const adapter = await import(prepared.npmEntry ?? prepared.name);
  if (prepared.npmEntry) {
    // 使用临时账户核对本地补丁，并确认权限被调换时不能加载插件。
    const cli = fileURLToPath(new URL("./cli.mjs", prepared.npmEntry));
    const patch = JSON.parse(execFileSync(process.execPath, [cli, "patch", "--binary", binary,
      "--dsh-root", root, "--binding", prepared.config.bindingFile],
    { shell: false, windowsHide: true, timeout: 25000, encoding: "utf8" }));
    assert.deepEqual(patch, [{ id: "furongjun1999-dsh-memory-v1", disabled: false, config: prepared.config }]);
    await assert.rejects(adapter.apply(ctx, { ...prepared.config, write: !prepared.config.write }), /binding_rejected/);
    await assert.rejects(adapter.apply(ctx, { ...prepared.config, bindingSha256: "0".repeat(64) }), /binding_rejected/);
  }
  const installed = ctx.plugin(adapter, prepared.config);
  fibers.push(installed);
  await installed;
  assert.equal(ctx.lingshu.bind, undefined);
  const answers = [];
  ctx.on("approval/request", async req => {
    answers.push({ agent: req.agent, tool: req.toolName });
    return answers.length === 1 ? "rejected" : "allowed-once";
  });
  await call(writer, "read", { query }, true);
  assert.equal((await ctx.commands.execute(other, "/lingshu-connect", [], signal)).result.kind, "error");
  await turn("/lingshu-connect");
  assert.equal(answers.length, 0);
  // 禁止弹窗时，命令必须当场告知原因，恢复策略也不会自动补发申请。
  ctx.approval.setPolicy(writer, "never");
  const disabled = await ctx.commands.execute(writer, "/lingshu-connect", [], signal);
  assert.equal(disabled.result.kind, "error");
  assert.match(disabled.result.text, /never.*ask/);
  ctx.approval.setPolicy(writer, "ask");
  await turn();
  assert.equal(answers.length, 0);
  assert.equal((await ctx.commands.execute(writer, "/lingshu-connect", [], signal)).result.kind, "success");
  await turn();
  await turn();
  assert.equal(answers.length, 1);
  assert.match((await ctx.commands.execute(writer, "/lingshu-status", [], signal)).result.text, /拒绝/);
  await call(writer, "read", { query }, true);
  // 同一轮有策略变更、运行时提醒及唯一一条直接文字，核实原生收件箱确实交付了三种来源。
  const sources = [];
  const off = ctx.on("agent/pre-step", ({ agent, messages }, next) => {
    if (agent === writer) sources.push(messages.map(m => m.source?.kind));
    return next();
  }, { prepend: true });
  ctx.approval.setPolicy(writer, "never");
  ctx.approval.setPolicy(writer, "ask");
  writer.inject(createUserMessage({
    source: { kind: "runtime-context", form: "snapshot", sections: [] },
    content: [{ type: "text", text: "<system-reminder>合成提醒</system-reminder>" }],
  }));
  await ctx.commands.execute(writer, "/lingshu-connect", [], signal);
  await turn();
  off();
  assert.ok(sources.some(kinds => kinds.includes("runtime-context") && kinds.includes("user-approval")
    && kinds.filter(kind => kind === "user").length === 1));
  assert.equal(answers.length, 2);
  assert.ok(answers.every(a => a.agent === writer && a.tool === "lingshu-connect"));
  const result = await call(writer, "write", { ...item, token: "host" });
  assert.equal(result.receipt.committed_state, "unverified");
  assert.equal((await call(writer, "read", { query })).hits[0].use, "reference_only");
  assert.equal((await ctx.lingshu.recall(writer, query)).hits.length, 0);
  await call(other, "get", { id: result.receipt.id }, true);
  await call(writer, "withdraw", { id: result.receipt.id, expected: result.receipt.version, token: "host-stop" });
  assert.equal((await ctx.commands.execute(other, "/lingshu-disconnect", [], signal)).result.kind, "error");
  await call(writer, "read", { query });
  assert.equal((await ctx.commands.execute(writer, "/lingshu-disconnect", [], signal)).result.kind, "success");
  await call(writer, "read", { query }, true);
  await fibers.pop().dispose();
  assert.ok(!ctx.commands.list(writer).some(c => c.name.startsWith("lingshu-")));
  assert.ok(!toolDefinitions(ctx.tools).some(t => t.name.startsWith("lingshu_")));
  console.log("LINGSHU_HOST_OK");
} finally {
  for (const fiber of fibers.reverse()) await fiber.dispose();
}
console.log("LINGSHU_DSH_OK");
