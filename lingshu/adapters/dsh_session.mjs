import { createHash } from "node:crypto";
import { readFileSync, lstatSync } from "node:fs";
import { join } from "node:path";

const oldReads = new Set(["cg", "mdcg_search", "mdcg_recall", "mdcg_get"]);

/** 功能名：核对旧读连接。适用条件：宿主明确选择独立迁移批次。
 * 子功能：限定已签发、只读、无自动复核的连接，固定一份回执和旧号所属域。
 * 不适用条件：将工具参数、旧域或回执视为身份。 */
function legacyArgs(legacy, requireIssued, review) {
  if (legacy === undefined) return [];
  if (!requireIssued || review !== undefined || !legacy || !Object.isFrozen(legacy) ||
      typeof legacy.ticket !== "string" || !/^[a-f0-9]{64}$/.test(legacy.ticket) ||
      typeof legacy.tenant !== "string" || !/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/.test(legacy.tenant))
    throw new Error("invalid_access");
  return ["--legacy-ticket", legacy.ticket, "--legacy-tenant", legacy.tenant];
}

/** 功能名：核对交付时授权。适用条件：账户专用本地目录。
 * 子功能：核对持久版本与表摘要，任一单独变化时暂停。不适用条件：不认证宿主或批准读者。 */
export function revision(home, requireIssued, inspect = undefined) {
  const file = join(home, "read-access.json"), head = join(home, "read-access.head.json");
  const info = lstatSync(file), version = lstatSync(head, { throwIfNoEntry: false });
  if (!info.isFile() || info.nlink !== 1 || info.size > 65536) throw new Error("access_unavailable");
  const raw = readFileSync(file);
  if (!version) {
    if (requireIssued) throw new Error("access_unavailable");
    return createHash("sha256").update(raw).digest("hex");
  }
  if (!version.isFile() || version.nlink !== 1 || version.size > 1048576) throw new Error("access_unavailable");
  const body = readFileSync(head);
  const seal = JSON.parse(raw.toString("utf8"));
  const stamp = seal?.stamp;
  if (seal?.format !== "issued-access/1" || typeof stamp !== "string" || !/^[a-f0-9]{64}$/.test(stamp) ||
      !Number.isSafeInteger(seal.revision) || seal.revision < 1 ||
      JSON.stringify({format: seal.format, revision: seal.revision, stamp}) !== raw.toString("utf8"))
    throw new Error("access_unavailable");
  let verified = body;
  if (createHash("sha256").update(body).digest("hex") !== stamp) {
    const pointer = JSON.parse(body.toString("utf8"));
    const bytes = pointer?.bytes;
    const expected = { bytes, format: "issued-access-side/1", revision: seal.revision, stamp };
    if (!Number.isSafeInteger(bytes) || bytes <= 1048576 || bytes > 33554432 ||
        JSON.stringify(expected) !== body.toString("utf8")) throw new Error("access_unavailable");
    const path = join(home, "read-access.state." + (seal.revision % 2) + ".json");
    const state = lstatSync(path);
    if (!state.isFile() || state.nlink !== 1 || state.size !== bytes ||
        createHash("sha256").update(verified = readFileSync(path)).digest("hex") !== stamp ||
        !readFileSync(head).equals(body)) throw new Error("access_unavailable");
  }
  if (inspect) inspect(JSON.parse(verified));
  return stamp;
}

/**
 * 功能名：翻译宿主的发布库授权。
 * 适用条件：授权由宿主冻结，范围只在启动时指定。
 * 子功能：限制域、标识、个数和重复项，缺省只接私库。
 * 不适用条件：不能据此推断读者身份、项目资格或自我归属。
 */
function publicationArgs({ scopeHome, domain, readScopes }) {
  if (scopeHome === undefined && domain === undefined && readScopes === undefined) return [];
  const key = /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/;
  if (typeof scopeHome !== "string" || !scopeHome ||
      typeof domain !== "string" || !key.test(domain) ||
      !Array.isArray(readScopes) || !Object.isFrozen(readScopes) ||
      !readScopes.length || readScopes.length > 8 ||
      new Set(readScopes).size !== readScopes.length) throw new Error("invalid_scopes");
  const args = ["--scope-home", scopeHome, "--domain", domain];
  for (const scope of readScopes) {
    if (typeof scope !== "string" ||
        !/^(public|(self|shared|project):[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95})$/.test(scope))
      throw new Error("invalid_scopes");
    args.push("--read-scope", scope);
  }
  return args;
}

