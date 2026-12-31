/** 灵枢受管账户的 DSH 宿主适配。授权只来自宿主现场，复核命令不走模型工具表。 */
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { isAbsolute, join } from "node:path";
import { pathToFileURL } from "node:url";
import { attach, directInput, revision, toolDefinitions } from "./dsh_session.mjs";

export const name = "lingshu-records";
export const inject = ["sessions", "tools", "commands"];

const key = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/;
const fieldNames = new Set([
  "account", "subject", "home", "recordScope", "stamp", "write", "personal", "routes", "onRecall", "openReview",
]);

/** 功能名：从宿主安装位置装载模块。适用条件：可信宿主给出本机绝对安装路径。
 * 子功能：按精确版本装配会话、投影、工具注册与标准流客户端，不读取会话配置。
 * 不适用条件：从当前工作目录、模型消息或远程地址解析依赖。 */
export async function hostModules(root) {
  if (typeof root !== "string" || !isAbsolute(root)) throw new Error("invalid_host");
  const require = createRequire(join(root, "package.json"));
  /** 功能名：解析指定依赖。适用条件：工具内部固定的包名。
   * 子功能：以文件地址导入宿主依赖。不适用条件：用户提供的任意模块名。 */
  const load = id => import(pathToFileURL(require.resolve("@deepseek-ai/" + id)).href);
  const { version } = require("./node_modules/@deepseek-ai/dsh/package.json");
  const modern = ["0.3.0-rc.2", "0.3.0-rc.3", "0.3.0-rc.4", "0.3.0-rc.5", "0.4.0-rc.1", "0.4.0-rc.2", "0.4.1-alpha.1"].includes(version);
  if (!modern && version !== "0.2.2-rc.5") throw new Error("unsupported_host");
  const [major, minor, patch] = process.versions.node.split(".").map(Number);
  if (modern && !((major === 24 && (minor > 22 || (minor === 22 && patch >= 3))) ||
      major > 26 || (major === 26 && (minor > 13 || (minor === 13 && patch >= 1)))))
    throw new Error("unsupported_node");
  const [{ Context }, { default: Session }, { default: Prompt }, { default: Tools }, Native, Mcp] =
    await Promise.all(["cordis", modern ? "dsh-session-store" : "dsh-session",
      "dsh-system-prompt", "dsh-tools",
      modern ? "dsh-tool-registry-native" : "dsh-tool-executor-native", "dsh-mcp-client"].map(load));
  const beforePrompt = modern ? [
    (await load("dsh-session-data-persisted")).default,
    (await load("dsh-session-projection")).default,
  ] : [];
  return { Context, Session, beforePrompt, Prompt, Tools, Native, Mcp };
}

/** 功能名：固定一个智能体的授权。适用条件：宿主已核身份、登记会话并提供当前签发摘要。
 * 子功能：只接受受管范围与布尔写权，复制并冻结可选的联想线索，不接收旧工具配置。
 * 不适用条件：根据会话编号猜测身份或替账户持有人签发权限。 */
