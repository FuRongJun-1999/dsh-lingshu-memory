// 灵枢七工具的 DSH 适配。MCP 服务不依赖 DSH。依赖从宿主入口解析，绝不从聊天工作区加载。
import { createHash } from "node:crypto"
import { createRequire } from "node:module"
import { isAbsolute } from "node:path"
import { pathToFileURL } from "node:url"

export const inject = ["tools"]
export const name = "lingshu-chat"
const methods = new Set(["memory_status", "identity", "recall", "remember", "update_memory", "reflect", "forget"])
const injected = /^<(?:system-reminder|user-reminder|system|reminder|environment_context|local-command-stdout|command-name|user_instructions|developer_instructions|tool-reminder|system_prompt)(?:\s[^>]*|\/?)>/i

/** 功能名：计算会话核对摘要。适用条件：已选定固定次序的原始字段。
 * 子功能：按 UTF-8 编码区分字段边界。不适用条件：不充当认证、签名或允许跨会话使用的凭据。
 */
function digest(fields) {
  return createHash("sha256").update(JSON.stringify(fields)).digest("hex")
}

/** 功能名：识别第一条真实输入。适用条件：DSH 的原生顺序事件。
 * 子功能：沿用 s5 的文本块、来源、转发和注入排除规则。不适用条件：不猜测无文本事件的含义。
 */
export function firstText(event) {
  if (event?.type !== "user/message") return
  const {source, content} = event.data ?? {}
  if (source != null && (typeof source !== "object" || Array.isArray(source)
      || (source.kind ?? "user") !== "user" || source.form === "relay")) return
  const text = Array.isArray(content)
    ? content.filter(b => b?.type === "text" && typeof b.text === "string" && b.text).map(b => b.text).join("\n")
    : content
  if (typeof text === "string" && text.trim() && !injected.test(text.trimStart())) return text
}

/** 功能名：从会话头和前缀恢复绑定。适用条件：执行上下文提供宿主持久化标识和完整的自有事件起点。
 * 子功能：校验初始身份、工作区、创建时间与首句，排除分叉继承段。首轮只读联想可用本次准入、尚未落盘的首句。
 * 不适用条件：不读取用户文件、不保留路径和首句，不从当前标题或中途消息补造缺失前缀。
 */
export function sessionProof(session, admitted, handoff) {
  const header = session?.header
  const id = session?.id
  if (!header || typeof id !== "string" || !id.trim() || id === "*"
      || (header.id !== id && header.id !== "session-" + id)
      || !Number.isSafeInteger(header.createdAt) || header.createdAt < 1e12
      || typeof header.cwd !== "string" || !header.cwd.trim()) return
  const start = session.inheritedEventCount ?? 0
  if (!Number.isSafeInteger(start) || start < 0 || (header.parentSession && !("inheritedEventCount" in session))) return
  const unit = header.agentPreset ?? "agent"
  if (typeof unit !== "string" || !unit.trim()) return
  const key = digest(["dsh", header.id])
  const workspace = header.cwd.replace(/[^A-Za-z0-9]+/g, "_").replace(/^_|_$/g, "") || header.cwd
  const fields = ["dsh", unit.trim().toLowerCase(), workspace, Math.floor(header.createdAt / 1000)]
  const base = digest([key, header.cwd, header.createdAt, fields, start])
  const events = session.snapshotEvents?.() ?? session.ownEvents?.()
  if (!Array.isArray(events)) return
  let seq = start
  for (const row of events) {
    if (row?.seq < start) continue
    if (row?.seq !== seq++) return
    const text = firstText(row)
    if (text === undefined) continue
    const first = [...text].slice(0, 1024).join("")
    return Object.freeze({key, anchor:digest([base, ...fields, first])})
  }
  if (typeof admitted !== "string" || !admitted.trim()) return
  // 新聊天首句还没有正式事件。临时摘要只能查共同原件，绝不能匹配既有身份。
  // 只允许把短职责分类交给以后真正落盘且首句一致的请求。联想仍使用临时摘要。
  if (handoff) handoff.anchor = digest([base, ...fields, [...admitted].slice(0,1024).join("")])
  return Object.freeze({key, anchor:digest(["initial", base, ...fields, admitted])})
}

/** 功能名：提取本轮唯一一条真实用户输入。适用条件：宿主新提交且在准入后仍保留的原话。
 * 子功能：排除工具结果、转发、注入段和混合附件，整句限长。不适用条件：不拼历史、不把续步当成新消息。 */