/** 功能名：统一核对宿主接入开关。
 * 适用条件：直接连接和会话管理器都已填好各自的默认值。
 * 子功能：受管记录只允许签发模式，与旧转述、旧编目、每轮复核分开。
 * 不适用条件：不将字符串、数字或空值转为权限，也不代替单个会话的授权。 */
function useIndex(write, managed, indexed, autoFile, records, requireIssued, legacy, review) {
  if (![write, managed, indexed, autoFile, records].every(flag => typeof flag === "boolean") ||
      (managed && write && !records) || (autoFile && !write) ||
      (records && (!managed || requireIssued !== true || indexed || autoFile ||
        legacy !== undefined || review !== undefined))) throw new Error("invalid_access");
  return indexed || autoFile;
}

/**
 * 功能名：为一份已注册的 DSH 会话开设受管记录或私有工作台通道。
 * 适用条件：可信宿主提供 DSH 模块、独立账户目录、真实会话对象及同步授权函数。
 * 子功能：私有执行器、逐次核对会话及授权、交付前复查、断开时释放插件。
 * 不适用条件：不向全局工具表注册，不接受模型提供的身份，不撤销已经提交的写入。
 */
export async function connect({ Context, Session, beforePrompt = [], Prompt, Tools, Native, Mcp },
                              { sessions, bound, authorize, python, home, journal, write = false,
                                scopeHome, domain, readScopes, managed = false, account, subject,
                                indexed = false, autoFile = false, writerRole, reviewScope, requireIssued = false, legacy,
                               records = false, recordScope, personal }) {
  const publications = publicationArgs({ scopeHome, domain, readScopes });
  indexed = useIndex(write, managed, indexed, autoFile, records, requireIssued, legacy, reviewScope);
  if (records ? typeof recordScope !== "string" || !recordScope || writerRole !== undefined : recordScope !== undefined)
    throw new Error("invalid_access");
  const cues = indexed ? ["--indexed"] : [];
  if (typeof requireIssued !== "boolean" || (requireIssued && !managed)) throw new Error("invalid_access");
  if (requireIssued) cues.push("--require-issued");
  if (records) cues.push("--record-scope=" + recordScope);
  if (personal !== undefined) {
    if (!records || !requireIssued || recordScope !== "self:" + subject ||
        !Object.isFrozen(personal) || !(personal.until > Date.now())) throw new Error("invalid_access");
    cues.push("--personal-file=" + personal.path, "--personal-digest=" + personal.fingerprint,
      "--personal-stamp=" + personal.stamp, "--personal-until=" + personal.until);
  }
  cues.push(...legacyArgs(legacy, requireIssued, reviewScope));
  if (reviewScope !== undefined) {
    if (!managed || typeof reviewScope !== "string" || !reviewScope) throw new Error("invalid_access");
    cues.push("--review-scope=" + reviewScope);
  }
  if (autoFile) cues.push("--auto-file");
  if (writerRole !== undefined) {
    if (!write || typeof writerRole !== "string" || !writerRole.trim() || writerRole.length > 48)
      throw new Error("invalid_access");
    cues.push("--writer-role=" + writerRole);
  }
  const id = bound?.id;
  if (managed) {
    if (publications.length || journal !== id ||
        ![account, subject].every(v => typeof v === "string" && /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/.test(v)))
      throw new Error("invalid_access");
    publications.push("--account", account, "--subject", subject);
  }
  const fibers = [];
  let closed = false, shutdown;
  /** 功能名：核对当前会话调用资格。适用条件：接入和每次请求的前后。
   * 子功能：比对原对象、编号、注册项与宿主同步授权。不适用条件：关闭后拒绝全部调用，不接受同名替代。 */
  function check(session, operation) {
    if (closed || !id || session !== bound || bound.id !== id ||
        sessions.get(id) !== bound || authorize(bound, operation) !== true) {
      throw new Error("session_denied");
    }
  }
  /** 功能名：逐项释放连接占用的部件。适用条件：启动中止或会话结束。
   * 子功能：立即停用调用，逆序等待每个部件结束，重复关闭共用一次结果。
   * 不适用条件：单项失败仍继续回收，最后汇总错误，不撤销已完成的写入。 */
  function close() {
    closed = true;
    shutdown ??= Promise.resolve().then(async () => {
      const errors = [];
      while (fibers.length) {
        try {
          const result = fibers.pop().dispose();
          if (result !== shutdown) await result;
        } catch (error) { errors.push(error); }
      }
      if (errors.length) throw new AggregateError(errors, "dispose");
    });
    return shutdown;
  }
  check(bound, "connect");
  const inner = new Context();
  try {
    for (const plugin of [Session, ...beforePrompt, Prompt, Tools, Native]) {
      const fiber = inner.plugin(plugin);
      fibers.push(fiber);
      await fiber;
    }
    const connection = inner.plugin(Mcp, {
      transport: "stdio", serverName: "lingshu", command: python,
      args: ["-I", "-B", "-m", "lingshu.dsh_mcp", "--home", home,
             "--session", journal ?? id, ...publications, ...cues, ...(write === true ? [records ? "--record-write" : "--write"] : [])],
      startupTimeoutMs: 15000, toolCallTimeoutMs: 10000,
      closeTimeoutMs: 4000, failOnStartupError: true,
    });
    fibers.push(connection);
    await connection;
    check(bound, "connect");
    let serial = 0;
    return {
      close,
      /** 功能名：在绑定会话中调用一次工具。适用条件：操作符合连接模式且宿主仍授权。
       * 子功能：核对调用现场，等待执行结束，复核会话及受管授权版本后再交付。
       * 不适用条件：失败不降级到其他会话，受管授权摘要不进入返回正文。 */
      async call(session, operation, args) {
        const review = managed && reviewScope !== undefined && operation === "review";
        const translated = legacy !== undefined && oldReads.has(operation);
        const allowed = records ? ["read", "get", "next", "history", "recall", "write", "edit", "withdraw"] :
          managed ? ["read", "get", "next", "history"] : ["read", "get", "write"];
        if ((!translated && !review && !allowed.includes(operation)) ||
            (["write", "edit", "withdraw"].includes(operation) && write !== true))
          throw new Error("operation_denied");
        const request = JSON.stringify(args);
        check(session, operation);
        const batch = await inner.tools.execute({
          session, sessionId: id, signal: AbortSignal.timeout(12000),
          calls: [{ type: "tool-call", id: "ls" + (++serial),
                    name: "mcp__lingshu__" + (translated ? operation : "memory_" + operation), arguments: request }],
        });
        check(session, operation);
        const result = batch.results[0].result;
        if (result.isError) throw new Error("memory_unavailable");
        const payload = JSON.parse(result.value.content[0].text);
        if (records && (payload.format !== "lingshu-records/1" || payload.use !== "reference_only" ||
            (operation === "recall" && (payload.mode !== "reviewed_only" || !Array.isArray(payload.hits) ||
              payload.hits.some(item => item.verification !== "verified" || item.use !== "reviewed")))))
          throw new Error("memory_unavailable");
        if (legacy && (payload.format !== "lingshu-transfer-read/1" || payload.use !== "reference_only"))
          throw new Error("memory_unavailable");
        if (managed) {
          if (payload.access_stamp !== revision(home, requireIssued)) throw new Error("memory_unavailable");
          delete payload.access_stamp;
        }
        return payload;
      },
    };
  } catch (error) {
    try { await close(); }
    catch (cleanup) { throw new AggregateError([error, cleanup], "connect"); }
    throw error;
  }
}

