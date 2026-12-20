/**
 * 功能名：为一份已注册的 DSH 会话开设私有工作台通道。
 * 适用条件：可信宿主提供 DSH 模块、独立账户目录、真实会话对象及同步授权函数。
 * 子功能：私有执行器、逐次核对会话及授权、交付前复查、断开时释放插件。
 * 不适用条件：不向全局工具表注册，不接受模型提供的身份，不撤销已经提交的写入。
 */
export async function connect({ Context, Session, Prompt, Tools, Native, Mcp },
                              { sessions, bound, authorize, python, home, write = false }) {
  const id = bound?.id;
  const fibers = [];
  let closed = false;
  function check(session, operation) {
    if (closed || !id || session !== bound || bound.id !== id ||
        sessions.get(id) !== bound || authorize(bound, operation) !== true) {
      throw new Error("session_denied");
    }
  }
  async function close() {
    closed = true;
    const errors = [];
    while (fibers.length) {
      try { await fibers.pop().dispose(); } catch (error) { errors.push(error); }
    }
    if (errors.length) throw new AggregateError(errors, "dispose");
  }
  check(bound, "connect");
  const inner = new Context();
  try {
    for (const plugin of [Session, Prompt, Tools, Native]) {
      const fiber = inner.plugin(plugin);
      fibers.push(fiber);
      await fiber;
    }
    const connection = inner.plugin(Mcp, {
      transport: "stdio", serverName: "lingshu", command: python,
      args: ["-I", "-B", "-m", "lingshu.dsh_mcp", "--home", home,
             "--session", id, ...(write === true ? ["--write"] : [])],
      startupTimeoutMs: 15000, toolCallTimeoutMs: 10000,
      closeTimeoutMs: 4000, failOnStartupError: true,
    });
    fibers.push(connection);
    await connection;
    check(bound, "connect");
    let serial = 0;
    return {
      close,
      async call(session, operation, args) {
        if (!["read", "get", "write"].includes(operation) ||
            (operation === "write" && write !== true)) throw new Error("operation_denied");
        const request = JSON.stringify(args);
        check(session, operation);
        const batch = await inner.tools.execute({
          session, sessionId: id, signal: AbortSignal.timeout(12000),
          calls: [{ type: "tool-call", id: "ls" + (++serial),
                    name: "mcp__lingshu__memory_" + operation, arguments: request }],
        });
        check(session, operation);
        const result = batch.results[0].result;
        if (result.isError) throw new Error("memory_unavailable");
        return JSON.parse(result.value.content[0].text);
      },
    };
  } catch (error) {
    await close();
    throw error;
  }
}
