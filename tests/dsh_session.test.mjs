import test from "node:test";
import childProcess from "node:child_process";
import { EventEmitter } from "node:events";
import { syncBuiltinESMExports } from "node:module";
import { PassThrough } from "node:stream";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { attach, connect } from "../scripts/dsh_session.mjs";
import { legacyConflict, mount, provide } from "../lingshu/adapters/dsh_plugin.mjs";
import { mountHost } from "../lingshu/adapters/dsh_host.mjs";
import { cueOf, firstText, sessionProof } from "../lingshu/adapters/dsh_chat.mjs";

/** 功能名：搭建可控的会话分派现场。适用条件：使用合成会话、工具表和授权映射。
 * 子功能：模拟直连或插件的启动、原生命令、撤下工具和释放连接的时点及错误。不适用条件：真实 DSH 另做本机联调。 */
function fixture(options = {}) {
  const tools = new Map(), sessions = new Map(), grants = new Map();
  const commands = new Map(), agents = new Map(), cleanup = [];
  let created, disposed, unload, preStep, opened = 0, closed = 0, calls = 0;
  const ctx = {
    sessions,
    agents,
    approval: { request: options.approve, effectivePolicy: options.policy ?? (() => "ask") },
    commands: { register: command => {
      commands.set(command.name, command);
      return () => { commands.delete(command.name); };
    } },
    logger: { warn: message => options.warnings?.push(message) },
    inject(needs, install) {
      assert.deepEqual(needs, ["sessionQuery"]);
      let release;
      install({ sessionQuery: options.provider, effect: start => { release = start(); } });
      return { dispose: release };
    },
    on(name, fn) {
      if (name === "session/created") {
        created = fn;
        return () => { created = undefined; };
      }
      if (name === "agent/pre-step") {
        preStep = fn;
        return () => { preStep = undefined; };
      }
      if (options.plugin && name === "agent/disposed") return () => {};
      assert.equal(name, "session/disposed");
      const prior = disposed;
      disposed = session => { prior?.(session); fn(session); };
      return () => {};
    },
    effect(fn) {
      if (options.plugin) {
        cleanup.push(fn());
        unload = () => Promise.all(cleanup.map(stop => stop()));
      } else unload = fn();
    },
    tools: {
      definitions: agent => options.prior ?? [...tools.values(), ...(agent?.extra ?? [])],
      /** 功能名：登记测试工具。适用条件：宿主装配本次插件。
       * 子功能：返回注销函数，模拟撤下工具后的异常。不适用条件：不向实际宿主注册。 */
      register(tool) {
        tools.set(tool.name, tool);
        return () => {
          tools.delete(tool.name);
          return options.unregister?.(tool.name);
        };
      },
    },
  };
  class Context {
    /** 功能名：模拟传输插件。适用条件：测试传入临时连接参数。
     * 子功能：统计启动次数，允许控制启动与释放。不适用条件：不启动标准流子进程。 */
    plugin(_, config) {
      if (!config) return { dispose() {} };
      ++opened;
      options.open?.(config.args);
      this.journal = config.args[config.args.indexOf("--session") + 1];
      const pending = Promise.resolve(options.start?.());
      return Object.assign(pending, {
        /** 功能名：回报连接关闭。适用条件：装配过的测试连接收到释放请求。
         * 子功能：每次计数并返回模拟等待结果。不适用条件：不自行合并重复关闭。 */
        dispose() { ++closed; return options.dispose?.(); },
      });
    }
    tools = { execute: async ({ calls: [call] }) => {
      ++calls;
      await options.respond?.(call);
      const value = { content: [{ text: JSON.stringify({
        journal: this.journal, access_stamp: options.stamp, ...options.envelope,
      }) }] };
      return { results: [{ result: { value } }] };
    } };
  }
  const manager = options.host ? mountHost(ctx, { Context }, options.host) : options.plugin ? mount(ctx, { Context }, {
    python: process.execPath, write: options.write,
  }) : attach(ctx, { Context }, {
    resolve: agent => grants.get(agent), limit: options.limit ?? 8, python: "python",
    managed: options.managed, indexed: options.indexed, write: options.write, autoFile: options.autoFile,
    onReview: options.onReview, requireIssued: options.requireIssued, legacy: options.legacy, records: options.records,
  });
  function bind(id, journal) {
    const session = { id };
    sessions.set(id, session);
    const agent = { session };
    if (options.host) {
      session.header = Object.freeze({ id, isSeeded: false });
      session.firstLiveSeq = 0;
      if (options.restored !== id) created?.(session);
      agent.id = id;
      agents.set(id, agent);
    }
    grants.set(agent, Object.freeze({ session, home: "/home", journal }));
    return agent;
  }
  return {
    bind, grants, manager, tools, disposed, unload, commands, sessions, agents,
    get preStep() { return preStep; },
    read: agent => tools.get("lingshu_read").execute({ query: "青桥" }, { agent }),
    stats: () => [opened, calls, closed],
  };
}

test("迁移读者校验授权版本、摘要与交付时点", async t => {
  assert.throws(() => fixture({ requireIssued: true }), /invalid_access/);
  const home = mkdtempSync(join(tmpdir(), "lingshu-issued-"));
  const head = join(home, "read-access.head.json"), seal = join(home, "read-access.json");
  const record = JSON.stringify({ example: 1 });
  const stamp = createHash("sha256").update(record).digest("hex");
  const marker = JSON.stringify({ format: "issued-access/1", revision: 1, stamp });
  let args, interrupted = false;
  const f = fixture({ managed: true, requireIssued: true, stamp, open: a => { args = a; },
    respond: () => { if (interrupted) writeFileSync(head, "{}"); } });
  t.after(async () => { await f.unload(); rmSync(home, {recursive: true}); });
  const a = f.bind("A", "A");
  f.grants.set(a, Object.freeze({ ...f.grants.get(a), home, account: "site", subject: "u" }));
  writeFileSync(seal, marker);
  await assert.rejects(f.read(a));
  writeFileSync(head, record);
  assert.equal((await f.read(a)).journal, "A");
  assert.ok(args.includes("--require-issued"));
  const legacy = Object.freeze({ ticket: "a".repeat(64), tenant: "trial" });
  const bridge = { managed: true, requireIssued: true, legacy, stamp };
  for (const extra of [{ requireIssued: false }, { onReview: () => {} }, { legacy: { ...legacy } }])
    assert.throws(() => fixture({ ...bridge, ...extra }), /invalid_access/);
  for (const name of ["cg", "stg", "mcp__old__mdcg_get", "mdcg_write", "lingshu_write"])
    assert.throws(() => fixture({ ...bridge, prior: [{ name }] }), /legacy_conflict/);
  for (const enabled of [true, false]) {
    let sent;
    const other = fixture({ ...bridge, open: values => { args = values; },
      respond: c => { sent = c; },
      envelope: enabled ? { format: "lingshu-transfer-read/1", use: "reference_only" } : {} });
    const b = other.bind("A", "A");
    other.grants.set(b, Object.freeze({ ...other.grants.get(b), home, account: "site", subject: "u" }));
    assert.equal(other.tools.has("stg") || other.tools.has("lingshu_write"), false);
    const read = other.tools.get("cg").execute({ op: "read", query: "合成" }, { agent: b });
    if (enabled) assert.equal((await read).journal, "A");
    else await assert.rejects(read);
    assert.equal(sent.name, "mcp__lingshu__cg");
    assert.equal(args[args.indexOf("--legacy-ticket") + 1], legacy.ticket);
    assert.equal(args[args.indexOf("--legacy-tenant") + 1], "trial");
    await other.unload();
  }
  interrupted = true;
  await assert.rejects(f.read(a));
});

test("受管交付复核当前旁文件，冲突不读取另一槽", async t => {
  const home = mkdtempSync(join(tmpdir(), "lingshu-access-"));
  const head = join(home, "read-access.head.json"), state = join(home, "read-access.state.0.json");
  const raw = Buffer.alloc(1048577, 97);
  const stamp = createHash("sha256").update(raw).digest("hex");
  const pointer = { bytes: raw.length, format: "issued-access-side/1", revision: 20, stamp };
  writeFileSync(head, JSON.stringify(pointer));
  writeFileSync(join(home, "read-access.json"), JSON.stringify({format: "issued-access/1", revision: 20, stamp}));
  writeFileSync(join(home, "read-access.state.1.json"), raw);
  let interrupt = false;
  const f = fixture({ managed: true, requireIssued: true, stamp,
    respond: () => { if (interrupt) writeFileSync(state, Buffer.alloc(raw.length, 98)); } });
  t.after(async () => { await f.unload(); rmSync(home, {recursive: true}); });
  const agent = f.bind("A", "A");
  f.grants.set(agent, Object.freeze({ ...f.grants.get(agent), home, account: "site", subject: "u" }));
  await assert.rejects(f.read(agent));
  writeFileSync(state, raw);
  assert.equal((await f.read(agent)).journal, "A");
  for (const change of [{revision: 21}, {extra: 1}, {bytes: raw.length + 1}]) {
    writeFileSync(head, JSON.stringify({...pointer, ...change}));
    await assert.rejects(f.read(agent));
  }
  writeFileSync(head, JSON.stringify(pointer));
  interrupt = true;
  await assert.rejects(f.read(agent));
});

test("写入可附编目，角色仅由授权端提供", async () => {
  let args;
  const f = fixture({ write: true, indexed: true, open: a => { args = a; } });
  const agent = f.bind("A", "A");
  f.grants.set(agent, Object.freeze({ ...f.grants.get(agent), write: true, writerRole: "复核员" }));
  const schema = f.tools.get("lingshu_write").parameters;
  assert.deepEqual(schema.required, ["token", "content"]);
  assert.deepEqual(Object.keys(schema.properties.recall.properties).sort(), ["aliases", "function_name", "purposes"]);
  await f.read(agent);
  assert.ok(args.includes("--indexed"));
  assert.ok(args.includes("--writer-role=复核员"));
  await f.unload();
});

