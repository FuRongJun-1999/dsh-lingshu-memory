import { isAbsolute } from "node:path";
import { run } from "./bridge.mjs";

export const name = "lingshu-host";
export const inject = ["sessions", "agents", "tools", "commands", "approval"];

/** 功能名：加载已核对的 DSH 审批入口。适用条件：新版独立绑定及可信宿主配置。
 * 子功能：拒绝旧配置，核对安装文件，在原生模块中复查授权并等待会话审批。
 * 不适用条件：从旧库路径、提示词或会话消息推断身份。 */
export async function apply(ctx, config) {
  const keys = ["bindingFile", "bindingSha256", "dshRoot", "binary", "write"];
  if (!config || Object.keys(config).length !== keys.length || !keys.every(k => Object.hasOwn(config, k)))
    throw new Error("invalid_config");
  const fixed = Object.freeze({ ...config });
  if (![fixed.dshRoot, fixed.bindingFile, fixed.binary].every(v => typeof v === "string" && isAbsolute(v)) ||
      typeof fixed.write !== "boolean" || typeof fixed.bindingSha256 !== "string" ||
      !/^[a-f0-9]{64}$/.test(fixed.bindingSha256)) throw new Error("invalid_config");
  const { entry, config: actual } = await run(fixed.binary, "patch", fixed.dshRoot, fixed.bindingFile);
  if (!keys.every(k => actual[k] === fixed[k])) throw new Error("binding_rejected");
  return (await import(entry)).apply(ctx, fixed);
}
