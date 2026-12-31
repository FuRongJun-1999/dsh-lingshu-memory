/** 持有人给出单个会话的上限，DSH 原生命令与当轮审批决定是否在现场连接。 */
import { createHash, randomUUID } from "node:crypto";
import { sessionProof } from "./dsh_chat.mjs";
import { closeSync, lstatSync, openSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join } from "node:path";
import { installHistory } from "./dsh_history.mjs";
import { directInput, revision } from "./dsh_session.mjs";
import { checkCommands, hostModules, legacyConflict, mount, provide } from "./dsh_plugin.mjs";

export const name = "lingshu-host";
export const inject = ["sessions", "agents", "tools", "commands", "approval"];
const key = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/;
const denied = Object.freeze({ kind: "error", text: "无法确认这次连接，已保留原资料。请从原助手打开原聊天，或在灵枢工作台点「连接 DSH」后新建聊天。" });
const disabled = "DSH 审批策略为 never 时无法弹窗。需要连接时，请由持有人确认是否改用 ask。";
const unavailable = "审批服务不可用，请检查 DSH 审批入口。";
const retry = "可用 /lingshu-connect 重新申请。";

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
function ceiling(ctx, { bindingFile, bindingSha256, write, dshRoot }) {
  if (typeof bindingFile !== "string" || !isAbsolute(bindingFile) ||
      typeof bindingSha256 !== "string" || !/^[a-f0-9]{64}$/.test(bindingSha256))
    throw new Error("invalid_config");
  const bytes = pinned(bindingFile, bindingSha256);
  let value;
  try { value = JSON.parse(bytes); } catch { throw new Error("invalid_binding"); }
  const { account, format, home, recordScope, session, stamp, subject } = value ?? {};
  if (format === "lingshu-dsh-personal/1") {
    const {source, operator, profile, nonce} = value;
    const fixed = {account, dshRoot, format, history: value.history, home, ingest: value.ingest, nonce, operator, profile, recordScope, source, subject, write};
    if (value.ingest !== undefined && (value.ingest !== true || !value.history?.length)) throw new Error("invalid_binding");
    if (value.history !== undefined && !Array.isArray(value.history)) throw new Error("invalid_binding");
    if (![account, source, subject, operator].every(id => typeof id === "string" && key.test(id)) ||
        ![home, dshRoot, profile].every(p => typeof p === "string" && isAbsolute(p)) ||
        typeof write !== "boolean" || recordScope !== "self:" + subject ||
        typeof nonce !== "string" || !/^[0-9a-f]{48}$/.test(nonce) ||
        !bytes.equals(Buffer.from(JSON.stringify(fixed))))
      throw new Error("invalid_binding");
    if (!sameProfile(ctx,profile))
      throw new Error("invalid_binding · 未能核实原 DSH 入口，请从原助手重新打开。原资料已保留。（LINGSHU_DSH_PROFILE）");
    return { personal: Object.freeze(fixed), grant: Object.freeze({ account, home, recordScope, subject, write }) };
  }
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

const duration = 8 * 3600 * 1000;

/** 功能名：核对 DSH 当前入口。适用条件：宿主原生 profile 或保留的旧启动方式。
 * 子功能：用原生目录复核签发位置，拒绝两处说法冲突。不适用条件：不执行启动脚本或采信聊天参数。 */
function sameProfile(ctx, path) {
  const declared = process.env.LINGSHU_DSH_PROFILE;
  const actual = ctx.get?.("profileContext")?.dir;
  return (actual !== undefined || declared !== undefined) &&
    (actual === undefined || actual === path) && (declared === undefined || declared === path);
}

/** 功能名：为同一顶层会话核对已同意的时限。适用条件：本机受信任的 DSH 注册表和完整首句。
 * 子功能：只存原始创建信息与首句的摘要、授权版本和截止时间，断开时写入停用状态。
 * 不适用条件：不按标题恢复、不给分支或凭据缺失的聊天发证，不记录原话。 */
function continuity(personal, bindingFile, bindingSha256) {
  const active = new WeakMap();
  /** 功能名：生成本地回执索引。适用条件：调用方已固定字段顺序。
   * 子功能：只使用摘要定位会话文件。不适用条件：不用于授予权限或判断持有人身份。 */
  const sum = value => createHash("sha256").update(JSON.stringify(value)).digest("hex");
  /** 功能名：确认原始聊天。适用条件：没有继承事件的宿主会话。
   * 子功能：用已准入首句处理首次保存，重连时只认宿主已存的原始事件。不适用条件：恢复缺页或来源不明的窗口。 */
  function evidence(live, input) {
    if (!personal || !live || (live.inheritedEventCount ?? 0)!==0) return;
    const handoff={};
    const proof=sessionProof(live,input,handoff);
    if (!proof) return;
    const token=sum([bindingSha256,proof.key]);
    const file=join(dirname(bindingFile),".lingshu-session-"+token+".json");
    return {file,token,anchor:handoff.anchor??proof.anchor};
  }
  /** 功能名：读取上次批准。适用条件：同一受管绑定和会话。
   * 子功能：拒绝时间倒退、换号、错版与改写的回执。不适用条件：不替代每次交付前的授权表检查。 */
  function previous(proof) {
    if (!proof) return;
    const info=lstatSync(proof.file,{throwIfNoEntry:false});
    if (!info) return;
    if (!info.isFile() || info.nlink!==1 || info.size>2048) throw new Error("receipt");
    const raw=readFileSync(proof.file,"utf8");
    const {body,hash}=JSON.parse(raw);
    if (!body || sum(body)!==hash || body.token!==proof.token || body.anchor!==proof.anchor ||
        !["active","off"].includes(body.state) || !Number.isSafeInteger(body.at) ||
        !Number.isSafeInteger(body.until) || body.at>Date.now() ||
        body.until-body.at!==duration || typeof body.stamp!=="string" || !/^[a-f0-9]{64}$/.test(body.stamp))
      throw new Error("receipt");
    return {body,hash};
  }
  /** 功能名：更新连接回执。适用条件：审批结果仍属于本次请求，或持有人断开原聊天。
   * 子功能：排他占用并重读旧版本，替换前验证摘要，迟到的答复不得覆盖撤权。不适用条件：不写入业务记录。 */
  function replace(proof,expected,body) {
    const lock=proof.file+".lock";
    const temp=proof.file+"."+randomUUID();
    const handle=openSync(lock,"wx",0o600);
    try {
      if (previous(proof)?.hash!==expected) throw new Error("changed");
      const hash=sum(body);
      writeFileSync(temp,JSON.stringify({body,hash}),{flag:"wx",mode:0o600,flush:true});
      renameSync(temp,proof.file);
      return hash;
    } finally {
      closeSync(handle);
      unlinkSync(lock);
    }
  }
  /** 功能名：复核本轮连接。适用条件：已批准且仍在有效期。
   * 子功能：每次使用核对当前回执，首句落盘后还须相符。不适用条件：不为未签发的会话恢复权限。 */
  function valid(live) {
    const current=active.get(live);
    if (!current) return true;
    const proof=evidence(live)??current.proof;
    return proof.anchor===current.proof.anchor && previous(proof)?.hash===current.hash;
  }
  /** 功能名：绑定有限租期。适用条件：现场人类同意或者原有批准仍有效。
   * 子功能：有效时仅复用剩余时限，过期后一次确认产生新时限。不适用条件：不延长活动租期或自动恢复断开。 */
  function link(service,req,grant,input,restore) {
    const proof=evidence(req.live,input);
    const old=previous(proof);
    const now=Date.now();
    if (old?.hash!==req.saved?.hash || (req.proof && req.proof.anchor!==proof?.anchor)) throw new Error("changed");
    if (restore && (!proof || old?.body.state!=="active" || old.body.stamp!==req.stamp || now>=old.body.until))
      throw new Error("stale");
    const until=restore?old.body.until:now+duration;
    let hash;
    if (proof) {
      hash=restore?old.hash:replace(proof,old?.hash,{token:proof.token,anchor:proof.anchor,
        stamp:req.stamp,state:"active",at:now,until,nonce:randomUUID()});
      active.set(req.live,{proof,hash});
    }
    try {
      const lease=Object.freeze({path:bindingFile,fingerprint:bindingSha256,stamp:req.stamp,until,
        deadline:performance.now()+until-now});
      service.bind(req.agent,{...grant,stamp:req.stamp,personal:lease});
    } catch(error) {
      if (proof) disconnect(req.live);
      throw error;
    }
  }
  /** 功能名：断开后禁止无感恢复。适用条件：持有人断开或宿主调用撤权。
   * 子功能：保留原件，撤销同一会话的旧确认并阻止重复响应。不适用条件：不修改其他聊天。 */
  function disconnect(live) {
    const proof=active.get(live)?.proof??evidence(live);
    active.delete(live);
    const old=previous(proof);
    if (old?.body.state==="active") replace(proof,old.hash,{...old.body,state:"off",nonce:randomUUID()});
  }
  /** 功能名：发现运行中到期。适用条件：已核实的活动聊天。
   * 子功能：只在首次过期后再次提出确认。不适用条件：不为取消和拒绝反复弹窗。 */
  function expired(live) {
    const item=active.get(live);
    if (!item || item.asked) return false;
    try {
      const old=previous(item.proof);
      if (old?.hash!==item.hash || old.body.until>Date.now()) return false;
      item.asked=true;
      return true;
    } catch { return false; }
  }
  return {evidence,previous,valid,link,disconnect,expired};
}

/** 功能名：为已选定的会话装配连接命令。适用条件：独占本机，宿主能确认当前使用者并提供可信审批。
 * 子功能：核对原生注册对象，按申请、准入、确认三步绑定。断开、卸载与换版使待决申请失效。
 * 不适用条件：共享登录、自动同意审批、委派子会话、从快照继承连接或认证外部用户。 */
export function mountHost(ctx, modules, config) {
  const { session, grant, personal } = ceiling(ctx,config);
  const receipt = continuity(personal,config.bindingFile,config.bindingSha256);
  const { bindingFile, bindingSha256 } = config;
  let history;
  const failures = new WeakMap();
  const waiting = new Map(), offered = new WeakSet(), fresh = new WeakSet();
  let stopped = false;

  /** 功能名：复核个人模板。适用条件：独占配置、签发过的个人库与新的顶层会话。
   * 子功能：在同一份验过摘要的授权表内核对模板、执行人、登记和停用名单。
   * 不适用条件：靠主体名、工作路径或恢复的会话取得权限。 */
  function current(agent) {
    if (!personal) return revision(grant.home, true);
    const { source, subject, account, operator, write, profile } = personal;
    if (!sameProfile(ctx,profile)) throw new Error("profile");
    return revision(grant.home, true, ({table, retired}) => {
      const info = table.governance, entry = info?.personal?.[source];
      if (!entry || entry.binding !== bindingSha256 || entry.write !== write ||
          table.account !== account || table.sessions[source] !== subject ||
          (personal.history && !Array.isArray(entry.sources)) ||
          info.operators[source] !== operator || !["ai","service"].includes(info.principals[operator]) ||
          !table.identities.includes(subject) || Object.hasOwn(info.duties ?? {}, source) ||
          (personal.ingest && entry.ingest !== true) ||
          ((write || personal.ingest) && !table.rights?.[grant.recordScope]?.write?.includes(source)) ||
          (Object.hasOwn(table.sessions, agent.id) && (agent.id!==source || !receipt.evidence(agent.session))) || retired.includes(agent.id))
        throw new Error("access");
    });
  }

  /** 功能名：核对正在使用的智能体。适用条件：准备申请、同意后、交付前。
   * 子功能：双注册表同时指向同一对原对象，拒绝分叉、委派和替换。不适用条件：仅看持久编号。 */
  function eligible(agent) {
    const live = agent?.session, head = live?.header;
    const sid = personal ? agent?.id : session;
    return !stopped && typeof sid === "string" && key.test(sid) && agent?.id === sid &&
      (!personal || (sameProfile(ctx,personal.profile) && (live?.inheritedEventCount??0)===0 &&
        ((fresh.has(live) && live.firstLiveSeq===0) || !!receipt.evidence(live)) && receipt.valid(live))) &&
      live?.id === sid && head?.id === sid &&
      head.isSeeded === false && head.parentSession === undefined && head.origin === undefined &&
      (head.delegationDepth ?? 0) === 0 && ctx.agents.get(sid) === agent &&
      ctx.sessions.get(sid) === live && !!pinned(bindingFile, bindingSha256);
  }

  /** 功能名：复核申请前提。适用条件：发起或结束一次审批。
   * 子功能：不可用、换版、旧工具共存时拒绝。不适用条件：对未知账户尝试试读。 */
  function ready(agent, stamp = grant.stamp) {
    try {
      if (!eligible(agent) || legacyConflict(ctx, agent)) return false;
      const now = current(agent);
      return stamp === undefined ? !!personal : now === stamp;
    } catch { return false; }
  }

  /** 功能名：核对审批方式。适用条件：申请、发起审批和采纳答复时。
   * 子功能：区分禁止弹窗和服务不可用，只有 ask 可继续。不适用条件：代用户修改审批策略。 */
  function blocked(live) {
    try {
      const policy = ctx.approval.effectivePolicy(live);
      if (policy === "never") return disabled;
      if (policy === "ask" && typeof ctx.approval.request === "function") return;
    } catch { /* 宿主异常不带入会话。 */ }
    return unavailable;
  }

  /** 功能名：保留本次连接失败的提示。适用条件：原智能体及其会话仍在等待同一个申请。
   * 子功能：只记录固定原因，供状态命令查询。不适用条件：向模型注入通知或继承旧会话结果。 */
  function explain(req, reason) {
    if (waiting.get(req.agent) !== req || req.agent.session !== req.live || stopped) return;
    failures.set(req.agent, { live: req.live, reason, history: !!req.selection });
    try { ctx.logger.warn(req.selection ? "旧会话接续未完成。" + reason + "请重新选择来源。" : "灵枢未连接。" + reason + retry); }
    catch { /* 状态命令仍可查询。日志故障不能阻止取消或超时。 */ }
  }

  /** 功能名：结束等待。适用条件：本次申请被取消、过期或已处理。
   * 子功能：先作废现场再终止审批。不适用条件：迟到结果影响下一次申请。 */
  function cancel(request) {
    if (!request || waiting.get(request.agent) !== request) return;
    waiting.delete(request.agent);
    request.stop.abort();
  }

  /** 功能名：断开当前会话。适用条件：本机命令或宿主撤权。
   * 子功能：取消待决审批，回收旧连接和旧预加载。不适用条件：撤销已落库的业务操作。 */
  async function revoke(agent) {
    cancel(waiting.get(agent));
    if (agent?.session) offered.add(agent.session);
    failures.delete(agent);
    history?.clear(agent);
    try { receipt.disconnect(agent?.session); }
    finally { await service.revoke(agent); }
  }

  /** 功能名：接收本机连接命令。适用条件：本人直接发出命令，仅断开时忽略尾随参数。
   * 子功能：先登记两分钟内的一次申请，查状态不暴露账户，允许在授权失效时断开。
   * 不适用条件：在轮次外签发授权、处理模型发言或保存命令参数。 */
  async function command(action, { agent, signal, rawInput }) {
    if (signal.aborted || stopped || (action !== "disconnect" && rawInput.trim())) return denied;
    const pending = waiting.get(agent);
    if (action === "disconnect") {
      const live = agent?.session;
      const cancelling = !!live && pending?.agent === agent && pending.live === live;
      const registered = service.isRegistered(agent);
      // 换绑后仍须回收该智能体的旧现场，不能承诺旧现场未被清理。
      await revoke(agent);
      if (registered) return { kind: "success", text: "已断开本会话的灵枢连接。" };
      if (cancelling) return { kind: "success", text: "已取消本会话的灵枢连接申请。" };
      return { kind: "error", text: "本会话没有待处理的申请或连接。已清理该智能体的旧状态。" };
    }
    if (action === "connect" && agent?.session) offered.add(agent.session);
    const bound = service.isBound(agent);
    if (!ready(agent)) {
      if (pending?.agent === agent) cancel(pending);
      if (personal) return { kind: "error", text: denied.text +
        "无法确认原聊天或授权已变化。原资料已保留。请从原助手打开，或新建聊天。新顶层窗口需重新确认，不继承固定绑定。" };
      return denied;
    }
    if (bound && pending?.selection) return { kind: "success", text: "等待本次旧会话接续确认。可用 /lingshu-release 取消。" };
    if (bound) {
      const last = failures.get(agent);
      const reason = last?.history && last.live === agent.session ? "上次接续未完成。" + last.reason : "";
      const mode = grant.write ? "灵枢已连接，允许读写。" : personal?.ingest ? "灵枢已连接，常规工具只读。" : "灵枢已连接，只读。";
      return { kind: "success", text: mode + reason + (history?.diary?.status(agent) ?? "") };
    }
    const block = blocked(agent.session);
    if (block && action === "connect") {
      if (pending?.agent === agent) cancel(pending);
      failures.set(agent, { live: agent.session, reason: block });
      return { kind: "error", text: "灵枢未连接。" + block + retry };
    }
    if (pending?.agent === agent) {
      const waiting = pending.asking ? "正在等待本次确认。" : "等待下一条直接文字输入。";
      return { kind: "success", text: waiting + (block ?? "") };
    }
    if (action === "status") {
      const last = failures.get(agent);
      const reason = last?.live === agent.session ? "上次申请未完成。" + last.reason : block;
      return { kind: "success", text: "灵枢未连接。" + (reason ? reason + retry : "可用 /lingshu-connect 申请连接。") };
    }
    failures.delete(agent);
    cancel(pending);
    if (!schedule(agent,undefined,true)) return denied;
    return { kind: "success", text: "请在两分钟内发一条纯文字，并在 DSH 审批框确认。未确认前无权读取。未弹窗或连接失败时用 /lingshu-status 查看原因。" };
  }

  /** 功能名：登记单个现场的申请。适用条件：已核对模板或固定绑定。
   * 子功能：保存本轮授权版本和两分钟期限，互不取消并行窗口。不适用条件：持久续签。 */
  function schedule(agent, selection, explicit=false) {
    let stamp,proof,saved;
    try {
      if (!eligible(agent) || legacyConflict(ctx, agent)) return false;
      stamp = current(agent);
      if (!personal && grant.stamp !== stamp) return false;
      if (personal && !selection) {
        proof=receipt.evidence(agent.session);
        saved=receipt.previous(proof);
        if (!explicit && saved && (saved.body.state==="off" || saved.body.stamp!==stamp)) return false;
        if (!fresh.has(agent.session) && !saved && agent.id!==personal.source) return false;
      }
    } catch { return false; }
    failures.delete(agent);
    const request = { agent, live: agent.session, stamp, selection, proof, saved, stop: new AbortController(), asking: false };
    waiting.set(agent,request);
    AbortSignal.timeout(120000).addEventListener("abort", () => {
      explain(request, "申请已超过两分钟。");
      cancel(request);
    }, { once: true, signal: request.stop.signal });
    return true;
  }

  /** 功能名：在原生对话轮中请求一次连接。适用条件：本人申请后第一条准入的直接文字。
   * 子功能：忽略非本人来源的通知，重核唯一原话、会话、策略和授权版。仅接受本轮一次明确同意。
   * 不适用条件：审批命令自身、附件、改写、工具输出或静默重试。 */
  async function confirm({ agent, messages, signal }, next) {
    const live = agent?.session;
    const first = personal && live && directInput(messages);
    const due = first && !first.query.trimStart().startsWith("/") && receipt.expired(live);
    if (due) await service.revoke(agent);
    const offer = !offered.has(live) || due;
    if (first && offer && !first.query.trimStart().startsWith("/")) {
      offered.add(live);
      const reason = blocked(live);
      if (reason || !schedule(agent)) {
        failures.set(agent, { live, reason: reason ?? denied.text });
        if (reason) ctx.logger.warn("灵枢未连接。" + reason + retry);
      }
    }
    const req = waiting.get(agent);
    if (!req || req.agent !== agent || req.asking ||
        !messages.some(m => m?.role === "user" && m.source?.kind === "user")) return next();
    req.asking = true;
    const input = directInput(messages);
    let decision;
    try {
      decision = await next();
      const admitted = decision.kind === "enter" && directInput(decision.messages);
      if (waiting.get(agent) !== req || agent.session !== req.live) return decision;
      if (!input || admitted?.id !== input.id || admitted.query !== input.query) {
        explain(req, "未能确认唯一一条准入前后一致的原话。重新申请后请单独发一条纯文字。");
        return decision;
      }
      const before = blocked(req.live);
      if (before || signal.aborted || !ready(agent, req.stamp)) {
        explain(req, before ?? (signal.aborted ? "本轮已取消。" : denied.text));
        return decision;
      }
      const previous=req.saved?.body;
      if (personal && previous?.state==="active" && previous.stamp===req.stamp && Date.now()<previous.until) {
        receipt.link(service,req,grant,input.query,true);
        await history?.diary?.sync(agent,signal);
        return decision;
      }
      const reconnect=previous?.state==="active" && previous.stamp===req.stamp;
      const mode = grant.write ? "读取、写入、订正、撤回" : personal?.ingest ? "常规工具只读" : "只读";
      const person = displayId(grant.account + "/" + grant.subject);
      const scope = displayId(grant.recordScope);
      const actor = personal ? displayId(personal.operator) : "";
      const resume = req.selection?.source.name;
      const archive = personal?.ingest;
      const outcome = await ctx.approval.request({
        agent, toolName: resume ? "lingshu-resume" : "lingshu-connect", signal: AbortSignal.any([signal, req.stop.signal]),
        reason: resume ? "Read selected history in this window." : "Connect the current session to the operator-selected memory scope.",
        displayReason: resume ? {
          zh: "允许 " + person + " 的执行人 " + actor + " 在本窗口只读调阅「" + resume +
            "」中的用户原话与助手答复？可多次查询。交付内容可能留在聊天中。用 /lingshu-release 停止。",
          en: "Allow " + actor + " for " + person + " to read user and assistant text from " + resume +
            " in this window until released? Retrieved quotes can remain in chat.",
        } : {
          en: (archive ? "Import and search all approved user and assistant text in the local diary. " : "") + (personal ? "Personal template · operator " + actor + " · up to 8h. " : "") + "Connect " + person + " to " + scope +
            (grant.write ? " (read/write)" : " (read only)") +
            " for this live session until disconnected? Tool results can remain in chat history.",
          zh: (reconnect ? "确认重新连接原工作身份 "+displayId(agent.id)+"？" : "") + (archive ? "自动保存并可查询持有人指定来源的全部合格用户和助手文字，仅作未核验情景。" : "") + (personal ? "个人库模板 · 执行人 " + actor + " · 最长 8 小时。" : "") + "允许当前会话以 " + person + " 连接 " + scope +
            "（" + mode + "）？" + (personal ? "限本聊天，8 小时内重开会续接。断开或撤权即停止。" : "限本次会话，断开或撤权即停止。") + "查到的内容可能保留在会话历史中。",
        },
      });
      if (waiting.get(agent) !== req || agent.session !== req.live) return decision;
      const after = blocked(req.live);
      if (after) explain(req, after);
      else if (signal.aborted || outcome === "cancelled") explain(req, "本次审批已取消。");
      else if (outcome === "rejected") explain(req, "本次连接申请被拒绝。");
      else if (outcome !== "allowed-once") explain(req, unavailable);
      else if (!ready(agent, req.stamp)) explain(req, denied.text);
      else if (req.selection) history.accept(req.selection);
      else if (!personal) service.bind(agent, grant);
      else {
        receipt.link(service,req,grant,input.query,false);
        await history?.diary?.sync(agent, signal);
      }
      return decision;
    } catch (error) {
      explain(req, decision ? unavailable : "本轮未通过宿主准入。");
      if (!decision) throw error;
      return decision;
    } finally {
      cancel(req);
    }
  }

  const descriptions = { connect: "申请连接灵枢", status: "查看灵枢连接状态", disconnect: "取消申请或断开灵枢" };
  checkCommands(ctx, Object.keys(descriptions));
  const service = mount(ctx, modules, config, { eligible, callbacks: false, install: (keep, resolve) => {
    if (personal?.history) history = installHistory(ctx, personal, resolve, keep, schedule, agent => {
      const pending = waiting.get(agent);
      if (pending?.selection) cancel(pending);
    }, config.python);
    for (const [action, description] of Object.entries(descriptions))
      keep(ctx.commands.register({ name: "lingshu-" + action, description, recordInput: false,
        handler: invocation => command(action, invocation) }));
    keep(ctx.on("agent/pre-step", confirm, { prepend: true }));
    if (personal) keep(ctx.on("session/created", live => {
      if (live.firstLiveSeq === 0) fresh.add(live);
    }));
    keep(ctx.on("agent/disposed", ({ agent }) => cancel(waiting.get(agent))));
    keep(ctx.on("session/disposed", live => {
      fresh.delete(live);
      for (const req of waiting.values()) if (req.live === live) cancel(req);
    }));
    keep(() => { stopped = true; for (const req of waiting.values()) cancel(req); });
  } });
  return { revoke, close: service.close, preload: service.preload, recall: service.recall };
}

/** 功能名：按本机条目装配宿主。适用条件：DSH 已提供智能体注册表、工具、命令及审批服务。
 * 子功能：拒绝未知配置，绑定留在插件内部，仅暴露撤权和受管调阅。不适用条件：装配多个账户或静默切换。 */
export async function apply(ctx, config) {
  if (!config || Object.keys(config).some(k => !["dshRoot", "python", "write", "bindingFile", "bindingSha256"].includes(k)))
    throw new Error("invalid_config");
  await provide(ctx, mountHost(ctx, await hostModules(config.dshRoot), config));
}