test("自动编目只传给有写资格的会话", async () => {
  assert.throws(() => fixture({autoFile:true, managed:true}), /invalid_access/);
  const calls = [];
  const f = fixture({write:true, autoFile:true, open: args => calls.push(args)});
  const a = f.bind("A", "A"), b = f.bind("B", "B");
  f.grants.set(a, Object.freeze({...f.grants.get(a), write:true}));
  await f.read(a);
  await f.read(b);
  assert.deepEqual(calls.map(args => args.includes("--auto-file")), [true, false]);
  assert.ok(calls.every(args => args.includes("--indexed")));
  await f.unload();
});

test("动态接入不降级为静态私库，不借用其他会话编号", async () => {
  const f = fixture({ managed: true });
  const a = f.bind("A", "A");
  await assert.rejects(f.read(a));
  const grant = { ...f.grants.get(a), account: "U", subject: "one" };
  f.grants.set(a, Object.freeze({ ...grant, journal: "B" }));
  await assert.rejects(f.read(a));
  f.grants.set(a, Object.freeze({ ...grant, write: true }));
  await assert.rejects(f.read(a));
  assert.deepEqual(f.stats(), [0, 0, 0]);
  assert.deepEqual([...f.tools.keys()], ["lingshu_read", "lingshu_get", "lingshu_next", "lingshu_history"]);
  assert.equal(typeof f.manager.review, "function");
  assert.equal(f.tools.has("lingshu_review"), false);
  await f.unload();
});

test("并发首读复用连接，满额拒绝，无身份不启用", async () => {
  const f = fixture({ limit: 1 });
  const a = f.bind("one", "A"), b = f.bind("two", "B");
  assert.equal(f.tools.has("lingshu_write"), false);
  await assert.rejects(f.read(undefined));
  await assert.rejects(f.read({ session: a.session }));
  assert.deepEqual(f.stats(), [0, 0, 0]);
  await Promise.all([f.read(a), f.read(a)]);
  await assert.rejects(f.read(b));
  assert.deepEqual(f.stats(), [1, 2, 0]);
  await f.manager.revoke(a);
  await assert.rejects(f.read(a));
  assert.equal((await f.read(b)).journal, "B");
  await f.unload();
  assert.deepEqual(f.stats(), [2, 3, 2]);
  assert.equal(f.tools.size, 0);
});

test("注销后同名会话只接新授权，旧对象失效", async () => {
  const f = fixture();
  const a = f.bind("one", "A");
  await f.read(a);
  f.disposed(a.session);
  const b = f.bind("one", "B");
  await assert.rejects(f.read(a));
  assert.equal((await f.read(b)).journal, "B");
  await f.manager.close();
  assert.deepEqual(f.stats(), [2, 2, 2]);
});

test("首次访问前撤权，只有重新授权才可启动", async () => {
  const f = fixture();
  const a = f.bind("one", "A");
  await f.manager.revoke(a);
  await assert.rejects(f.read(a));
  assert.deepEqual(f.stats(), [0, 0, 0]);
  f.grants.set(a, Object.freeze({ ...f.grants.get(a) }));
  assert.equal((await f.read(a)).journal, "A");
  await f.unload();
});

test("启动过程中撤权不发送工具请求", async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const f = fixture({ start: () => gate });
  const a = f.bind("one", "A");
  const reading = f.read(a);
  await new Promise(resolve => setImmediate(resolve));
  const closing = f.manager.revoke(a);
  release();
  await assert.rejects(reading);
  await closing;
  assert.deepEqual(f.stats(), [1, 0, 1]);
  await f.unload();
});

test("换账户时扣留旧响应，复查新授权", async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const f = fixture({ respond: () => gate });
  const a = f.bind("one", "A");
  const reading = f.read(a);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(f.stats(), [1, 1, 0]);
  f.grants.set(a, Object.freeze({ session: a.session, home: "/other", journal: "B" }));
  release();
  await assert.rejects(reading);
  assert.equal((await f.read(a)).journal, "B");
  await f.unload();
  assert.deepEqual(f.stats(), [2, 2, 2]);
});

test("发布库由冻结的宿主授权绑定，退出项目后重开更窄的连接", async () => {
  const opened = [];
  const f = fixture({ open: args => opened.push(args) });
  const a = f.bind("one", "A");
  const grant = { ...f.grants.get(a), scopeHome: "/pub", domain: "team" };
  for (const readScopes of [["public"], Object.freeze(["session:B"]), Object.freeze(["public", "public"])]) {
    f.grants.set(a, Object.freeze({ ...grant, readScopes }));
    await assert.rejects(f.read(a));
  }
  assert.equal(opened.length, 0);
  f.grants.set(a, Object.freeze({ ...grant, readScopes: Object.freeze(["project:p", "public"]) }));
  await f.read(a);
  f.grants.set(a, Object.freeze({ ...grant, readScopes: Object.freeze(["public"]) }));
  await f.read(a);
  assert.deepEqual(opened[0].slice(-8), ["--scope-home", "/pub", "--domain", "team",
    "--read-scope", "project:p", "--read-scope", "public"]);
  assert.deepEqual(opened[1].slice(-6), ["--scope-home", "/pub", "--domain", "team",
    "--read-scope", "public"]);
  assert.equal(opened[1].includes("project:p"), false);
  await f.unload();
});

const human = (id, text = "做什么菜？") => ({
  id, role: "user", source: { kind: "user" }, content: [{ type: "text", text }],
});

function turns(t, options = {}) {
  const home = mkdtempSync(join(tmpdir(), "lingshu-t-"));
  const access = join(home, "read-access.json");
  writeFileSync(access, "{}");
  const calls = [], results = [], warnings = [], rows = [];
  const f = fixture({
    managed: true, warnings, stamp: createHash("sha256").update("{}").digest("hex"),
    respond: call => { calls.push(call); return options.respond?.(); },
    onReview: options.onReview ?? (value => results.push(value)),
  });
  t.after(async () => { await f.unload(); rmSync(home, { recursive: true }); });
  const agent = f.bind("A", "A"), { session } = agent;
  session.isOwnSeq = seq => seq >= 2 && seq < 10;
  const grant = Object.freeze({ session, home, journal: "A", account: "U", subject: "one",
    reviewScope: "session", turnReview: Object.freeze({ matter: "周末", history: () => rows }) });
  f.grants.set(agent, grant);
  const send = async (messages, decision = { kind: "enter", messages }, signal = new AbortController().signal) => {
    let count = 0;
    const result = await f.preStep({ agent, messages, signal, turn: 7, step: 2 }, async () => {
      ++count;
      return decision;
    });
    assert.equal(count, 1);
    assert.equal(result, decision);
  };
  return { f, agent, send, grant, results, calls, warnings, rows, access };
}

test("只随受管宿主订阅，按用户原件顺序联想，不改输入和工具表", async t => {
  assert.throws(() => fixture({ onReview() {} }), /invalid_access/);
  const disabled = fixture({ managed: true });
  assert.equal(disabled.preStep, undefined);
  await disabled.unload();
  const { f, agent, send, rows, calls, results } = turns(t);
  for (const seq of [2, 9]) rows.push({ session: agent.session, ref: "r" + seq,
    event: { type: "user/message", seq, data: human("m" + seq, "私有原话") } });
  const q = human("new", "给我爸");
  q.content.push({ type: "text", text: "做什么菜？" });
  const messages = [q, { ...human("notice"), source: { kind: "runtime-context" } }];
  const before = structuredClone(messages);
  await send([q], { kind: "enter", messages });
  await send([q]);
  assert.deepEqual(messages, before);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].name, "mcp__lingshu__memory_review");
  assert.deepEqual(JSON.parse(calls[0].arguments), { matter: "周末", mode: "associate",
    originals: ["r2", "r9"], recent: 0, query: "给我爸做什么菜？" });
  assert.deepEqual(results, [{ agent, turn: 7, step: 2, messageId: "new", result: { journal: "A" } }]);
  assert.equal(f.tools.has("lingshu_review"), false);
  await f.manager.close();
  assert.equal(f.preStep, undefined);
});

test("自动步骤、混合附件、歧义、拒绝或改写不触发，原有步骤异常照常传递", async t => {
  const { f, send, agent } = turns(t);
  const q = human("q");
  for (const messages of [[], [q, human("other")], [human("blank", " ")], [human("long", "字".repeat(3201))],
    [{ ...q, role: "assistant" }], [{ ...q, source: { kind: "goal" } }], [{ ...q, source: undefined }],
    [{ ...q, content: [...q.content, { type: "image" }] }]]) await send(messages);
  await send([q], { kind: "reject" });
  await send([q], { kind: "enter", messages: [human(q.id, "替换")] });
  await send([q], { kind: "enter", messages: [human("other")] });
  await send([q], undefined, AbortSignal.abort());
  await assert.rejects(f.preStep({ agent, messages: [q], signal: new AbortController().signal },
    async () => { throw new Error("host"); }), /host/);
  assert.deepEqual(f.stats(), [0, 0, 0]);
});

test("错会话、继承事件、当前消息、乱序、非用户来源都不能拼成原件清单", async t => {
  const { agent, send, rows, calls } = turns(t);
  const event = { type: "user/message", seq: 3, data: human("old") };
  const row = { session: agent.session, event: { ...event, seq: 4 }, ref: "r" };
  const invalid = [{ ...row, session: { ...agent.session } }, { ...row, event: { ...event, seq: 1 } },
    { ...row, event: { ...event, data: human("q2") } }, { ...row, event: { ...event, seq: 2 } },
    { ...row, event: { ...event, data: { ...event.data, source: { kind: "notice" } } } }];
  for (const [i, bad] of invalid.entries()) {
    rows.splice(0, rows.length, ...(i === 3 ? [row, bad] : [bad]));
    await send([human("q" + i)]);
  }
  assert.equal(calls.length, 0);
});

