/** 持有人给出单个会话的上限，DSH 原生命令与当轮审批决定是否在现场连接。 */
import { createHash } from "node:crypto";
import { lstatSync, readFileSync } from "node:fs";
import { dirname, isAbsolute } from "node:path";
import { directInput, revision } from "./dsh_session.mjs";
import { hostModules, legacyConflict, mount } from "./dsh_plugin.mjs";

export const name = "lingshu-host";
export const inject = ["sessions", "agents", "tools", "commands", "approval"];
const key = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/;
const denied = Object.freeze({ kind: "error", text: "无法连接。请核对当前会话、绑定文件、签发版及旧工具是否已退出。" });

/** 功能名：读取持有人固定的绑定文件。适用条件：本机受信任目录和生成条目时的摘要。
 * 子功能：复查文件类型、大小和原始字节。任何异常均用固定原因拒绝，不向宿主报告私有路径。
 * 不适用条件：按修改时间、会话编号或其他同名文件重新认领。 */
function pinned(file, digest) {
  try {
    const info = lstatSync(file);
    if (lstatSync(dirname(file)).isDirectory() && info.isFile() && info.nlink === 1 && info.size <= 16384) {
      const bytes = readFileSync(file);
      if (info.size === bytes.length && createHash("sha256").update(bytes).digest("hex") === digest)
        return bytes;
    }
  } catch { /* 文件不再可用时停止交付。 */ }
  throw new Error("binding_unavailable");
}

/** 功能名：固定本次宿主的授权上限。适用条件：安装命令已核验同一私有文件和指定账本。
 * 子功能：严格核对独立字段、规范字节、会话范围和写入开关。
 * 不适用条件：读取旧 profile、从提示或工具参数补全身份。 */
