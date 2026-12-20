import test from "node:test";
import assert from "node:assert/strict";
import { attach } from "../scripts/dsh_session.mjs";

// 模拟标准流的启动和响应时点。真实 DSH 另做本机联调。
function fixture(options = {}) {
  const tools = new Map(), sessions = new Map(), grants = new Map();
  let disposed, unload, opened = 0, closed = 0, calls = 0;
  const ctx = {
    sessions,
    on(name, fn) {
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
    tools = { execute: async () => {
      ++calls;
      await options.respond?.();
      const value = { content: [{ text: JSON.stringify({ journal: this.journal }) }] };
      return { results: [{ result: { value } }] };
    } };
  }
  const manager = attach(ctx, { Context }, {
    resolve: agent => grants.get(agent), limit: options.limit ?? 8, python: "python",
    managed: options.managed, indexed: options.indexed, write: options.write, autoFile: options.autoFile,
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