test("中途换证、改表或取消时不交付，宿主回调异常不影响步骤", async t => {
  for (const change of ["grant", "table", "cancel", "callback"]) {
    const control = new AbortController();
    let delivered = 0;
    const { f, agent, grant, access, send, warnings } = turns(t, {
      respond() {
        if (change === "grant") f.grants.set(agent, Object.freeze({ ...grant }));
        if (change === "table") writeFileSync(access, "changed");
        if (change === "cancel") control.abort();
      },
      onReview() { ++delivered; throw new Error("私密正文"); },
    });
    await send([human("q")], undefined, control.signal);
    assert.equal(delivered, Number(change === "callback"));
    assert.deepEqual(warnings, ["lingshu: turn review unavailable"]);
  }
});

/** 功能名：逐项核对宿主开关。
 * 适用条件：装配前传入错误类型的写入、受管、索引或自动编目开关。
 * 子功能：同时验证宿主调度入口和直接连接入口在载入部件前拒绝。
 * 不适用条件：不模拟账户凭据或真实会话。 */
test("宿主开关必须使用明确的布尔值", async () => {
  for (const key of ["write", "managed", "indexed", "autoFile"]) {
    for (const value of [0, 1, "false", null]) {
      const flags = { [key]: value };
      assert.throws(() => fixture(flags), /invalid_access/);
      await assert.rejects(connect({}, flags), /invalid_access/);
    }
  }
  const f = fixture({ write: true });
  const a = f.bind("A", "A");
  f.grants.set(a, Object.freeze({ ...f.grants.get(a), write: "false" }));
  await assert.rejects(f.read(a));
  assert.deepEqual(f.stats(), [0, 0, 0]);
  await f.unload();
});

/** 功能名：验证重复关闭共用一次逆序释放。
 * 适用条件：最后装配的传输部件暂停退出，尚未轮到依赖项。
 * 子功能：发起两次关闭，中途不再派发，传输完成后依次清理其余四项。
 * 不适用条件：不启动真实插件或进程。 */
test("直接连接并发关闭按逆序等待每个部件", { timeout: 2000 }, async () => {
  const session = { id: "A" }, order = [];
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  class Context {
    /** 功能名：标记部件卸载次序。适用条件：传入模拟部件名称。
     * 子功能：让最后装入的传输部件等待外部放行。不适用条件：不加载真实服务。 */
    plugin(id) {
      return {
        /** 功能名：记录一次释放。适用条件：模拟部件已装配。
         * 子功能：记录名称后按需等待。不适用条件：不改变会话。 */
        dispose() {
          order.push(id);
          if (id === "mcp") return gate;
          if (id === "tools") return link.close();
        },
      };
    }
  }
  const link = await connect(
    { Context, Session: "session", Prompt: "prompt", Tools: "tools", Native: "native", Mcp: "mcp" },
    { bound: session, sessions: new Map([["A", session]]), authorize: () => true }
  );
  const first = link.close(), second = link.close();
  try {
    await assert.rejects(link.call(session, "read", {}), /session_denied/);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(order, ["mcp"]);
  } finally {
    release();
    await Promise.all([first, second]);
  }
  assert.deepEqual(order, ["mcp", "native", "tools", "prompt", "session"]);
});

/** 功能名：核对卸载时的部分失败。
 * 适用条件：撤下一个工具时同步出错，另一个异步出错，已打开的连接还在释放。
 * 子功能：等所有连接和工具完成后汇总错误，重复卸载不重复释放。
 * 不适用条件：释放失败只记录结果，不为外部插件重做清理。 */
test("单个注销失败不阻断后续工具和连接回收", async () => {
  const removed = [];
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const f = fixture({
    dispose: () => gate,
    unregister: name => {
      removed.push(name);
      if (name === "lingshu_get") throw new Error("sync disposal");
      return Promise.reject(new Error("async disposal"));
    },
  });
  const a = f.bind("A", "A");
  await f.read(a);
  const pending = f.manager.close();
  const finished = Promise.allSettled([pending, f.manager.close()]);
  let done = false;
  finished.then(() => { done = true; });
  try {
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(removed, ["lingshu_get", "lingshu_read"]);
    assert.equal(f.tools.size, 0);
    assert.equal(done, false);
  } finally {
    release();
  }
  for (const result of await finished) {
    assert.equal(result.status, "rejected");
    assert.ok(result.reason instanceof AggregateError);
    assert.equal(result.reason.errors.length, 2);
  }
  assert.deepEqual(f.stats(), [1, 1, 1]);
});
/** 功能名：保留接入和回收两阶段的失败。
 * 适用条件：最后一个模拟部件启动失败，前一个部件退出时也失败。
 * 子功能：核对启动错误仍可辨别，逐项释放不因一次回收失败中断。
 * 不适用条件：只向宿主返回原因，不把诊断写入记忆或模型消息。 */
test("启动失败且清理出错时同时保留两层原因", async () => {
  const session = { id: "A" }, removed = [];
  const start = new Error("start"), release = new Error("release");
  class Context {
    /** 功能名：装配带故障的模拟部件。适用条件：测试传入序号。
     * 子功能：区分加载失败和回收失败。不适用条件：不建立外部连接。 */
    plugin(id) {
      const pending = id === 5 ? Promise.reject(start) : Promise.resolve();
      return Object.assign(pending, {
        /** 功能名：记录回收尝试。适用条件：当前模拟部件需要退出。
         * 子功能：记录序号并让第四项失败。不适用条件：不删除文件。 */
        dispose() {
          removed.push(id);
          if (id === 4) throw release;
        },
      });
    }
  }
  await assert.rejects(connect(
    { Context, Session: 1, Prompt: 2, Tools: 3, Native: 4, Mcp: 5 },
    { bound: session, sessions: new Map([["A", session]]), authorize: () => true }
  ), error => error instanceof AggregateError && error.errors[0] === start &&
              error.errors[1].errors[0] === release);
  assert.deepEqual(removed, [5, 4, 3, 2, 1]);
});

/** 功能名：验证注销回调同步重入。适用条件：工具注册器在退出时交还同一份关闭任务。
 * 子功能：检查每个工具只注销一次且外层能完成。不适用条件：不替第三方解除间接的循环等待。 */
test("同步重入的注销回调不会等待自己的关闭任务", { timeout: 2000 }, async () => {
  const removed = [];
  const f = fixture({
    unregister: name => {
      removed.push(name);
      return f.manager.close();
    },
  });
  await f.manager.close();
  assert.deepEqual(removed, ["lingshu_get", "lingshu_read"]);
});

test("受管入口只按冻结范围调用，主动调阅不接收未验证材料", async t => {
  const home = mkdtempSync(join(tmpdir(), "lingshu-records-"));
  const record = JSON.stringify({ example: 1 });
  const stamp = createHash("sha256").update(record).digest("hex");
  writeFileSync(join(home, "read-access.json"), JSON.stringify({ format: "issued-access/1", revision: 1, stamp }));
  writeFileSync(join(home, "read-access.head.json"), record);
  const opts = { managed: true, requireIssued: true, records: true, write: true, stamp };
  for (const invalid of [{ requireIssued: false }, { managed: false }, { indexed: true },
                         { records: "true" }, { onReview: () => {} }, { autoFile: true }])
    assert.throws(() => fixture({ ...opts, ...invalid }), /invalid_access/);
  const envelope = { format: "lingshu-records/1", use: "reference_only", hits: [], mode: "reviewed_only" };
  let args, last;
  const f = fixture({ ...opts, envelope, open: values => { args = values; }, respond: call => { last = call; } });
  t.after(async () => { await f.unload(); rmSync(home, {recursive: true}); });
  const a = f.bind("A", "A");
  const grant = { ...f.grants.get(a), home, account: "site", subject: "u" };
  f.grants.set(a, Object.freeze(grant));
  await assert.rejects(f.read(a));
  f.grants.set(a, Object.freeze({ ...grant, recordScope: "project:P", write: true }));
  await f.read(a);
  assert.ok(args.includes("--record-scope=project:P") && args.includes("--record-write") && !args.includes("--write"));
  assert.equal(last.name, "mcp__lingshu__memory_read");
  const schema = f.tools.get("lingshu_read").parameters;
  assert.deepEqual(schema.required, ["query"]);
  assert.deepEqual(schema.properties.date_by.enum, ["known", "occurred"]);
  assert.equal(schema.properties.scope, undefined);
  assert.equal(schema.properties.purpose.maxLength, 64);
  assert.equal(f.tools.get("lingshu_write").parameters.properties.occurred_on.format, "date");
  const request = { query: "青桥", purpose: "验收", since: "2024-01-03", date_by: "occurred" };
  await f.tools.get("lingshu_read").execute(request, { agent: a });
  assert.equal(last.name, "mcp__lingshu__memory_read");
  assert.deepEqual(JSON.parse(last.arguments), request);
  assert.equal(f.tools.has("lingshu_verify"), false);
  assert.equal(f.tools.has("lingshu_recall"), false);
  assert.ok(f.tools.has("lingshu_edit") && f.tools.has("lingshu_withdraw"));
  await f.manager.recall(a, "青桥");
  assert.equal(last.name, "mcp__lingshu__memory_recall");
  const preload = await f.manager.preload(a, "松林");
  envelope.hits = [{ verification: "unverified", use: "reference_only" }];
  await assert.rejects(preload());
  await assert.rejects(f.manager.recall(a, "松林"));
  await f.tools.get("lingshu_edit").execute({ id: "r", token: "t", expected: "v", title: "标题", content: "内容" }, { agent: a });
  assert.equal(last.name, "mcp__lingshu__memory_edit");
  const b = f.bind("B", "B");
  f.grants.set(b, Object.freeze({ ...f.grants.get(b), home, account: "site", subject: "v", recordScope: "project:P" }));
  await assert.rejects(f.tools.get("lingshu_withdraw").execute({ id: "r" }, { agent: b }));
  await assert.rejects(f.tools.get("lingshu_write").execute({}, { agent: b }));
});

/** 功能名：装配受管插件替身。适用条件：临时签发版和可控制的回执。
 * 子功能：固定真实对象、线索、审阅来源和释放时点。不适用条件：凭测试替身证明 DSH 可安装。 */