function binding(session, decision, write) {
  if (!decision || Object.keys(decision).some(k => !fieldNames.has(k))) throw new Error("invalid_binding");
  const { home, account, subject, recordScope, stamp, routes = [], onRecall, openReview } = decision;
  if (![session?.id, account, subject].every(v => typeof v === "string" && key.test(v)) ||
      typeof home !== "string" || !isAbsolute(home) || typeof recordScope !== "string" ||
      !/^(session|self|project|shared):[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/.test(recordScope) ||
      (recordScope.startsWith("session:") && recordScope !== "session:" + session.id) ||
      (decision.write !== undefined && typeof decision.write !== "boolean") ||
      (decision.write === true && !write) || typeof stamp !== "string" || revision(home, true) !== stamp ||
      (openReview !== undefined && typeof openReview !== "function") ||
      (onRecall !== undefined && typeof onRecall !== "function") ||
      !Array.isArray(routes) || routes.length > 32 || !!routes.length !== !!onRecall)
    throw new Error("invalid_binding");
  const frozen = Array.from(routes, pair => {
    if (!Array.isArray(pair) || pair.length !== 2 ||
        ![pair[0], pair[1]].every(s => typeof s === "string" && s.trim() === s &&
          s.length > 0 && [...s].length <= 128 && !/[\u0000-\u001f\u007f]/.test(s)))
      throw new Error("invalid_route");
    return Object.freeze([pair[0], pair[1]]);
  });
  return Object.freeze({
    session, journal: session.id, home, account, subject, recordScope, stamp,
    personal: decision.personal, write: decision.write === true, routes: Object.freeze(frozen), onRecall, openReview,
  });
}

/** 功能名：启动独立的人工审阅页。适用条件：宿主命令已确认真实会话，审核权仍由账户校验。
 * 子功能：仅通过私有管道交接绑定和回环地址，断管或超时即停，不将地址放入会话。
 * 不适用条件：将页面转交模型、远程发布或自动提交核准。 */
function reviewWindow(python, grant) {
  const env = {};
  for (const k of ["PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "HOME",
    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR",
    "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "GGML_VK_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES"])
    if (process.env[k] !== undefined) env[k] = process.env[k];
  const child = spawn(python, ["-I", "-B", "-m", "lingshu.dsh_bridge", "review"], {
    env, windowsHide: true, stdio: ["pipe", "pipe", "ignore"],
  });
  const { home, account, subject, journal: session, recordScope: scope, stamp } = grant;
  const done = new Promise(resolve => child.once("close", () => resolve()));
  const ready = new Promise((resolve, reject) => {
    let output = "";
    /** 功能名：结束异常握手。适用条件：管道中断、地址无效或启动超时。
     * 子功能：停止子进程并返回固定原因。不适用条件：重试命令。 */
    function fail() {
      child.kill();
      reject(new Error("review_unavailable"));
    }
    const timer = setTimeout(fail, 15000);
    child.once("error", fail);
    child.stdin.on("error", fail);
    child.stdout.on("error", fail);
    child.once("close", () => {
      clearTimeout(timer);
      reject(new Error("review_closed"));
    });
    child.stdout.setEncoding("utf8").on("data", chunk => {
      output += chunk;
      if (output.length > 128) return fail();
      if (!output.includes("\n")) return;
      clearTimeout(timer);
      const url = output.trim();
      if (!/^http:\/\/127\.0\.0\.1:\d{1,5}\/#review$/.test(url)) return fail();
      resolve(url);
    });
    child.stdin.write(JSON.stringify({ home, account, subject, session, scope, stamp }) + "\n");
  });
  let closing;
  return { grant, ready, done, close: () => {
    if (!closing) {
      if (!child.stdin.writableEnded) child.stdin.end();
      // 子进程卡在初始化时无人读 EOF，超时强杀，避免撤权与卸载无限挂起。
      const kill = setTimeout(() => child.kill(), 4000);
      const force = setTimeout(() => child.kill("SIGKILL"), 5000);
      closing = done.then(() => { clearTimeout(kill); clearTimeout(force); });
    }
    return closing;
  } };
}

/** 功能名：检查旧工具共存。适用条件：宿主装配和本次会话交付。
 * 子功能：同时看全局和智能体可见定义，覆盖晚装的旧工具与带服务前缀的工具。
 * 不适用条件：停用旧插件或判断旧进程是否正在写入。 */
export function legacyConflict(ctx, agent) {
  const old = /(?:^|__)(?:cg|stg|mdcg_.+)$/;
  return toolDefinitions(ctx.tools).some(t => old.test(t.name)) ||
    (!!agent && toolDefinitions(ctx.tools, agent).some(t => old.test(t.name)));
}

/** 功能名：预查灵枢原生命令冲突。适用条件：宿主支持按名称查看全局注册。
 * 子功能：装配前拒绝占用中的命令名，注册时仍处理同步冲突。
 * 不适用条件：根据会话可见性猜测全局命令，或替换已有命令。 */
export function checkCommands(ctx, actions) {
  if (actions.some(action => ctx.commands.find?.(undefined, "lingshu-" + action)))
    throw new Error("command_conflict");
}

/** 功能名：接入原生工具和人工命令。适用条件：宿主安装了命令、会话、工具和已安装灵枢的解释器。
 * 子功能：按智能体冻结授权，监听准入后的直接输入，隔离复核页，撤权与卸载时关停连接。
 * 不适用条件：自动认领历史会话、加载旧插件配置或直接向对话追加记忆。 */
export function mount(ctx, modules, { python, write = false, limit = 8 },
                      { eligible = () => true, callbacks = true, install } = {}) {
  if (typeof python !== "string" || !isAbsolute(python) || typeof write !== "boolean" ||
      !Number.isSafeInteger(limit) || limit < 1 || limit > 128) throw new Error("invalid_host");
  if (legacyConflict(ctx) || toolDefinitions(ctx.tools).some(t => /(?:^|__)lingshu_.+$/.test(t.name)))
    throw new Error("legacy_conflict");
  if (callbacks) checkCommands(ctx, ["review"]);
  const bindings = new WeakMap(), latest = new WeakMap(), retired = new WeakSet();
  const admittedIds = new WeakMap();
  const windows = new Map();
  let stopped = false;

  /** 功能名：重新检查冻结授权。适用条件：每轮读取和宿主交付前。
   * 子功能：逐一比对注册项、智能体、会话对象和当前签发版。不适用条件：从同名旧对象恢复。 */
  function resolve(agent) {
    const grant = bindings.get(agent);
    try {
      if (!stopped && grant && !retired.has(grant.session) && agent.session === grant.session &&
          grant.journal === grant.session.id && ctx.sessions.get(grant.journal) === grant.session &&
          (!grant.personal || (Date.now() < grant.personal.until && performance.now() < grant.personal.deadline)) &&
          !legacyConflict(ctx, agent) && eligible(agent) === true &&
          revision(grant.home, true) === grant.stamp) return grant;
    } catch { /* 无法核对时停用本次绑定。 */ }
    if (grant) {
      bindings.delete(agent);
      void windows.get(agent)?.close();
    }
  }

  /** 功能名：登记宿主已核的本次智能体。适用条件：新对象已进入宿主会话表。
   * 子功能：拒绝隐式覆盖，冻结权限、回调和触发词。不适用条件：模型工具或按编号自动恢复授权。 */
  function bind(agent, decision) {
    const session = agent?.session;
    if (stopped || !session || retired.has(session) || ctx.sessions.get(session.id) !== session ||
        bindings.has(agent) || windows.has(agent) || legacyConflict(ctx, agent) ||
        eligible(agent) !== true) throw new Error("session_denied");
    if (decision?.personal !== undefined && (callbacks || !Object.isFrozen(decision.personal) ||
        decision.personal.stamp !== decision.stamp || decision.recordScope !== "self:" + decision.subject))
      throw new Error("invalid_binding");
    bindings.set(agent, binding(session, decision, write));
  }

  /** 功能名：停用一个实时绑定。适用条件：登出、改派或撤回宿主许可。
   * 子功能：先禁止再交付，等待私有通道和审阅页关闭。不适用条件：替代持久授权换版。 */
  async function revoke(agent) {
    const stop = manager.revoke(agent);
    bindings.delete(agent);
    latest.delete(agent);
    admittedIds.delete(agent);
    await Promise.all([stop, windows.get(agent)?.close()]);
  }

  /** 功能名：按已核线索唤起原文。适用条件：单条直接输入，准入前后原文和编号完全一致。
   * 子功能：只交付单一主题的已核准命中。新用户输入即使带附件或有歧义，也停止交付前一轮结果。
   * 不适用条件：从附件、工具回执、转述或失败结果自动推定事实。 */
  async function recallTurn({ agent, messages, turn, step, signal }, next) {
    const grant = bindings.get(agent);
    if (!grant?.onRecall || stopped || !signal || signal.aborted) return next();
    const input = Array.isArray(messages) && directInput(messages);
    if (!input) {
      if (Array.isArray(messages) && messages.some(m => m?.role === "user" && m.source?.kind === "user"))
        latest.delete(agent);
      return next();
    }
    if (admittedIds.get(agent) === input.id) return next();
    const marker = {};
    latest.set(agent, marker);
    const decision = await next();
    try {
      if (decision.kind !== "enter" || signal.aborted || latest.get(agent) !== marker ||
          bindings.get(agent) !== grant) return decision;
      const admitted = directInput(decision.messages);
      if (admitted?.id !== input.id || admitted.query !== input.query) return decision;
      admittedIds.set(agent, input.id);
      const queries = new Set(grant.routes.filter(([cue]) => input.query.includes(cue)).map(([, query]) => query));
      if (queries.size !== 1 || resolve(agent) !== grant) return decision;
      const result = await manager.recall(agent, [...queries][0]);
      if (result.hits.length && !signal.aborted && latest.get(agent) === marker && resolve(agent) === grant)
        await grant.onRecall({ agent, messageId: input.id, turn, step, result });
    } catch {
      ctx.logger.warn("lingshu: recall unavailable");
    }
    return decision;
  }

  /** 功能名：打开待我复核。适用条件：用户在本会话发出不含参数的专用命令。
   * 子功能：重复打开复用同次审阅服务，命令记录不含地址、原件或授权。
   * 不适用条件：把命令文本当成核准决定或让助手替人确认。 */
  async function review({ agent, rawInput, signal }) {
    const grant = resolve(agent);
    const denied = { kind: "error", text: "无法打开复核页，请核对本次授权、审阅资格和本机接入。" };
    if (!grant?.openReview || signal.aborted || rawInput.trim()) return denied;
    let pending = windows.get(agent);
    if (pending ? pending.grant !== grant : windows.size >= limit) return denied;
    const created = !pending;
    /** 功能名：复核窗口归属。适用条件：异步打开前后。
     * 子功能：同时核对会话、授权、取消状态和当前窗口。不适用条件：续用已经退出的服务。 */
    const current = () => !signal.aborted && windows.get(agent) === pending && resolve(agent) === grant;
    try {
      if (!pending) {
        pending = reviewWindow(python, grant);
        windows.set(agent, pending);
        pending.done.then(() => windows.delete(agent));
      }
      const url = await pending.ready;
      if (current() && await grant.openReview(url) !== false && current())
        return { kind: "success", text: "已打开待我复核。请在本机核对原件、版本和依据。" };
    } catch { /* 宿主的报错文字不能决定授权或复用窗口的存续。 */ }
    if (created || resolve(agent) !== grant) await pending?.close();
    return denied;
  }

  const manager = attach(ctx, modules, { python, resolve, write, limit,
    managed: true, records: true, requireIssued: true }, keep => {
    if (callbacks) {
      keep(ctx.commands.register({ name: "lingshu-review", description: "在本机打开灵枢的待我复核",
        recordInput: false, handler: review }));
      keep(ctx.on("agent/pre-step", recallTurn, { prepend: true }));
    }
    keep(ctx.on("agent/disposed", ({ agent }) => revoke(agent)));
    keep(ctx.on("session/disposed", session => {
      retired.add(session);
      for (const page of windows.values()) if (page.grant.session === session) void page.close();
    }));
    keep(() => {
      stopped = true;
      return Promise.all(Array.from(windows.values(), page => page.close()));
    });
    install?.(keep, resolve);
  });
  return { bind, revoke, close: manager.close, preload: manager.preload, recall: manager.recall,
    isBound: agent => !!resolve(agent),
    /** 功能名：核对登记归属。适用条件：本机请求断开，可在授权失效后使用。
     * 子功能：核对原会话对象。不适用条件：判断当前读取资格或复用同号会话。 */
    isRegistered: agent => !!agent?.session &&
      (bindings.get(agent) ?? windows.get(agent)?.grant)?.session === agent.session };
}

/** 功能名：交付已装配的宿主服务。适用条件：工具和命令均已登记。
 * 子功能：提供服务失败时先封闭本次入口，再等待撤销；不对宿主转交内部关闭句柄。
 * 不适用条件：修改其他插件已有的服务或掩盖注册异常。 */
export async function provide(ctx, { close, ...service }) {
  try {
    await ctx.provide("lingshu", service);
  } catch (error) {
    try { await close(); }
    catch (cleanup) { throw new AggregateError([error, cleanup], "provide"); }
    throw error;
  }
}

/** 功能名：向 DSH 提供受管入口。适用条件：可信本机的 Cordis 装配。
 * 子功能：只接受显式宿主路径和运行开关，由宿主在确认身份后调用 bind。
 * 不适用条件：通过静态配置向任意对话发放权限。 */
export async function apply(ctx, config) {
  if (!config || Object.keys(config).some(k => !["dshRoot", "python", "write", "limit"].includes(k)))
    throw new Error("invalid_config");
  const modules = await hostModules(config.dshRoot);
  await provide(ctx, mount(ctx, modules, config));
}
