import { isAbsolute } from "node:path";
import { coreHelp, run } from "./bridge.mjs";

export const name = "lingshu-host";
export const inject = ["sessions", "agents", "tools", "commands", "approval"];

/** 功能名：加载已核对的 DSH 审批入口。适用条件：新版独立绑定及可信宿主配置。
 * 子功能：拒绝旧配置，核对安装文件，在原生模块中复查授权并等待会话审批。
 * 不适用条件：从旧库路径、提示词或会话消息推断身份。 */
export async function apply(ctx, config = {}) {
  if (config && !Object.keys(config).length && Object.getPrototypeOf(config) === Object.prototype)
    return (await import("./portable.mjs")).activate(ctx);
  const keys = ["bindingFile", "bindingSha256", "dshRoot", "python", "write"];
  if (!config || Object.keys(config).length !== keys.length || !keys.every(k => Object.hasOwn(config, k)))
    throw new Error("invalid_config");
  const fixed = Object.freeze({ ...config });
  if (![fixed.dshRoot, fixed.bindingFile].every(v => typeof v === "string" && isAbsolute(v)) ||
      typeof fixed.write !== "boolean" || typeof fixed.bindingSha256 !== "string" ||
      !/^[a-f0-9]{64}$/.test(fixed.bindingSha256)) throw new Error("invalid_config");
  let entry, python;
  try {
    ({ entry, python } = await run(fixed.python, "locate", fixed.dshRoot));
    if (typeof python !== "string" || !isAbsolute(python) || typeof entry !== "string" || !entry.startsWith("file:")) throw new Error("core_mismatch");
  } catch (error) {
    if (error.message !== "core_mismatch") throw error;
    throw Object.assign(new Error(coreHelp), { code: "core_mismatch" });
  }
  return (await import(entry)).apply(ctx, Object.freeze({ ...fixed, python }));
}