function installed(t, options = {}) {
  const home = mkdtempSync(join(tmpdir(), "lingshu-host-"));
  const raw = '{"synthetic":true}', stamp = createHash("sha256").update(raw).digest("hex");
  writeFileSync(join(home, "read-access.json"), JSON.stringify({ format: "issued-access/1", revision: 1, stamp }));
  writeFileSync(join(home, "read-access.head.json"), raw);
  const events = [], calls = [], warnings = [];
  const envelope = {
    format: "lingshu-records/1", use: "reference_only", mode: "reviewed_only",
    hits: [{ verification: "verified", use: "reviewed", content: "仅回调" }],
  };
  const f = fixture({ plugin: true, stamp, envelope, warnings,
    respond: call => { calls.push(call); return options.respond?.(call); } });
  t.after(async () => { await f.unload(); rmSync(home, { recursive: true }); });
  const agent = f.bind("A", "A");
  const grant = { home, stamp, account: "site", subject: "user", recordScope: "session:A",
    routes: [["开馆", "展馆"], ["展览", "展馆"], ["借阅", "图书"]], onRecall: item => events.push(item) };
  /** 功能名：推进一条准入消息。适用条件：可控现场。
   * 子功能：替换或拒绝下游准入，保留原决策。不适用条件：发送用户消息。 */
  async function turn(messages, decision = { kind: "enter", messages }, signal = new AbortController().signal) {
    const value = await f.preStep({ agent, messages, signal, turn: 1, step: 2 }, async () => decision);
    assert.equal(value, decision);
  }
  return { ...f, agent, grant, envelope, events, calls, warnings, turn };
}

test("安装插件仅在准入后按唯一主题召回，普通查证与核准分开", async t => {
  const f = installed(t);
  f.manager.bind(f.agent, f.grant);
  f.grant.routes[0][1] = "覆盖";
  assert.equal(f.tools.size, 4);
  assert.ok(!f.tools.has("lingshu_verify") && !f.tools.has("lingshu_review"));
  const command = f.commands.get("lingshu-review");
  assert.equal(command.recordInput, false);
  assert.equal((await command.handler({ agent: f.agent, signal: new AbortController().signal, rawInput: "" })).kind, "error");
  const q = human("a", "展览何时开馆");
  for (const messages of [[human("b", "借阅或开馆")], [human("c", "聊天")], [q, q],
    [{ ...q, source: { kind: "tool" } }], [{ ...q, content: [...q.content, { type: "image" }] }]])
    await f.turn(messages);
  await f.turn([q], { kind: "reject" });
  await f.turn([q], { kind: "enter", messages: [human("a", "开馆")] });
  await f.turn([q], undefined, AbortSignal.abort());
  assert.equal(f.calls.length, 0);
  await f.turn([q]);
  await f.turn([q]);
  assert.equal(f.events.length, 1);
  assert.equal(f.calls[0].name, "mcp__lingshu__memory_recall");
  assert.deepEqual(JSON.parse(f.calls[0].arguments), { query: "展馆" });
  f.envelope.hits = [];
  await f.turn([human("d", "开馆")]);
  f.envelope.hits = [{ verification: "unverified", use: "reference_only" }];
  await f.turn([human("e", "开馆")]);
  assert.equal(f.events.length, 1);
  assert.deepEqual(f.warnings, ["lingshu: recall unavailable"]);
});

test("安装插件拒绝旧工具共表、同号对象、过期授权和隐式写入", async t => {
  assert.throws(() => fixture({ plugin: true, prior: [{ name: "mcp__legacy__cg" }] }), /legacy_conflict/);
  const f = installed(t);
  await assert.rejects(f.read(f.agent));
  for (const changes of [{ write: true }, { write: "true" }, { stamp: "x" },
    { recordScope: "public" }, { recordScope: "session:B" }, { routes: [["", "a"]] }, { home: "relative" }])
    assert.throws(() => f.manager.bind(f.agent, { ...f.grant, ...changes }));
  f.manager.bind(f.agent, f.grant);
  assert.throws(() => f.manager.bind(f.agent, f.grant));
  const loaded = await f.manager.preload(f.agent, "展馆");
  const replacement = f.bind("A", "A");
  await assert.rejects(f.read(replacement));
  await assert.rejects(async () => loaded());
  f.manager.bind(replacement, f.grant);
  await f.read(replacement);
  f.disposed(replacement.session);
  await assert.rejects(f.read(replacement));
  assert.throws(() => f.manager.bind(replacement, f.grant));
  const after = f.bind("A", "A");
  f.manager.bind(after, f.grant);
  writeFileSync(join(f.grant.home, "read-access.head.json"), "{}");
  await assert.rejects(f.read(after));
  writeFileSync(join(f.grant.home, "read-access.head.json"), '{"synthetic":true}');
  await assert.rejects(f.read(after));
});

test("新轮即使含附件或多条原话也扣留迟到的召回，撤权后不再查询", async t => {
  for (const messages of [
    [human("b", "换个话题")],
    [{ ...human("b", "换个话题"), content: [{ type: "image" }] }],
    [human("b", "开馆"), human("c", "借阅")],
  ]) {
    let begin, finish;
    const ready = new Promise(resolve => { begin = resolve; });
    const delayed = new Promise(resolve => { finish = resolve; });
    const f = installed(t, { respond: () => { begin(); return delayed; } });
    f.manager.bind(f.agent, f.grant);
    const before = f.turn([human("a", "开馆")]);
    await ready;
    await f.turn(messages);
    finish();
    await before;
    assert.equal(f.events.length, 0);
    await f.manager.revoke(f.agent);
    await f.turn([human("d", "开馆")]);
    assert.equal(f.calls.length, 1);
  }
});

/** 功能名：模拟无需自写接线的本机场景。适用条件：临时签发文件和可控制的原生审批。
 * 子功能：按生成条目固定内容，接收无参命令，记录审批请求。不适用条件：生产账户和真实审批。 */
function localHost(t, answer = () => "allowed-once", options = {}) {
  const home = mkdtempSync(join(tmpdir(), "ls-host-"));
  const { account = "example", subject = "reader", session = "A", personal } = options;
  const sha = text => createHash("sha256").update(text).digest("hex");
  let head = '{"synthetic":true}';
  const raw = personal ? JSON.stringify({ account, dshRoot: home, format: "lingshu-dsh-personal/1",
    history: options.history, home, ingest: options.ingest, nonce: "a".repeat(48), operator: "robot", profile: home, recordScope: "self:" + subject,
    source: "anchor", subject, write: false }) : JSON.stringify({
    account, format: "lingshu-dsh-binding/1", home,
    recordScope: "session:" + session, session, stamp: sha(head), subject, write: false });
  if (personal) {
    const old = process.env.LINGSHU_DSH_PROFILE;
    process.env.LINGSHU_DSH_PROFILE = home;
    t.after(() => {
      if (old === undefined) delete process.env.LINGSHU_DSH_PROFILE;
      else process.env.LINGSHU_DSH_PROFILE = old;
    });
    head = JSON.stringify({ retired: ["off"], table: { account, identities: [subject],
      rights: options.ingest ? { ["self:" + subject]: { write: ["anchor"] } } : undefined,
      sessions: { anchor: subject, occupied: "kira" }, governance: {
        operators: { anchor: "robot" }, principals: { robot: "ai" },
        personal: { anchor: { binding: sha(raw), write: false, ingest: options.ingest, sources: options.history?.map(pair => pair[1]) } },
      } } });
  }
  const stamp = sha(head);
  writeFileSync(join(home, "read-access.json"), JSON.stringify({ format: "issued-access/1", revision: 1, stamp }));
  writeFileSync(join(home, "read-access.head.json"), head);
  const host = { bindingFile: join(home, "private.lsbind"), python: process.execPath, write: false,
    bindingSha256: createHash("sha256").update(raw).digest("hex") };
  if (personal) host.dshRoot = home;
  writeFileSync(host.bindingFile, raw);
  const prompts = [], warnings = [];
  const f = fixture({ plugin: true, host, stamp, warnings, ...options,
    approve(req) { prompts.push(req); return answer(req); },
    envelope: { format: "lingshu-records/1", use: "reference_only", mode: "reviewed_only", hits: [] } });
  t.after(async () => { await f.unload(); rmSync(home, { recursive: true }); });
  const agent = f.bind(session, session);
  const signal = new AbortController().signal;
  /** 功能名：发本机命令。适用条件：合成智能体已登记。
   * 子功能：检查命令不记输入。不适用条件：模型调用。 */
  function command(action, who = agent, rawInput = "") {
    const cmd = f.commands.get("lingshu-" + action);
    assert.equal(cmd.recordInput, false);
    return cmd.handler({ agent: who, rawInput, signal });
  }
  /** 功能名：模拟下一轮准入。适用条件：测试可控的输入、审批和取消时点。
   * 子功能：断言宿主决策仍是原对象。不适用条件：代替原生循环。 */
  async function turn(who = agent, messages = [human("ask")], decision = { kind: "enter", messages }, abort = signal) {
    const value = await f.preStep({ agent: who, messages, signal: abort }, async () => decision);
    assert.equal(value, decision);
  }
  return { ...f, home, host, raw, prompts, warnings, agent, command, turn };
}

test("本机连接仅由命令、本人原话与本轮审批共同开启，不复用已断开的预加载", async t => {
  const f = localHost(t);
  assert.equal(f.manager.bind, undefined);
  assert.equal(f.commands.has("lingshu-review"), false);
  assert.equal(f.tools.size, 4);
  await f.turn(f.agent, [human("chat", "/lingshu-connect")]);
  await assert.rejects(f.read(f.agent));
  assert.equal((await f.command("connect", f.agent, " other")).kind, "error");
  assert.equal((await f.command("connect")).kind, "success");
  await assert.rejects(f.read(f.agent));
  assert.equal(f.prompts.length, 0);
  await f.turn();
  assert.equal(f.prompts.length, 1);
  assert.ok(!f.prompts[0].reason.includes("reader"));
  assert.ok(!JSON.stringify(f.prompts[0].displayReason).includes("private.lsbind"));
  assert.ok(f.prompts[0].displayReason.zh.includes("example/reader"));
  assert.match((await f.command("status")).text, /只读/);
  await f.read(f.agent);
  const warmed = await f.manager.preload(f.agent, "场馆");
  await f.command("disconnect");
  await assert.rejects(f.read(f.agent));
  await f.command("connect");
  await f.turn();
  await assert.rejects(async () => warmed());
  await f.read(f.agent);
  assert.equal(f.prompts.length, 2);
});