function ceiling({ bindingFile, bindingSha256, write }) {
  if (typeof bindingFile !== "string" || !isAbsolute(bindingFile) ||
      typeof bindingSha256 !== "string" || !/^[a-f0-9]{64}$/.test(bindingSha256))
    throw new Error("invalid_config");
  const bytes = pinned(bindingFile, bindingSha256);
  let value;
  try { value = JSON.parse(bytes); } catch { throw new Error("invalid_binding"); }
  const { account, format, home, recordScope, session, stamp, subject } = value ?? {};
  const fixed = { account, format, home, recordScope, session, stamp, subject, write };
  if (format !== "lingshu-dsh-binding/1" || typeof home !== "string" || !isAbsolute(home) ||
      ![account, session, subject].every(id => typeof id === "string" && key.test(id)) ||
      typeof recordScope !== "string" || !/^(session|self|project|shared):[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/.test(recordScope) ||
      (recordScope.startsWith("session:") && recordScope !== "session:" + session) ||
      typeof write !== "boolean" || typeof stamp !== "string" || !/^[a-f0-9]{64}$/.test(stamp) ||
      !bytes.equals(Buffer.from(JSON.stringify(fixed)))) throw new Error("invalid_binding");
  return { session, grant: Object.freeze({ account, home, recordScope, stamp, subject, write }) };
}

/** 功能名：让审批卡上的长标识可折行。适用条件：已核过格式的账户、主体和范围。
 * 子功能：每十六个字符之间给窄屏一个可选断行点，长标识仍可全部查看。
 * 不适用条件：构造绑定文件、传输参数或用于比较身份。 */
function displayId(value) {
  return value.replace(/.{16}(?=.)/g, "$&\u200b");
}

/** 功能名：为已选定的会话装配连接命令。适用条件：独占本机，宿主能确认当前使用者并提供可信审批。
 * 子功能：核对原生注册对象，按申请、准入、确认三步绑定。断开、卸载与换版使待决申请失效。
 * 不适用条件：共享登录、自动同意审批、委派子会话、从快照继承连接或认证外部用户。 */
export function mountHost(ctx, modules, config) {
  const { session, grant } = ceiling(config);
  const { bindingFile, bindingSha256 } = config;
  let pending, stopped = false;

  /** 功能名：核对正在使用的智能体。适用条件：准备申请、同意后、交付前。
   * 子功能：双注册表同时指向同一对原对象，拒绝分叉、委派和替换。不适用条件：仅看持久编号。 */
  function eligible(agent) {
    const live = agent?.session, head = live?.header;
    return !stopped && agent?.id === session && live?.id === session && head?.id === session &&
      head.isSeeded === false && head.parentSession === undefined && head.origin === undefined &&
      (head.delegationDepth ?? 0) === 0 && ctx.agents.get(session) === agent &&
      ctx.sessions.get(session) === live && !!pinned(bindingFile, bindingSha256);
  }

  const service = mount(ctx, modules, config, { eligible, callbacks: false });

  /** 功能名：复核申请前提。适用条件：发起或结束一次审批。
   * 子功能：不可用、换版、旧工具共存时拒绝。不适用条件：对未知账户尝试试读。 */
  function ready(agent) {
    try {
      return eligible(agent) && !legacyConflict(ctx, agent) && revision(grant.home, true) === grant.stamp;
    } catch { return false; }
  }

  /** 功能名：结束等待。适用条件：本次申请被取消、过期或已处理。
   * 子功能：先作废现场再终止审批。不适用条件：迟到结果影响下一次申请。 */
  function cancel(request) {
    if (!request || pending !== request) return;
    pending = undefined;
    request.stop.abort();
  }

  /** 功能名：断开当前会话。适用条件：本机命令或宿主撤权。
   * 子功能：取消待决审批，回收旧连接和旧预加载。不适用条件：撤销已落库的业务操作。 */
  async function revoke(agent) {
    if (pending?.agent === agent) cancel(pending);
    await service.revoke(agent);
  }

  /** 功能名：接收本机连接命令。适用条件：本人在绑定会话单独发出无参命令。
   * 子功能：先登记两分钟内的一次申请，查状态不暴露账户，允许在授权失效时断开。
   * 不适用条件：在轮次外签发授权、处理模型发言或保存命令参数。 */
  async function command(action, { agent, signal, rawInput }) {
    if (signal.aborted || rawInput.trim() || stopped) return denied;
    if (action === "disconnect") {
      await revoke(agent);
      return { kind: "success", text: "已取消本会话的申请并断开灵枢连接。" };
    }
    const bound = service.isBound(agent);
    if (!ready(agent)) {
      if (pending?.agent === agent) cancel(pending);
      return denied;
    }
    if (bound) return { kind: "success", text: grant.write ? "灵枢已连接，允许读写。" : "灵枢已连接，只读。" };
    if (pending?.agent === agent)
      return { kind: "success", text: pending.asking ? "正在等待本次确认。" : "等待下一条直接文字输入。" };
    if (action === "status") return { kind: "success", text: "灵枢未连接。可用 /lingshu-connect 申请连接。" };
    cancel(pending);
    const request = { agent, live: agent.session, stop: new AbortController(), asking: false };
    pending = request;
    AbortSignal.timeout(120000).addEventListener("abort", () => cancel(request), { once: true, signal: request.stop.signal });
    return { kind: "success", text: "请在两分钟内单独发一条文字，并在 DSH 审批框确认。未确认前无权读取。" };
  }

  /** 功能名：在原生对话轮中请求一次连接。适用条件：本人申请后第一条准入的直接文字。
   * 子功能：重核原文、会话、授权版和未被取消的请求。仅接受本轮一次明确同意。
   * 不适用条件：审批命令自身、附件、改写、工具输出或静默重试。 */
  async function confirm({ agent, messages, signal }, next) {
    const req = pending;
    if (!req || req.agent !== agent || req.asking ||
        !messages.some(m => m?.role === "user" && m.source?.kind === "user")) return next();
    req.asking = true;
    const input = messages.length === 1 && directInput(messages);
    let decision;
    try {
      decision = await next();
      const admitted = decision.kind === "enter" && directInput(decision.messages);
      if (!input || admitted?.id !== input.id || admitted.query !== input.query ||
          pending !== req || signal.aborted || agent.session !== req.live || !ready(agent)) return decision;
      const mode = grant.write ? "读写" : "只读";
      const person = displayId(grant.account + "/" + grant.subject);
      const scope = displayId(grant.recordScope);
      const outcome = await ctx.approval.request({
        agent, toolName: "lingshu-connect", signal: AbortSignal.any([signal, req.stop.signal]),
        reason: "Connect the current session to the operator-selected memory scope.",
        displayReason: {
          en: "Connect " + person + " to " + scope +
            (grant.write ? " (read/write)" : " (read only)") +
            " for this live session until disconnected? Tool results can remain in chat history.",
          zh: "允许当前会话以 " + person + " 连接 " + scope +
            "（" + mode + "），持续到断开、撤权或本次会话结束？查到的内容可能保留在会话历史中。",
        },
      });
      if (outcome === "allowed-once" && pending === req && !signal.aborted &&
          agent.session === req.live && ready(agent)) service.bind(agent, grant);
      return decision;
    } catch (error) {
      if (!decision) throw error;
      ctx.logger.warn("lingshu: connection unavailable");
      return decision;
    } finally {
      cancel(req);
    }
  }

  const descriptions = { connect: "申请连接灵枢", status: "查看灵枢连接状态", disconnect: "取消申请或断开灵枢" };
  for (const [action, description] of Object.entries(descriptions))
    ctx.commands.register({ name: "lingshu-" + action, description, recordInput: false,
      handler: invocation => command(action, invocation) });
  ctx.on("agent/pre-step", confirm, { prepend: true });
  ctx.on("agent/disposed", ({ agent }) => { if (pending?.agent === agent) cancel(pending); });
  ctx.on("session/disposed", live => { if (pending?.live === live) cancel(pending); });
  ctx.effect(() => () => { stopped = true; cancel(pending); }, "lingshu.host");
  return { revoke, preload: service.preload, recall: service.recall };
}

/** 功能名：按本机条目装配宿主。适用条件：DSH 已提供智能体注册表、工具、命令及审批服务。
 * 子功能：拒绝未知配置，绑定留在插件内部，仅暴露撤权和受管调阅。不适用条件：装配多个账户或静默切换。 */
export async function apply(ctx, config) {
  if (!config || Object.keys(config).some(k => !["dshRoot", "python", "write", "bindingFile", "bindingSha256"].includes(k)))
    throw new Error("invalid_config");
  ctx.provide("lingshu", mountHost(ctx, await hostModules(config.dshRoot), config));
}