export function cueOf(messages) {
  if (!Array.isArray(messages)) return
  const user = messages.filter(m => m?.role === "user" && m.source?.kind === "user")
  if (user.length !== 1) return
  const m = user[0]
  if (typeof m.id !== "string" || !m.id || !Array.isArray(m.content) || m.content.length > 32
      || !m.content.every(b => b?.type === "text" && typeof b.text === "string"
          && b.text.length <= 6400 && !injected.test(b.text.trimStart()))) return
  const cue = firstText({type:"user/message", data:m})
  if (cue && [...cue].length <= 3200) return {id:m.id, cue}
}

/** 功能名：接入已安装的 DSH。适用条件：工作台产生的同机标准流服务。
 * 子功能：复用宿主 SDK、进程环境清理、工具转换和提示注册，转发每次真实调用的会话来源。
 * 不适用条件：不替其他服务注册工具，不改写 DSH 文件，不从模型参数取得聊天标识。
 */
export async function apply(ctx, config) {
  if (!isAbsolute(process.argv[1]) || !isAbsolute(config.command)
      || config.serverName !== "lingshu" || config.transport !== "stdio") throw new Error("请从灵枢工作台修复 DSH 连接")
  const load = createRequire(process.argv[1])
  const {Client} = load("@modelcontextprotocol/client")
  const {StdioClientTransport} = load("@modelcontextprotocol/client/stdio")
  const {createMcpToolDefinition} = await import(pathToFileURL(load.resolve("@deepseek-ai/dsh-mcp-client")))
  let createUserMessage
  try {
    const llm = await import(pathToFileURL(load.resolve("@deepseek-ai/dsh-llm")))
    createUserMessage = llm.createUserMessage
  } catch {
    // 旧宿主不能附加独立消息时保留七工具。
  }
  const {scrubbedParentEnv} = await import(pathToFileURL(load.resolve("@deepseek-ai/dsh-subprocess")))
  let closed = false
  let active, opening
  let instructions = ""
  let pending
  /** 功能名：建立一次标准连接。适用条件：宿主刚启动或上次连接已关闭。
   * 子功能：完整核对七个工具后再交付，关闭后清空旧提示。不适用条件：不重放未确定结果的写调用。
   */
  async function start() {
    const client = new Client({name:"lingshu-dsh", version:"1.1.3"})
    pending = client
    client.onclose = () => {
      if (active?.client === client) {
        active = undefined
        instructions = ""
      }
    }
    try {
      const transport = new StdioClientTransport({
        command: config.command, args: config.args, stderr:"ignore", env:scrubbedParentEnv(),
      })
      await client.connect(transport, {timeout:15000})
      const {tools} = await client.listTools()
      if (closed || tools.length !== methods.size || tools.some(t => !methods.has(t.name))
          || new Set(tools.map(t => t.name)).size !== methods.size) throw new Error("请从灵枢工作台重新连接")
      instructions = client.getInstructions() ?? ""
      active = {client, tools}
      return active
    } catch (error) {
      await client.close().catch(() => {})
      throw error
    } finally {
      pending = undefined
    }
  }
  /** 功能名：共用同一连接。适用条件：宿主存活且已加载该插件。
   * 子功能：等待进行中的握手，下一次调用自动尝试恢复。不适用条件：宿主已要求关闭时禁止重启。
   */
  async function connect() {
    if (closed) throw new Error("灵枢已断开")
    if (active) return active
    opening ??= start().finally(() => { opening = undefined })
    return opening
  }
  ctx.effect(() => async () => {
    closed = true
    instructions = ""
    await (active?.client ?? pending)?.close()
  }, "lingshu.close")
  const {tools} = await connect()
  const ready = new WeakMap()
  const sent = new WeakMap()
  // 每轮组装时再查本实例。中断、暂停或断开绝不回放上一次缓存。
  ctx.on("system-prompt/assemble", async (assembly, context, next) => {
    const agent = context?.agent
    if (agent) ready.delete(agent)
    const result = await next()
    if (!result.sections.some(s => s.name === "mcp:lingshu")) return result
    let text = ""
    const old = new Map()
    for (const section of result.sections) {
      if (section.name.startsWith("soul:") && section.text) {
        old.set(section,createHash("sha256").update(section.name+"\0"+section.text).digest("hex"))
      }
    }
    let omit = false
    try {
      const {client} = await connect()
      if (client.getServerCapabilities()?.resources) {
        const uri = "lingshu://instance/context"
        const souls = [...old.values()].sort()
        const header = context?.agent?.session?.header
        const chat = header?.id ? digest(["dsh",header.id]) : undefined
        const reply = await client.readResource({uri,_meta:{"lingshu/souls":souls,"lingshu/created":header?.createdAt,"lingshu/chat":chat}}, {timeout:5000,cacheMode:"bypass"})
        const item = reply.contents[0]
        if (reply.contents.length === 1 && item?.uri === uri && typeof item.text === "string") {
          const allowed = item._meta?.["lingshu/omit"]
          omit = souls.length>0 && Array.isArray(allowed) && JSON.stringify(allowed)===JSON.stringify(souls)
          text = !souls.length || omit ? item.text : "此助手有其他人格来源，灵枢已暂停。请持有人打开人格管理。"
          if (agent && context.signal && typeof createUserMessage === "function"
              && (!souls.length || omit) && item._meta?.["lingshu/associate"] === true) {
            ready.set(agent, {client, signal:context.signal, session:agent.session})
          }
        }
      } else {
        text = old.size ? "此助手有其他人格来源，灵枢已暂停。请持有人打开人格管理。" : client.getInstructions() ?? ""
      }
    } catch {
      text = "灵枢说明暂不可用，不要沿用旧版。请重新连接。"
    }
    // 只排除持有人已核对且名称和完整正文仍一致的专用灵魂段，原文件和所有其他规则原样保留。
    const visible=omit && !closed ? result.sections.filter(s=>!old.has(s)) : result.sections
    return {...result, sections:visible.map(s => s.name === "mcp:lingshu"
      ? {...s, text:closed ? "" : text, interpolate:false} : s)}
  })
  // 仅把本轮参考放在宿主的独立上下文消息。身份、提示来源和用户原话保持不变。
  ctx.on("agent/pre-step", async ({agent, messages, signal}, next) => {
    const ticket = ready.get(agent)
    ready.delete(agent)
    const before = ticket && cueOf(messages)
    const decision = await next()
    if (!before || decision?.kind !== "enter" || signal !== ticket.signal || signal.aborted || closed
        || ticket.session !== agent.session || active?.client !== ticket.client || sent.get(agent) === before.id) return decision
    try {
      const input = cueOf(decision.messages)
      if (input?.id !== before.id || input.cue !== before.cue) return decision
      const handoff = {}
      const proof = sessionProof(agent.session, input.cue, handoff)
      if (!proof) return decision
      sent.set(agent, input.id)
      const reply = await ticket.client.callTool({
        name:"recall", arguments:{kind:"associate", cue:input.cue},
        _meta:{"lingshu/session":proof, "lingshu/created":agent.session.header.createdAt, "lingshu/automatic":true,
          ...(handoff.anchor ? {"lingshu/scene-anchor":handoff.anchor} : {})},
      }, undefined, {signal, timeout:3000})
      if (reply.isError || reply.content?.length !== 1 || reply.content[0].type !== "text"
          || closed || signal.aborted || ticket.session !== agent.session || active?.client !== ticket.client
          || sent.get(agent) !== input.id) return decision
      const {status, reference, work_context:scene} = JSON.parse(reply.content[0].text)
      const memory = status === "found" && typeof reference === "string" && Buffer.byteLength(reference) <= 2048 ? reference : ""
      const role = typeof scene === "string" && Buffer.byteLength(scene) <= 512 ? scene : ""
      const text = [role, memory].filter(Boolean).join("\n")
      if (!text) return decision
      const note = createUserMessage({
        content:[{type:"text", text}],
        source:{kind:name},
      })
      return {...decision, messages:[...decision.messages, note]}
    } catch {
      return decision
    }
  }, {prepend:true})
  ctx.inject(["systemPrompt"], inner => {
    inner.systemPrompt.section({
      name:"mcp:lingshu", order:inner.systemPrompt.getSectionOrder("MCP_SERVERS"),
      interpolate:false, text:() => instructions, replacement:"此前的灵枢服务说明已停用。",
    })
  })
  for (const tool of tools) {
    ctx.tools.register(createMcpToolDefinition(ctx, {
      name:"mcp__lingshu__" + tool.name, rawName:tool.name,
      description:tool.description, inputSchema:tool.inputSchema,
      /** 功能名：转发一次调用。适用条件：来自 DSH 工具执行器。
       * 子功能：在模型参数之外交付摘要并保留取消信号。不适用条件：识别不足时不代填其他聊天资料。
       */
      async call(args, execution) {
        const proof = sessionProof(execution.agent?.session)
        const {client} = await connect()
        const meta = proof ? {"lingshu/session":proof,"lingshu/created":execution.agent.session.header.createdAt} : {}
        const id = execution.toolCallId ?? execution.callId
        if (proof && typeof id === "string" && id.trim()) meta["lingshu/operation"] = digest([proof.key,id])
        return client.callTool({
          name:tool.name, arguments:args, _meta:meta,
        }, undefined, {signal:execution.signal})
      },
    }))
  }
}