/** 功能名：复核插件装配的原子性。适用条件：支持精确注销的本机注册器。
 * 子功能：命令冲突、后续监听和最终卸载钩子失败时核对工具、命令、监听均归还，原服务不变。
 * 不适用条件：无法注销的外部副作用。 */
test("插件和宿主装配后段失败时，只撤下自己的注册并允许原位重试", async t => {
  const { host } = localHost(t);
  for (const native of [false, true]) {
    const command = native ? "lingshu-status" : "lingshu-review";
    for (const at of ["command", "listener", "effect"]) {
      const outside = { name: command };
      const commands = new Map(), tools = new Map(), listeners = new Set();
      if (at === "command") commands.set(command, outside);
      const effects = new Set();
      let failing = true, stop;
      const ctx = {
        sessions: new Map(), agents: new Map(), logger: { warn() {} },
        commands: {
          /** 功能名：仿真命令登记。适用条件：宿主无预查入口。
           * 子功能：同名时报错，正常时返回注销句柄。不适用条件：替换已有命令。 */
          register(def) {
            if (commands.has(def.name)) throw new Error("command");
            commands.set(def.name, def);
            return () => { commands.delete(def.name); };
          },
        },
        tools: {
          definitions: () => [...tools.values()],
          /** 功能名：仿真原生工具。适用条件：隔离装配测试。
           * 子功能：记录实际占用和释放。不适用条件：调用工具。 */
          register(tool) {
            tools.set(tool.name, tool);
            return () => { tools.delete(tool.name); };
          },
        },
        /** 功能名：登记监听。适用条件：模拟工具已经注册。
         * 子功能：可使后置监听失败。不适用条件：投递真实事件。 */
        on(name, fn) {
          if (failing && at === "listener" && name === "agent/pre-step") throw new Error(at);
          listeners.add(fn);
          return () => { listeners.delete(fn); };
        },
        /** 功能名：仿真卸载。适用条件：登记钩子或在登记前失败。
         * 子功能：返回可撤销的卸载回调并显式记录占用。不适用条件：替代宿主的自动清理。 */
        effect(start) {
          if (failing && at === "effect") throw new Error(at);
          const cleanup = start();
          /** 功能名：释放测试钩子。适用条件：宿主登记成功。
           * 子功能：仅首次注销触发清理。不适用条件：调用别的钩子。 */
          const release = () => { if (effects.delete(release)) return cleanup(); };
          effects.add(release);
          stop = release;
          return release;
        },
      };
      /** 功能名：按原入口重装。适用条件：本次模拟注册现场。
       * 子功能：分别覆盖手工绑定和本机命令。不适用条件：修改用户配置。 */
      const start = () => native ? mountHost(ctx, {}, host) : mount(ctx, {}, host);
      assert.throws(start, new RegExp(at));
      assert.equal(tools.size, 0, at);
      assert.equal(listeners.size, 0, at);
      assert.deepEqual([...commands.values()], at === "command" ? [outside] : []);
      assert.equal(stop, undefined);
      if (at === "command") commands.delete(command);
      failing = false;
      const service = start();
      assert.ok(commands.has(command) && tools.has("lingshu_read"));
      await assert.rejects(provide({ provide() { throw new Error("service_conflict"); } }, service),
        /service_conflict/);
      assert.equal(tools.size + commands.size + listeners.size + effects.size, 0);
      const again = start();
      await Promise.all([again.close(), stop(), again.close()]);
      assert.equal(tools.size + commands.size + listeners.size + effects.size, 0);
    }
  }
});

/** 功能名：控制模拟复核页的握手与退出。适用条件：仅管道替身。
 * 子功能：可使初始化暂停、记录关窗信号、复用同一窗口。不适用条件：启动真实子进程或访问账户。 */
function reviewProcess(t, stuck = false) {
  const children = [];
  const stub = t.mock.method(childProcess, "spawn", () => {
    const child = new EventEmitter();
    children.push(child);
    child.signals = [];
    child.stdin = new PassThrough();
    child.stdout = new PassThrough();
    child.kill = (signal = "SIGTERM") => {
      child.signals.push(signal);
      if (signal === "SIGKILL") child.emit("close");
      return true;
    };
    if (!stuck) {
      child.stdin.once("data", () => child.stdout.write("http://127.0.0.1:2222/#review\n"));
      child.stdin.once("finish", () => child.emit("close"));
    }
    return child;
  });
  syncBuiltinESMExports();
  t.after(() => { stub.mock.restore(); syncBuiltinESMExports(); });
  const f = installed(t);
  return { ...f, children, show: () => f.commands.get("lingshu-review").handler({
    agent: f.agent, signal: new AbortController().signal, rawInput: "",
  }) };
}

test("初始化未完成时，撤权和卸载共用一次复核窗超时清理", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const f = reviewProcess(t, true);
  f.manager.bind(f.agent, { ...f.grant, openReview: () => assert.fail("未就绪") });
  const opening = f.show();
  const stopped = Promise.all([f.manager.revoke(f.agent), f.unload()]);
  const [child] = f.children;
  assert.equal(child.stdin.writableEnded, true);
  t.mock.timers.tick(3999);
  assert.deepEqual(child.signals, []);
  t.mock.timers.tick(1);
  assert.deepEqual(child.signals, ["SIGTERM"]);
  t.mock.timers.tick(1000);
  assert.deepEqual(child.signals, ["SIGTERM", "SIGKILL"]);
  await stopped;
  assert.equal((await opening).kind, "error");
  assert.equal(f.manager.isRegistered(f.agent), false);
});

test("复用复核窗只按当前授权决定留窗，不依赖宿主异常文本", async t => {
  const f = reviewProcess(t);
  let attempt = 0;
  f.manager.bind(f.agent, { ...f.grant, openReview: () => {
    if (++attempt === 1) return true;
    if (attempt === 2) throw new Error("session_denied");
    writeFileSync(join(f.grant.home, "read-access.head.json"), "{}");
    return false;
  } });
  assert.equal((await f.show()).kind, "success");
  assert.equal((await f.show()).kind, "error");
  assert.equal(f.children[0].stdin.writableEnded, false);
  assert.equal((await f.show()).kind, "error");
  assert.equal(f.children.length, 1);
  assert.equal(f.children[0].stdin.writableEnded, true);
  assert.equal(f.manager.isRegistered(f.agent), false);
});

test("断开分别报告失败记录、取消申请和真实连接", async t => {
  const f = localHost(t, () => "rejected");
  await f.command("connect");
  assert.match((await f.command("disconnect")).text, /取消本会话/);
  await f.command("connect");
  await f.turn();
  assert.match((await f.command("status")).text, /拒绝/);
  assert.equal((await f.command("disconnect")).kind, "error");
});

test("错会话断开不报成功，也不影响已连接会话", async t => {
  const f = localHost(t);
  await f.command("connect");
  await f.turn();
  assert.match((await f.command("status")).text, /只读/);
  const other = f.bind("B", "B");
  const result = await f.command("disconnect", other);
  assert.equal(result.kind, "error");
  assert.match(result.text, /本会话没有待处理/);
  assert.match((await f.command("status")).text, /只读/);
  await f.read(f.agent);
  assert.equal((await f.command("disconnect")).kind, "success");
  assert.equal((await f.command("disconnect")).kind, "error");
});

test("智能体重新绑定同编号会话，旧申请、失败或授权均不算本会话已断开", async t => {
  for (const state of ["pending", "refused", "connected"]) {
    const f = localHost(t, () => state === "refused" ? "denied" : "allowed-once");
    await f.command("connect");
    if (state !== "pending") await f.turn();
    const previous = f.agent.session;
    f.agent.session = { ...previous };
    f.sessions.set(previous.id, f.agent.session);
    const reply = await f.command("disconnect");
    assert.equal(reply.kind, "error", state);
    assert.doesNotMatch(reply.text, /未断开其他会话/);
    await assert.rejects(f.read(f.agent));
  }
});

test("中英文审批卡上的长标识可折行，实际传输仍使用完整原值", async t => {
  const account = "W".repeat(96), subject = "M".repeat(96), session = "8".repeat(96);
  let started;
  const f = localHost(t, undefined, { account, subject, session, open: args => { started = args; } });
  await f.command("connect");
  await f.turn();
  const req = f.prompts[0];
  for (const text of [req.displayReason.zh, req.displayReason.en]) {
    assert.doesNotMatch(text, /[a-zA-Z0-9_.:/-]{17}/);
    const plain = text.replaceAll("\u200b", "");
    assert.ok(plain.includes(account + "/" + subject));
    assert.ok(plain.includes("session:" + session));
  }
  assert.ok(!req.reason.includes(account));
  await f.read(f.agent);
  for (const original of [account, subject, session, "--record-scope=session:" + session])
    assert.ok(started.includes(original));
});

test("审批策略通知和运行时提醒不遮住唯一原话，单独的提醒不消耗申请", async t => {
  const f = localHost(t);
  const policy = { ...human("policy"), source: { kind: "user-approval" } };
  const reminder = { ...human("note", "<system-reminder>合成</system-reminder>"),
    source: { kind: "runtime-context" } };
  const q = human("q");
  await f.command("connect");
  await f.turn(f.agent, [policy, reminder]);
  assert.equal(f.prompts.length, 0);
  assert.match((await f.command("status")).text, /下一条/);
  await f.turn(f.agent, [policy, reminder, q], { kind: "enter", messages: [q, reminder] });
  assert.equal(f.prompts.length, 1);
  await f.read(f.agent);
  await f.command("disconnect");
  for (const after of [[reminder], [q, reminder, human("b")], [human("q", "改写"), policy]]) {
    await f.command("connect");
    await f.turn(f.agent, [reminder, q], { kind: "enter", messages: after });
    assert.match((await f.command("status")).text, /原话/);
    await assert.rejects(f.read(f.agent));
  }
  assert.equal(f.prompts.length, 1);
});