/** 功能名：识别本次直接输入。适用条件：DSH 原生收件箱和准入消息。
 * 子功能：跳过运行时通知，保留唯一一条纯文字原话。不适用条件：不猜测混合附件、多条输入或改写后的含义。 */
export function directInput(messages) {
  const human = messages.filter(m => m?.role === "user" && m.source?.kind === "user");
  if (human.length !== 1) return;
  const { id, content } = human[0];
  if (typeof id !== "string" || !id || !Array.isArray(content) || !content.length) return;
  let query = "";
  for (const block of content) {
    if (block?.type !== "text" || typeof block.text !== "string" ||
        query.length + block.text.length > 6400) return;
    query += block.text;
  }
  if (query.trim() && [...query].length <= 3200) return { id, query };
}

/** 功能名：从宿主确认回执组装查找请求。适用条件：同一会话、同一事项，按事件顺序提供。
 * 子功能：只发送本次问题和原件引用，不重传历史正文。不适用条件：不按文字猜编号，不自行截短或跳过失配回执。 */
function turnRequest(grant, input) {
  const { matter, mode = "associate", recent = 0, history } = grant.turnReview;
  const rows = history === undefined ? [] : history();
  if (!Array.isArray(rows) || rows.length > 512) throw new Error("invalid_history");
  let last = -1;
  const originals = rows.map(({ session, event, ref }) => {
    if (session !== grant.session || event.type !== "user/message" ||
        !Number.isSafeInteger(event.seq) || event.seq <= last || !session.isOwnSeq(event.seq) ||
        event.data.role !== "user" || event.data.source?.kind !== "user" ||
        typeof event.data.id !== "string" || !event.data.id || event.data.id === input.id)
      throw new Error("invalid_history");
    last = event.seq;
    return ref;
  });
  return { matter, mode, recent, originals, query: input.query };
}

