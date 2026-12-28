import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { readFile, realpath } from "node:fs/promises";
import { createRequire } from "node:module";
import { delimiter, dirname, isAbsolute, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

import manifest from "./package.json" with { type: "json" };

export const version = manifest.version;
export const wheel = fileURLToPath(new URL(`./lingshu_memory-${version}-py3-none-any.whl`, import.meta.url));
const helper = fileURLToPath(new URL("./runtime.py", import.meta.url));
const digest = "__WHEEL_SHA256__";
export const coreHelp = "core_mismatch · DSH 兼容插件与它使用的灵枢核心不匹配。仅更新插件不会同步 Python 核心。" +
  "请保留旧环境，按兼容插件说明核对随包核心和依赖，再运行 dsh-memory check。" +
  "新用户请在灵枢工作台点击「连接 DSH」，无需安装兼容插件。";

/** 功能名：核对随包核心。适用条件：安装前或核对环境时。
 * 子功能：锁定已复验的 wheel 字节。不适用条件：代替发行者认证。 */
export async function checkedWheel() {
  if (createHash("sha256").update(await readFile(wheel)).digest("hex") !== digest)
    throw new Error("wheel_mismatch");
  return wheel;
}

/** 功能名：检测同名安装抢先解析。适用条件：本机 DSH 先查宿主、再查 profile。
 * 子功能：按宿主搜索顺序核对首份包清单的位置，禁止安装到另一份同名包背后。
 * 不适用条件：替换或移除旧安装，阻止尚未加载本插件的旧宿主。 */
async function checkResolution(root) {
  const pkg = "@furongjun1999/dsh-memory";
  const lookup = createRequire(join(root, "package.json"));
  const current = await realpath(new URL("./package.json", import.meta.url));
  for (const place of lookup.resolve.paths(pkg) ?? []) {
    let resolved;
    try { resolved = await realpath(join(place, pkg, "package.json")); }
    catch (error) {
      if (error.code === "ENOENT" || error.code === "ENOTDIR") continue;
      throw new Error("package_conflict");
    }
    if (resolved !== current) throw new Error("package_conflict");
    break;
  }
}

/** 功能名：运行隔离检查。适用条件：持有人指定的可信 Python 虚拟环境。
 * 子功能：仅执行固定脚本，不经 shell，不回显子进程中的本地标识。不适用条件：接收模型给出的运行命令。 */
export async function run(python, mode, ...args) {
  if (typeof python !== "string" || !isAbsolute(python) ||
      (process.platform === "win32" && !python.toLowerCase().endsWith(".exe")))
    throw new Error("invalid_python");
  await checkResolution(args[0]);
  await checkedWheel();
  try {
    // 同一进程树使用启动本入口的 Node，避免在多版本机器上退回系统默认版。
    const env = { ...process.env };
    const key = Object.keys(env).find(k => k.toUpperCase() === "PATH") ?? "PATH";
    env[key] = [dirname(process.execPath), env[key]].filter(Boolean).join(delimiter);
    const { stdout } = await promisify(execFile)(python,
      ["-I", "-B", "-X", "utf8", helper, mode, ...args],
      { env, shell: false, windowsHide: true, timeout: mode === "check" ? 145000 : 20000, maxBuffer: 65536 });
    return JSON.parse(stdout);
  } catch (error) {
    if (error.code === 3) throw new Error("core_mismatch");
    if (error.code === 4) throw new Error("binding_rejected");
    throw new Error("environment_check_failed");
  }
}