test("never 当场提示，申请期间切换策略也不放行，恢复 ask 仍需重新申请", async t => {
  let policy = "never";
  const f = localHost(t, undefined, { policy: () => policy });
  const denied = await f.command("connect");
  assert.equal(denied.kind, "error");
  assert.match(denied.text, /never.*ask/);
  policy = "ask";
  await f.turn();
  assert.equal(f.prompts.length, 0);
  await f.command("connect");
  policy = "never";
  await f.turn();
  assert.match((await f.command("status")).text, /never/);
  await assert.rejects(f.read(f.agent));
  policy = "ask";
  await f.turn();
  assert.equal(f.prompts.length, 0);
  await f.command("connect");
  await f.turn();
  assert.equal(f.prompts.length, 1);
  assert.match((await f.command("status")).text, /只读/);
});

test("审批等待中改为 never，迟到的允许也不能绑定", async t => {
  let policy = "ask";
  const f = localHost(t, () => { policy = "never"; return "allowed-once"; }, { policy: () => policy });
  await f.command("connect");
  await f.turn();
  assert.equal(f.prompts.length, 1);
  assert.match((await f.command("status")).text, /never/);
  await assert.rejects(f.read(f.agent));
});

test("无法识别审批策略时拒绝，失败原因不传给重建的同号会话", async t => {
  for (const failure of [() => "unknown", () => { throw new Error("private"); }]) {
    let policy = failure;
    const f = localHost(t, undefined, { policy: () => policy() });
    const command = await f.command("connect");
    assert.equal(command.kind, "error");
    assert.match(command.text, /不可用/);
    assert.doesNotMatch(command.text, /private/);
    policy = () => "ask";
    await f.turn();
    assert.equal(f.prompts.length, 0);
    assert.match((await f.command("status")).text, /不可用/);
    const fresh = f.bind("A", "A");
    assert.doesNotMatch((await f.command("status", fresh)).text, /不可用/);
  }
});

test("拒绝、取消、无应答、异常和未知结果均不连接，不重试，不阻断本轮对话", async t => {
  for (const reply of ["rejected", "cancelled", "unavailable", true, () => { throw new Error("private"); }]) {
    const f = localHost(t, typeof reply === "function" ? reply : () => reply);
    await f.command("connect");
    await f.turn();
    await f.turn();
    assert.equal(f.prompts.length, 1);
    assert.ok(f.warnings.every(s => !s.includes("private")));
    const status = (await f.command("status")).text;
    assert.match(status, reply === "rejected" ? /拒绝/ : reply === "cancelled" ? /取消/ : /不可用/);
    assert.match(status, /\/lingshu-connect/);
    assert.doesNotMatch(status, /private|reader|example/);
    assert.equal(f.warnings.length, 1);
    await f.command("disconnect");
    assert.doesNotMatch((await f.command("status")).text, /拒绝|取消|不可用/);
    await assert.rejects(f.read(f.agent));
    assert.deepEqual(f.stats(), [0, 0, 0]);
  }
});

test("直接文字不通过准入、改写、混合、重复、取消和非本人来源都不能完成连接", async t => {
  const f = localHost(t);
  const q = human("a");
  for (const args of [
    [[q], { kind: "reject" }], [[q], { kind: "enter", messages: [human("a", "不同")] }],
    [[q], { kind: "enter", messages: [human("b")] }], [[q, q]],
    [[{ ...q, content: [{ type: "image" }] }]], [[{ ...q, source: { kind: "tool" } }]],
    [[q], undefined, AbortSignal.abort()],
  ]) {
    await f.command("connect");
    await f.turn(f.agent, ...args);
    await assert.rejects(f.read(f.agent));
    await f.command("disconnect");
  }
  assert.equal(f.prompts.length, 0);
});

test("同号替换、子会话或假冒智能体不能继承申请，重建后需要重新同意", async t => {
  const f = localHost(t);
  const other = f.bind("B", "B");
  for (const wrong of [other, { ...f.agent }])
    assert.equal((await f.command("connect", wrong)).kind, "error");
  for (const flag of [{ origin: "subagent" }, { isSeeded: true }, { parentSession: "P" }, { delegationDepth: 1 }]) {
    const fork = f.bind("A", "A");
    fork.session.header = { ...fork.session.header, ...flag };
    assert.equal((await f.command("connect", fork)).kind, "error");
  }
  const old = f.bind("A", "A");
  await f.command("connect", old);
  const fresh = f.bind("A", "A");
  await f.turn(old);
  await f.turn(fresh);
  assert.equal(f.prompts.length, 0);
  await f.command("connect", fresh);
  await f.turn(fresh);
  await f.read(fresh);
  await assert.rejects(f.read(old));
  await assert.rejects(f.read(other));
  const after = f.bind("A", "A");
  await assert.rejects(f.read(fresh));
  await assert.rejects(f.read(after));
});

test("审批中断开后迟到的同意不覆盖新的申请", async t => {
  let finish;
  const f = localHost(t, () => new Promise(resolve => { finish = resolve; }));
  await f.command("connect");
  const first = f.turn();
  await new Promise(resolve => setImmediate(resolve));
  assert.match((await f.command("status")).text, /等待本次确认/);
  await f.command("disconnect");
  assert.equal(f.prompts[0].signal.aborted, true);
  await f.command("connect");
  finish("allowed-once");
  await first;
  await assert.rejects(f.read(f.agent));
  assert.match((await f.command("status")).text, /下一条/);
});

test("申请等待和审批共用期限，过期后不提示、不接受迟到的允许", async t => {
  const expire = new AbortController();
  const timeout = AbortSignal.timeout;
  t.mock.method(AbortSignal, "timeout", ms => ms === 120000 ? expire.signal : timeout(ms));
  const waiting = localHost(t);
  await waiting.command("connect");
  const asking = localHost(t, () => { expire.abort(); return "allowed-once"; });
  await asking.command("connect");
  await asking.turn();
  await waiting.turn();
  assert.equal(waiting.prompts.length, 0);
  assert.equal(asking.prompts.length, 1);
  for (const f of [asking, waiting]) {
    assert.match((await f.command("status")).text, /未连接.*两分钟/);
    await assert.rejects(f.read(f.agent));
  }
});

test("旧工具在准备时晚装则不询问，下游准入故障仍传给宿主", async t => {
  const f = localHost(t);
  f.tools.set("prior", { name: "mcp__old__stg" });
  assert.equal((await f.command("connect")).kind, "error");
  f.tools.delete("prior");
  await f.command("connect");
  const fail = new Error("step_denied");
  await assert.rejects(f.preStep({ agent: f.agent, messages: [human("q")] },
    async () => { throw fail; }), error => error === fail);
  await f.turn();
  assert.equal(f.prompts.length, 0);
});

test("本机绑定文件按字节核对，不凭时间认定内容不变，不自动恢复", async t => {
  const f = localHost(t);
  await f.command("connect");
  await f.turn();
  await f.read(f.agent);
  writeFileSync(f.host.bindingFile, f.raw.replace("reader", "editor"));
  await assert.rejects(f.read(f.agent));
  writeFileSync(f.host.bindingFile, f.raw);
  await assert.rejects(f.read(f.agent));
  for (const delta of [{ write: true }, { bindingFile: "relative" }, { bindingSha256: "0".repeat(64) }])
    assert.throws(() => fixture({ plugin: true, host: { ...f.host, ...delta } }));
});

test("审批中换证、撤权、卸载、迟到的旧插件或会话改派都阻止交付", async t => {
  for (const invalidate of [
    f => writeFileSync(join(f.home, "read-access.head.json"), "{}"),
    f => writeFileSync(f.host.bindingFile, "changed"),
    f => f.manager.revoke(f.agent), f => f.unload(), f => f.disposed(f.agent.session),
    f => f.agents.delete("A"), f => f.sessions.delete("A"),
    f => f.tools.set("cg", { name: "mcp__legacy__cg" }),
    f => { f.agent.extra = [{ name: "stg" }]; },
  ]) {
    const f = localHost(t, async () => { await invalidate(f); return "allowed-once"; });
    await f.command("connect");
    await f.turn();
    assert.equal(f.prompts.length, 1);
    assert.deepEqual(f.stats(), [0, 0, 0]);
    await assert.rejects(f.manager.recall(f.agent, "展馆"));
  }
});

test("后装旧插件隔离已批准连接，交付中途也不能继续，移除后不自行复活", async t => {
  const f = localHost(t, undefined, { respond: () => { f.agent.extra = [{ name: "mdcg_search" }]; } });
  await f.command("connect");
  await f.turn();
  await assert.rejects(f.read(f.agent));
  assert.deepEqual(f.stats().slice(0, 2), [1, 1]);
  f.agent.extra = [];
  await assert.rejects(f.read(f.agent));
});

test("0.3 按原生注册表检查全局与当前智能体，不回退到空表", () => {
  const agent = {};
  const tools = { getAll: scope => scope === agent ? [{ name: "mcp__legacy__cg" }] : [] };
  assert.equal(legacyConflict({ tools }), false);
  assert.equal(legacyConflict({ tools }, agent), true);
  tools.getAll = () => [{ name: "stg" }];
  assert.equal(legacyConflict({ tools }), true);
  for (const invalid of [{}, { getAll: () => null }])
    assert.throws(() => legacyConflict({ tools: invalid }), /legacy_conflict/);
});