/**
 * 功能名：由 DSH 原生执行现场选择私有连接。
 * 适用条件：可信宿主同步返回冻结的授权对象，换账户、换权限、恢复均换对象。
 * 子功能：延迟连接，同一智能体复用。原生工具和宿主附加注册共用一次装配，失败或卸载时逆序回收。
 * 不适用条件：不从工具参数、标题、快照或最近使用的会话推断身份。
 */
export function attach(ctx, modules, { python, resolve, write = false, limit = 8, managed = false,
                                       indexed = false, autoFile = false, onReview, requireIssued = false, legacy, records = false },
                       install) {
  if (typeof requireIssued !== "boolean" || (requireIssued && !managed)) throw new Error("invalid_access");
  if (onReview !== undefined && (!managed || typeof onReview !== "function")) throw new Error("invalid_access");
  legacyArgs(legacy, requireIssued, onReview);
  if (legacy && toolDefinitions(ctx.tools).some(
    tool => /(?:^|__)(?:cg|stg|mdcg_.+|lingshu_.+)$/.test(tool.name)))
    throw new Error("legacy_conflict");
  indexed = useIndex(write, managed, indexed, autoFile, records, requireIssued, legacy, onReview);
  if (!Number.isSafeInteger(limit) || limit < 1) throw new Error("invalid_limit");
  const active = new Map();
  const retired = new WeakSet();
  const closing = new Set();
  const off = [];
  let stopped = false, shutdown;

  /** 功能名：断开通道。适用条件：已有登记。子功能：先移除再等启动结束。不适用条件：不撤销已提交的写入。 */
  function disconnect(agent, retire = true) {
    const entry = active.get(agent);
    if (!entry) return Promise.resolve();
    active.delete(agent);
    if (retire) retired.add(entry.grant);
    const done = entry.ready.then(link => link.close(), () => {});
    closing.add(done);
    done.then(() => closing.delete(done), () => {
      closing.delete(done);
      ctx.logger.warn("lingshu: close failed");
    });
    return done;
  }

  /** 功能名：撤权。适用条件：可信宿主注销。子功能：同时作废尚未首用的授权。不适用条件：不能阻止宿主重新发证。 */
  function revoke(agent) {
    const done = disconnect(agent);
    const grant = resolve(agent);
    if (grant && typeof grant === "object") retired.add(grant);
    return done;
  }

  /** 功能名：确认本次分派仍可使用授权。适用条件：宿主已核实会话与账户归属。
   * 子功能：核对冻结对象、写入标记、登记会话和日记编号，受管通道只读。
   * 不适用条件：不验证账户凭据，旧对象注销后不因会话同名自动恢复。 */
  function valid(agent, grant) {
    return !stopped && grant && typeof grant === "object" &&
      Object.isFrozen(grant) && !retired.has(grant) &&
      (grant.write === undefined || typeof grant.write === "boolean") &&
      grant.session && agent?.session === grant.session &&
      ctx.sessions.get(grant.session.id) === grant.session &&
      typeof grant.home === "string" && typeof grant.journal === "string" &&
      (records ? typeof grant.recordScope === "string" && !!grant.recordScope &&
        grant.reviewScope === undefined && grant.writerRole === undefined : grant.recordScope === undefined) &&
      (!managed || (grant.journal === grant.session.id && (records || grant.write !== true) &&
        typeof grant.account === "string" && typeof grant.subject === "string")) &&
      /^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/.test(grant.journal);
  }

  /** 功能名：选择通道。适用条件：原生工具现场。子功能：共享启动任务，重验交付。不适用条件：没有身份时禁止猜测。 */
  async function run(exec, operation, args) {
    const agent = exec.agent;
    if (stopped || !agent || exec.signal?.aborted) throw new Error("session_denied");
    let grant;
    try {
      grant = resolve(agent);
    } catch {
      void disconnect(agent);
      throw new Error("session_denied");
    }
    let entry = active.get(agent);
    if (entry && (entry.grant !== grant || !valid(agent, grant))) {
      void disconnect(agent);
      entry = undefined;
    }
    if (!valid(agent, grant) || (exec.expectedGrant && exec.expectedGrant !== grant) ||
        (["write", "edit", "withdraw"].includes(operation) && (!write || grant.write !== true)))
      throw new Error("session_denied");
    if (!entry && grant.personal && active.size + closing.size >= limit) {
      // 只回收个人模板的空闲进程。授权仍绑定原对象，翻页位置随原进程失效。
      const idle = [...active].find(([, other]) => other.grant.personal && !other.busy);
      if (idle) {
        await disconnect(idle[0], false);
        if (exec.signal?.aborted || !valid(agent, grant) || resolve(agent) !== grant)
          throw new Error("session_denied");
        entry = active.get(agent);
        if (entry && entry.grant !== grant) throw new Error("session_denied");
      }
    }
    if (!entry) {
      if (active.size + closing.size >= limit) throw new Error("session_capacity");
      entry = { grant, busy: 0 };
      active.set(agent, entry);
      entry.ready = connect(modules, {
        sessions: ctx.sessions, bound: grant.session, python, home: grant.home,
        managed, requireIssued, legacy, account: grant.account, subject: grant.subject,
        records, recordScope: grant.recordScope, personal: grant.personal,
        reviewScope: managed ? grant.reviewScope : undefined,
        indexed, autoFile: autoFile && grant.write === true,
        writerRole: write && grant.write === true ? grant.writerRole : undefined,
        journal: grant.journal, write: write === true && grant.write === true,
        scopeHome: grant.scopeHome, domain: grant.domain, readScopes: grant.readScopes,
        authorize: () => active.get(agent) === entry &&
          valid(agent, grant) && resolve(agent) === grant,
      });
    }
    entry.busy++;
    try {
      const link = await entry.ready;
      if (exec.signal?.aborted) throw new Error("cancelled");
      const stamp = managed && revision(grant.home, requireIssued);
      const result = await link.call(grant.session, operation, args);
      if (exec.signal?.aborted || active.get(agent) !== entry ||
          !valid(agent, grant) || resolve(agent) !== grant) throw new Error("session_denied");
      if (managed && stamp !== revision(grant.home, requireIssued)) throw new Error("memory_unavailable");
      return result;
    } catch (error) {
      if (active.get(agent) === entry && error?.message !== "memory_unavailable" &&
          error?.message !== "cancelled") void disconnect(agent, error?.message === "session_denied");
      throw error;
    } finally {
      entry.busy--;
      // 保持最近使用顺序，不移除已替换的同名现场。
      if (grant.personal && active.get(agent) === entry) {
        active.delete(agent);
        active.set(agent, entry);
      }
    }
  }

  const lastInput = new WeakMap();
  /** 功能名：随 DSH 新输入自动联想。适用条件：受管宿主显式订阅，冻结授权配置了事项和库。
   * 子功能：等下游准入，沿用已有复核通道，仅向宿主交付本轮结果。不适用条件：不改变步骤、不注入模型、不重试旧消息。 */
  async function preStep({ agent, messages, turn, step, signal }, next) {
    let grant, input;
    try {
      if (!signal.aborted) input = directInput(messages);
      if (input) grant = resolve(agent);
    } catch { /* 缺少宿主现场时仍让 DSH 正常运行。 */ }
    const decision = await next();
    try {
      if (!input || decision.kind !== "enter" || signal.aborted || !valid(agent, grant) ||
          !grant.reviewScope || !grant.turnReview || resolve(agent) !== grant) return decision;
      const admitted = directInput(decision.messages);
      if (admitted?.id !== input.id || admitted.query !== input.query ||
          lastInput.get(agent) === input.id) return decision;
      lastInput.set(agent, input.id);
      const request = turnRequest(grant, input);
      const result = await run({ agent, signal, expectedGrant: grant }, "review", request);
      if (!signal.aborted && lastInput.get(agent) === input.id && valid(agent, grant) &&
          resolve(agent) === grant) {
        await onReview({ agent, turn, step, messageId: input.id, result });
      }
    } catch {
      ctx.logger.warn("lingshu: turn review unavailable");
    }
    return decision;
  }

  /** 功能名：停止分派并完整注销本次接入。
   * 适用条件：宿主卸载、主动关闭或注册中途失败。
   * 子功能：先禁止新调用，收回已开及正在关闭的连接，逆序注销全部工具和监听，再汇总失败项。
   * 不适用条件：不删除账本，不替外部部件重试释放，重复关闭等待同一结果。 */
  function close() {
    if (shutdown) return shutdown;
    stopped = true;
    for (const agent of active.keys()) void disconnect(agent);
    const tasks = [...closing];
    // 注册器可能同步调用其他清理钩子，重入时也要看到同一个收尾任务。
    shutdown = Promise.resolve().then(() => Promise.allSettled(tasks)).then(results => {
      const errors = results.filter(r => r.status === "rejected").map(r => r.reason);
      if (errors.length) throw new AggregateError(errors, "dispose");
    });
    for (const dispose of off.reverse()) {
      try {
        const result = dispose();
        if (result !== shutdown) tasks.push(result);
      } catch (error) { tasks.push(Promise.reject(error)); }
    }
    return shutdown;
  }

  const specs = records ? [
    ["read", ["query"], "按原文查找，未验证只作线索，片段按号续查。用途精确匹配。日期含首尾，known 为本版记入日（UTC），occurred 为明确发生日。"],
    ["get", ["id"], "按号查原文，可给 version 查历史，旧版只供回看。"],
    ["history", ["id"], "按号查看受管版本及审阅依据。"],
    ["next", ["cursor"], "按当前授权续读。"],
  ] : [
    ["read", ["query"], indexed ? "按原文、功能名、用途、记录角色和别名找候选。以原文核对。" : "按原文片段查私有日记和授权发布库，按 scope 区分来源。命中仅供核对。"],
    ["get", ["id"], "按编号读取当前授权可读原文。"],
  ];
  if (managed && !records) specs.push(
    ["next", ["cursor"], "按当前授权续读，不沿用过期授权。"],
    ["history", ["query", "valid_at", "known_by"], "查过去与当前均可读的相同记录。"],
  );
  if (legacy) specs.push(
    ["cg", ["op"], "仅 op=read。query 与 node_id 二选一，限本次迁移，只读 1.0 转述。"],
    ["mdcg_search", ["query"], "按词查本次迁移转述，返回 1.0 回执。"],
    ["mdcg_recall", ["query"], "按词找迁移候选，不沿用旧预算。"],
    ["mdcg_get", ["node_id"], "按旧号读取本次迁移转述，返回 1.0 引用。"],
  );
  if (write && records) specs.push(
    ["write", ["token", "part", "title", "content"], "在宿主绑定范围新增一条未验证记录。"],
    ["edit", ["token", "id", "expected", "title", "content"], "订正指定版本，改后回到未验证。"],
    ["withdraw", ["token", "id", "expected"], "撤回指定版本及其历史的读取资格。"],
  );
  if (write && !records) specs.push(["write", ["token", "content"], "保存工具陈述，可附 recall 的功能名、用途和别名。重试沿用令牌、原文和编目。"]);
  try {
    if (onReview) off.push(ctx.on("agent/pre-step", preStep, { prepend: true }));
    off.push(ctx.on("session/disposed", session => {
      for (const [agent, entry] of active)
        if (entry.grant.session === session) void disconnect(agent);
    }));
    for (const [operation, fields, description] of specs) {
      off.push(ctx.tools.register({
        name: oldReads.has(operation) ? operation : "lingshu_" + operation, description,
        parameters: {
          type: "object", required: fields, additionalProperties: false,
          properties: {
            ...Object.fromEntries(fields.map(k => [k, { type: "string" }])),
            ...(operation === "cg" ? { op: { type: "string", enum: ["read"] },
              query: { type: "string" }, node_id: { type: "string" } } : {}),
            ...(records && operation === "get" ? { version: { type: "string" } } : {}),
            ...(records && ["read", "write"].includes(operation) ?
              { part: { type: "string", enum: ["library", "diary", "contacts"] } } : {}),
            ...(records && operation === "read" ? {
              since: { type: "string", format: "date" },
              through: { type: "string", format: "date" },
              date_by: { type: "string", enum: ["known", "occurred"] },
              observation_position: { type: "string", maxLength: 128 },
              observation_tool: { type: "string", maxLength: 128 },
              observed_on: { type: "string", format: "date" },
              purpose: { type: "string", maxLength: 64 },
            } : {}),
            ...(records && ["write", "edit"].includes(operation) ? {
              purpose: { type: operation === "edit" ? ["string", "null"] : "string", maxLength: 64 },
              occurred_on: { type: operation === "edit" ? ["string", "null"] : "string", format: "date" },
            } : {}),
          ...(!records && operation === "write" ? { recall: {
              type: "object", additionalProperties: false, properties: {
                function_name: { type: "string", maxLength: 64 },
                purposes: { type: "array", maxItems: 16, items: { type: "string", maxLength: 48 } },
                aliases: { type: "array", maxItems: 16, items: { type: "string", minLength: 2, maxLength: 48 } },
              },
            } } : {}),
          },
        },
        output: {
          schema: { type: "object" },
          render: (_, value) => [{ type: "text", text: JSON.stringify(value) }],
        },
        /** 功能名：接收宿主工具请求。适用条件：工具已登记，调用上下文包含当前智能体。
         * 子功能：按登记时的操作名分派并统一报告失败。不适用条件：不把内部异常细节作为模型输入。 */
        async execute(args, exec) {
          try {
            return await run(exec, operation, args);
          } catch {
            throw new Error("memory_unavailable");
          }
        },
      }));
    }
    // 工具、附加命令和监听全部就绪后才登记宿主卸载钩子。失败也使用同一份注销清单。
    if (install) install(dispose => {
      if (typeof dispose !== "function") throw new Error("invalid_disposer");
      off.push(dispose);
    });
    // 主动关闭时也撤掉卸载钩子。注销会同步进入回调，不能让收尾任务等待自身。
    const detach = ctx.effect(() => () => { if (!shutdown) return close(); }, "lingshu.dispatch");
    if (typeof detach === "function") off.push(detach);
    if (!managed) return { revoke, close };
    return {
      revoke, close,
      /** 功能名：自动召回。适用条件：宿主已有话题。子功能：复用实时读取。不适用条件：不直接采信。 */
      recall: (agent, query) => run({ agent }, records ? "recall" : "read", { query }),
      /** 功能名：宿主复核。适用条件：冻结授权已绑定 reviewScope。
       * 子功能：只允许宿主指定已确认的用户原件和现场轮数。不适用条件：不注册到模型工具表，不自动注入回答。 */
      review: (agent, request) => run({ agent }, "review", request),
      /** 功能名：预加载。适用条件：绑定同一授权对象。子功能：预热连接，交付时重新读取。不适用条件：不缓存正文。 */
      async preload(agent, query) {
        const grant = resolve(agent);
        await run({ agent }, records ? "recall" : "read", { query });
        return () => {
          if (resolve(agent) !== grant) throw new Error("session_denied");
          return run({ agent }, records ? "recall" : "read", { query });
        };
      },
    };
  } catch (error) {
    void close().catch(() => ctx.logger.warn("lingshu: close failed"));
    throw error;
  }
}

/** 功能名：按可见范围取得宿主工具表。适用条件：DSH 0.2 的 definitions 或 0.3 的 getAll。
 * 子功能：同时供装载和会话内冲突检测，接口缺失时拒绝继续。
 * 不适用条件：绕过宿主注册表、假设查不到的工具列表为空。 */
export function toolDefinitions(tools, agent) {
  const list = tools?.getAll ?? tools?.definitions;
  if (typeof list !== "function") throw new Error("legacy_conflict");
  const result = list.call(tools, agent);
  if (!Array.isArray(result)) throw new Error("legacy_conflict");
  return result;
}
