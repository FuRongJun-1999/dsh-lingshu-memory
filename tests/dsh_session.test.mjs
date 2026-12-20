import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { attach } from "../scripts/dsh_session.mjs";

// 模拟标准流的启动和响应时点。真实 DSH 另做本机联调。
function fixture(options = {}) {
  const tools = new Map(), sessions = new Map(), grants = new Map();
  let disposed, unload, preStep, opened = 0, closed = 0, calls = 0;
  const ctx = {
    sessions,
    logger: { warn: message => options.warnings?.push(message) },
    on(name, fn) {
      if (name === "agent/pre-step") {
        preStep = fn;
        return () => { preStep = undefined; };
      }
      assert.equal(name, "session/disposed");
      disposed = fn;
      return () => {};
    },
    effect(fn) { unload = fn(); },
    tools: { register(tool) {
      tools.set(tool.name, tool);
      return () => tools.delete(tool.name);
    } },
  };
  class Context {
    plugin(_, config) {
      if (!config) return { dispose() {} };
      ++opened;
      options.open?.(config.args);
      this.journal = config.args[config.args.indexOf("--session") + 1];
      const pending = Promise.resolve(options.start?.());
      return Object.assign(pending, { dispose() { ++closed; } });
    }
    tools = { execute: async ({ calls: [call] }) => {
      ++calls;
      await options.respond?.(call);
      const value = { content: [{ text: JSON.stringify({ journal: this.journal, access_stamp: options.stamp }) }] };
      return { results: [{ result: { value } }] };
    } };
  }
  const manager = attach(ctx, { Context }, {
    resolve: agent => grants.get(agent), limit: options.limit ?? 8, python: "python",
    managed: options.managed, indexed: options.indexed, write: options.write, autoFile: options.autoFile,
    onReview: options.onReview,
  });
  function bind(id, journal) {
    const session = { id };
    sessions.set(id, session);
    const agent = { session };
    grants.set(agent, Object.freeze({ session, home: "/home", journal }));
    return agent;
  }
  return {
    bind, grants, manager, tools, disposed, unload,
    get preStep() { return preStep; },
    read: agent => tools.get("lingshu_read").execute({ query: "青桥" }, { agent }),
    stats: () => [opened, calls, closed],
  };
}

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