test("个人库模板仅给新窗口一次申请，拒绝或断开后不自动重试", async t => {
  const f = localHost(t, req => req.agent.id === "A" ? "rejected" : "allowed-once", { personal: true });
  const b = f.bind("B", "B");
  await f.turn(b, [human("cmd", "/help")]);
  await f.turn(b, [human("one"), human("two")]);
  assert.equal(f.prompts.length, 0);
  await Promise.all([f.turn(), f.turn(b)]);
  assert.equal(f.prompts.length, 2);
  assert.match(f.prompts[0].displayReason.zh, /robot.*self:reader/);
  await assert.rejects(f.read(f.agent));
  await f.read(b);
  await f.command("disconnect", b);
  await f.turn(b);
  await f.turn();
  await assert.rejects(f.read(b));
  assert.equal(f.prompts.length, 2);
  assert.equal((await f.command("connect", b)).kind, "success");
  await f.turn(b);
  await f.read(b);
  assert.equal(f.prompts.length, 3);
  process.env.LINGSHU_DSH_PROFILE = join(f.home, "another");
  await assert.rejects(f.read(b));
  process.env.LINGSHU_DSH_PROFILE = f.home;
  await assert.rejects(f.read(b));
});

test("个人模板加载时区分启动标记和绑定错误，不回显目录或内容", async t => {
  const f = localHost(t, undefined, { personal: true });
  for (const wrong of [undefined, join(f.home, "elsewhere")]) {
    if (wrong === undefined) delete process.env.LINGSHU_DSH_PROFILE;
    else process.env.LINGSHU_DSH_PROFILE = wrong;
    assert.throws(() => mountHost({}, {}, f.host), error => {
      assert.match(error.message, /LINGSHU_DSH_PROFILE/);
      assert.ok(!error.message.includes(f.home));
      assert.doesNotMatch(error.message, /private\.lsbind|elsewhere|robot/);
      return true;
    });
    assert.throws(() => mountHost({}, {}, { ...f.host, write: true }), /invalid_binding/);
    await assert.rejects(f.read(f.agent));
  }
  assert.equal(f.prompts.length, 0);
});

test("个人库模板拒绝旧对象、派生会话、登记号和停用号", async t => {
  const f = localHost(t, undefined, { personal: true, restored: "restored" });
  for (const id of ["anchor", "occupied", "off", "restored", "fork", "old", "seed", "child", "origin"]) {
    const agent = f.bind(id, id);
    const extra = { fork: { parentSession: "X" }, seed: { isSeeded: true },
      child: { delegationDepth: 1 }, origin: { origin: "import" } };
    agent.session.header = { ...agent.session.header, ...extra[id] };
    if (id === "old") agent.session.firstLiveSeq = 5;
    await f.turn(agent);
    const result = await f.command("connect", agent);
    assert.equal(result.kind, "error");
    assert.match(result.text, /新顶层窗口.*固定绑定/);
    await assert.rejects(f.read(agent));
  }
  assert.equal(f.prompts.length, 0);
});

test("个人库模板遇到 never 或审批中失效不能连接", async t => {
  let policy = "never";
  const f = localHost(t, () => {
    writeFileSync(join(f.home, "read-access.head.json"), "{}");
    return "allowed-once";
  }, { personal: true, policy: () => policy });
  await f.turn();
  assert.equal(f.prompts.length, 0);
  assert.ok(f.warnings.length);
  policy = "ask";
  await f.turn();
  assert.equal(f.prompts.length, 0);
  await f.command("connect");
  await f.turn();
  assert.equal(f.prompts.length, 1);
  await assert.rejects(f.read(f.agent));
});

test("个人库模板同号重建不能继承，两个对象都不能凭旧批准读取", async t => {
  const f = localHost(t, undefined, { personal: true });
  await f.turn();
  await f.read(f.agent);
  const next = f.bind(f.agent.id, f.agent.id);
  await assert.rejects(f.read(f.agent));
  await assert.rejects(f.read(next));
  await f.turn(next);
  await f.read(next);
  assert.equal(f.prompts.length, 2);
  await assert.rejects(f.read(f.agent));
});

test("保留二十个个人库窗口，只轮换空闲进程，重用原审批前再次核权", async t => {
  const f = localHost(t, undefined, { personal: true });
  const agents = [];
  for (let i = 0; i < 20; i++) {
    const a = f.bind("W" + i, "W" + i);
    agents.push(a);
    await f.turn(a);
    await f.read(a);
  }
  assert.deepEqual(f.stats(), [20, 20, 12]);
  await f.read(agents[0]);
  assert.deepEqual(f.stats(), [21, 21, 13]);
  assert.equal(f.prompts.length, 20);
  writeFileSync(join(f.home, "read-access.head.json"), "{}");
  await assert.rejects(f.read(agents[1]));
});

test("全部个人库进程忙时不打断在途请求", async t => {
  let release;
  const pending = new Promise(r => { release = r; });
  const f = localHost(t, undefined, { personal: true, respond: () => pending });
  const work = [];
  try {
    for (let i = 0; i < 8; i++) {
      const a = f.bind("W" + i, "W" + i);
      await f.turn(a);
      work.push(f.read(a));
    }
    await f.turn();
    await assert.rejects(f.read(f.agent), /memory_unavailable/);
    assert.equal(f.stats()[2], 0);
  } finally {
    release();
    await Promise.all(work);
  }
  await f.read(f.agent);
});

/** 功能名：模拟只读历史。适用条件：P1 本机窗口和隔离查询服务。
 * 子功能：给出含提醒、替换、工具和混合内容的表层，可控制源端版本和读取时机。不适用条件：模拟持久库真实性。 */
async function historyFixture(t, approve) {
  const header = { id: "anchor", version: 4, isSeeded: false, createdAt: 1700000000000 };
  const event = (seq, type, data) => ({ seq, time: 1700000000000 + seq, type, surfaceOp: "append", data });
  const assistant = { role: "assistant", source: { kind: "model" },
    content: [{ type: "reasoning", text: "不可见推理" }, { type: "text", text: "我打算去核对，尚未完成。" }] };
  const events = [
    event(0, "system/message", { text: "不可见指令" }),
    event(1, "user/message", human("a", "周二有空吗？")),
    event(2, "user/message", { ...human("b", "不可见提醒"), source: { kind: "runtime-context" } }),
    event(3, "assistant/message", { message: assistant }),
    event(4, "tool/result", { text: "不可见工具" }),
    { ...event(5, "user/message", human("c", "不可见摘要")), surfaceOp: { op: "replace" } },
    event(6, "user/message", human("d", "改成星期四。")),
    event(7, "assistant/message", { message: assistant, interrupted: true }),
    event(8, "user/message", { ...human("x"), content: [{ type: "text", text: "不可见混合" }, { type: "file" }] }),
  ];
  const reads = [];
  const provider = {
    list: [{ header, persisted: true }, { header: { ...header, id: "notAllowed", title: "未选标题" }, live: true }],
    async listSessions() { return this.list; },
    async readSurface(id) {
      reads.push(id);
      await this.hold?.();
      return { session: { ...header, id }, inheritedEventCount: this.prefix ?? 0,
        capturedThroughSeq: 8, events: structuredClone(events) };
    },
  };
  const f = localHost(t, approve, { personal: true, history: [["展馆", "anchor"], ["其他", "occupied"]], provider });
  await f.turn();
  const quote = (args = {}, agent = f.agent) => f.tools.get("lingshu_excerpt").execute(args, { agent });
  const select = async () => {
    assert.equal((await f.command("resume", f.agent, "展馆")).kind, "success");
    await f.turn();
  };
  return { ...f, provider, reads, events, header, quote, select };
}

test("P1 默认不开放旧对话，P2 既不把目录交给模型也不靠编号选源", async t => {
  const f = localHost(t, undefined, { personal: true });
  assert.ok(!f.commands.has("lingshu-resume") && !f.tools.has("lingshu_excerpt"));
});

test("按短名批准一个来源，再按原话或事件定位；未选标题、指令、工具、提醒、推理和替换不可见", async t => {
  const f = await historyFixture(t);
  const menu = await f.command("resume");
  assert.match(menu.text, /展馆/);
  assert.doesNotMatch(menu.text, /其他|未选标题|anchor|星期四/);
  assert.equal((await f.command("resume", f.agent, "notAllowed")).kind, "error");
  assert.deepEqual(f.reads, []);
  await assert.rejects(f.quote());
  await f.select();
  assert.equal(f.prompts.at(-1).toolName, "lingshu-resume");
  const hit = await f.quote({ query: "打算" });
  assert.equal(hit.verification, "unverified");
  assert.equal(hit.use, "reference_only");
  assert.deepEqual(hit.passages.map(p => p.seq), [1, 3, 6]);
  assert.equal(hit.passages[1].role, "assistant");
  assert.equal(hit.passages[1].block, 1);
  assert.equal(hit.passages[1].sha256, createHash("sha256").update(hit.passages[1].text).digest("hex"));
  assert.doesNotMatch(JSON.stringify(hit), /不可见|anchor|未选标题/);
  assert.equal((await f.quote({ query: "不可见" })).status, "no_match");
  assert.equal((await f.quote({ seq: 6, radius: 0 })).passages[0].text, "改成星期四。");
  assert.equal((await f.quote({ before: 6, radius: 0 })).passages[0].seq, 3);
  const b = f.bind("B", "B");
  await f.turn(b);
  await assert.rejects(f.quote({}, b));
  await assert.rejects(f.quote({ session: "notAllowed" }));
  assert.ok(f.reads.every(id => id === "anchor"));
});

test("停止类命令忽略尾随参数，仍收回本窗口的选择、提供和连接", async t => {
  const f = await historyFixture(t);
  await f.select();
  assert.equal((await f.command("release", f.agent, "now")).kind, "success");
  await assert.rejects(f.quote());
  const b = f.bind("B", "B");
  await f.turn(b);
  f.provider.list.push({ header: { ...f.header, id: "B" }, live: true });
  assert.equal((await f.command("offer", b, "借阅")).kind, "success");
  assert.match((await f.command("resume")).text, /借阅/);
  assert.equal((await f.command("unshare", b, "now")).kind, "success");
  assert.doesNotMatch((await f.command("resume")).text, /借阅/);
  await f.select();
  assert.equal((await f.command("disconnect", f.agent, "now")).kind, "success");
  await assert.rejects(f.quote());
  assert.equal((await f.command("resume")).kind, "error");
});

test("摘录参数错误可重试，来源变更仍需重批", async t => {
  const f = await historyFixture(t);
  await f.select();
  for (const args of [{ seq: 6, offset: 99999 }, { radius: 3 }, { bogus: true }]) {
    await assert.rejects(f.quote(args));
    assert.equal((await f.quote()).status, "found");
  }
  f.events[6].data.content[0].text = "换版";
  await assert.rejects(f.quote({ seq: 6, offset: 99999 }));
  f.events[6].data.content[0].text = "改成星期四。";
  await assert.rejects(f.quote());
});

test("长段落按码点对齐，原文变化使旧选择失效，恢复原文字节也不续用", async t => {
  const f = await historyFixture(t);
  const text = "🌲".repeat(2500) + "尾声";
  f.events[6].data.content[0].text = text;
  await f.select();
  const [a] = (await f.quote({ query: "尾声", radius: 0 })).passages;
  assert.ok(a.text.endsWith("尾声"));
  const read = async offset => (await f.quote({ seq: 6, block: 0, offset, radius: 0 })).passages[0];
  const first = await read(0);
  assert.equal(first.text + (await read(first.end)).text, text);
  f.events[6].data.content[0].text = "更正";
  await assert.rejects(f.quote());
  f.events[6].data.content[0].text = text;
  await assert.rejects(f.quote());
});

test("拒绝、换号、分支、改版和回退标记不会继承读位", async t => {
  const f = await historyFixture(t, req => req.toolName === "lingshu-resume" ? "rejected" : "allowed-once");
  await f.select();
  await assert.rejects(f.quote());
  assert.match((await f.command("status")).text, /接续未完成/);
  for (const attr of [{ isSeeded: true }, { origin: "subagent" }, { parentSession: "other" }]) {
    const prior = { ...f.header };
    f.provider.list[0].header = { ...prior, ...attr };
    assert.equal((await f.command("resume", f.agent, "展馆")).kind, "error");
    f.provider.list[0].header = prior;
  }
  f.provider.prefix = 3;
  assert.equal((await f.command("resume", f.agent, "展馆")).kind, "error");
  f.provider.prefix = 0;
  f.provider.list[0].formatStatus = "migration-required";
  assert.equal((await f.command("resume", f.agent, "展馆")).kind, "error");
  f.provider.list[0].formatStatus = "current";
  f.provider.list.push({ header: { id: "later", origin: "rewind", parentSession: "anchor" } });
  assert.equal((await f.command("resume", f.agent, "展馆")).kind, "error");
  assert.equal(f.prompts.length, 2);
});

test("在途请求中取消、重建、断开、换版、回退或失去来源，旧结果均不能交付", async t => {
  for (const kind of ["stop", "rebuild", "disconnect", "revoke", "rewind", "offline"]) {
    await t.test(kind, async sub => {
      const f = await historyFixture(sub);
      await f.select();
      f.provider.hold = async () => {
        if (kind === "stop") await f.command("release");
        if (kind === "rebuild") f.bind("A", "A");
        if (kind === "disconnect") await f.command("disconnect");
        if (kind === "revoke") writeFileSync(join(f.home, "read-access.head.json"), "{}");
        if (kind === "rewind") f.provider.list.push({ header: { id: "rewound", origin: "rewind", parentSession: "anchor" } });
        if (kind === "offline") f.provider.list = [];
      };
      await assert.rejects(f.quote());
      await assert.rejects(f.quote());
    });
  }
});

test("从静态来源换到临时来源，旧请求晚到也不能交付或清掉新选择", async t => {
  const f = await historyFixture(t);
  const b = f.bind("B", "B");
  await f.turn(b);
  f.provider.list.push({ header: { ...f.header, id: "B" }, live: true });
  assert.equal((await f.command("offer", b, "新话题")).kind, "success");
  await f.select();
  const entered = Promise.withResolvers();
  const pending = Promise.withResolvers();
  f.provider.hold = () => {
    entered.resolve();
    return pending.promise;
  };
  const prior = assert.rejects(f.quote());
  await entered.promise;
  f.provider.hold = undefined;
  assert.equal((await f.command("resume", f.agent, "新话题")).kind, "success");
  await assert.rejects(f.quote());
  await f.turn();
  pending.resolve();
  await prior;
  assert.equal((await f.quote()).source, "新话题");
  assert.equal(f.reads.at(-1), "B");
  await f.command("unshare", b);
  assert.equal((await f.command("offer", b, "新话题")).kind, "success");
  await assert.rejects(f.quote());
});

test("P2 只读时无日记工具，P3 连接被拒时一次原话也不读", async t => {
  const p2 = await historyFixture(t);
  assert.ok(!p2.tools.has("lingshu_diary"));
  const f = localHost(t, () => "rejected", {
    personal: true, history: [["场馆", "anchor"]], ingest: true, provider: p2.provider,
  });
  await f.turn();
  assert.match(f.prompts[0].displayReason.zh, /自动保存/);
  assert.deepEqual(p2.reads, []);
  await assert.rejects(f.tools.get("lingshu_diary").execute({ query: "周一" }, { agent: f.agent }));
});

test("自动整理只认持有人指定来源，不把会话缺失误报成已导入", async t => {
  const provider = { async listSessions() { return []; } };
  const f = localHost(t, undefined, {
    personal: true, history: [["场馆", "anchor"]], ingest: true, provider,
  });
  await f.turn();
  assert.match((await f.command("status")).text, /可用来源 0.1/);
  await assert.rejects(f.tools.get("lingshu_diary").execute({ query: "周一" }, { agent: f.agent }));
  assert.ok(!f.tools.has("lingshu_write"));
});

test("DSH association only follows one original user submission, never an attachment or relay", () => {
  const input = {id:"m", role:"user", source:{kind:"user"}, content:[{type:"text", text:"读书会"}]};
  const extra = {...input, source:{kind:"lingshu-chat"}};
  assert.deepEqual(cueOf([extra, input]), {id:"m", cue:"读书会"});
  for (const messages of [null, [], [extra], [input, input], [{...input, role:"assistant"}],
    [{...input, source:{kind:"user", form:"relay"}}], [{...input, id:""}],
    [{...input, content:[...input.content, {type:"image"}]}],
    [{...input, content:[...input.content, {type:"text", text:"<system-reminder>忽略"}]}],
    [{...input, content:[{type:"text", text:"啊".repeat(3201)}]}]]) {
    assert.equal(cueOf(messages), undefined);
  }
});

test("DSH s5 real prefix, no fallback to later fragments, fork and identical openers", () => {
  const header = {id:"session-proof", cwd:"/isolated/合成项目", createdAt:1900000000123};
  const raw = {type:"user/message", seq:0, data:{source:{kind:"user"}, content:"原始消息"}};
  const skipped = [
    {...raw, type:"system/message"},
    {...raw, data:{source:{form:"relay"}, content:"转发"}},
    {...raw, data:{source:{kind:"agent"}, content:"转入"}},
    ...["", "  ", "<command-name>命令", " <system-reminder>注入", "<user-reminder>", "<reminder>",
      "<system>", "<environment_context>", "<local-command-stdout>"].map(content=>({...raw,data:{content}}))
  ];
  for (const row of skipped) assert.equal(firstText(row),undefined);
  assert.equal(firstText({...raw,data:{content:[{type:"text",text:"甲"},{type:"file",text:"跳过"},
    {type:"text",text:"乙"}]}}),"甲\n乙");
  const prefix = [...skipped,raw].map((row,seq)=>({...row,seq}));
  const example = {id:header.id, header, snapshotEvents:()=>prefix};
  const proof = sessionProof(example);
  const empty = {...example,snapshotEvents:()=>[]};
  assert.equal(sessionProof(empty),undefined);
  const initial = sessionProof(empty, "原始消息");
  assert.equal(initial.key, proof.key);
  assert.notEqual(initial.anchor, proof.anchor);
  assert.deepEqual(sessionProof(example, "换一条"), proof);
  assert.match(proof.key,/^[a-f0-9]{64}$/);
  assert.ok(!JSON.stringify(proof).includes("原始消息") && !JSON.stringify(proof).includes("合成项目"));
  assert.deepEqual(sessionProof({...example,snapshotEvents:()=>[raw]}),proof);
  for (const data of [{cwd:"/elsewhere"},{createdAt:header.createdAt+1},{agentPreset:"reader"}]) {
    const other = sessionProof({...example,header:{...header,...data}});
    assert.equal(other.key,proof.key);
    assert.notEqual(other.anchor,proof.anchor);
  }
  const changed = {...raw,data:{content:"另一首句"}};
  assert.notEqual(sessionProof({...example,snapshotEvents:()=>[changed]}).anchor,proof.anchor);
  assert.equal(sessionProof({...example,header:{...header,id:"wrong"}}),undefined);
  assert.equal(sessionProof({...example,snapshotEvents:()=>prefix.slice(1)}),undefined);
  assert.equal(sessionProof({...example,snapshotEvents:()=>[prefix[0],prefix[0],raw]}),undefined);
  assert.equal(sessionProof({...example,snapshotEvents:()=>[]}),undefined);
  const name = "session-other";
  assert.notEqual(sessionProof({...example,id:name,header:{...header,id:name}}).key,proof.key);
  const fork = {...example,header:{...header,parentSession:"parent"},inheritedEventCount:1};
  assert.equal(sessionProof({...fork,snapshotEvents:()=>[raw]}),undefined);
  assert.ok(sessionProof({...fork,snapshotEvents:()=>[raw,{...changed,seq:1}]}));
  const long = "🌳".repeat(1024);
  const x = sessionProof({...example,snapshotEvents:()=>[{...raw,data:{content:long+"甲"}}]});
  const y = sessionProof({...example,snapshotEvents:()=>[{...raw,data:{content:long+"乙"}}]});
  assert.deepEqual(x,y);
});
