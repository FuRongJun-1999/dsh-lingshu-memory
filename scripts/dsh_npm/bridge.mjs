import { execFile } from "node:child_process";
import { realpath } from "node:fs/promises";
import { createRequire } from "node:module";
import { delimiter, dirname, isAbsolute, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { promisify } from "node:util";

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

/** 功能名：调用安装目录中的原生入口。适用条件：持有人提供可信程序和宿主绝对路径。
 * 子功能：固定命令与 Node 版本，检查合成试接结果或重新核对绑定。不适用条件：代替持有人授权、解释外部脚本。 */
export async function run(binary, mode, root, binding) {
  if (!["check", "patch"].includes(mode)) throw new Error("invalid_mode");
  if (typeof binary !== "string" || !isAbsolute(binary) ||
      (process.platform === "win32" && !binary.toLowerCase().endsWith(".exe")))
    throw new Error("invalid_binary");
  if (typeof root !== "string" || !isAbsolute(root)) throw new Error("invalid_root");
  if (mode === "patch" ? typeof binding !== "string" || !isAbsolute(binding) : binding !== undefined)
    throw new Error("invalid_binding");
  await checkResolution(root);
  const check = mode === "check";
  try {
    const program = await realpath(binary);
    const env = { ...process.env };
    const key = Object.keys(env).find(k => k.toUpperCase() === "PATH") ?? "PATH";
    env[key] = [dirname(process.execPath), env[key]].filter(Boolean).join(delimiter);
    const args = ["dsh-bridge", check ? "check" : "profile", "--dsh-root", root];
    if (check) args.push("--npm-root", dirname(fileURLToPath(import.meta.url)));
    else args.push("--binding", binding);
    const { stdout } = await promisify(execFile)(program, args,
      { env, shell: false, windowsHide: true, timeout: check ? 145000 : 20000, maxBuffer: 65536 });
    const result = JSON.parse(stdout);
    if (check) {
      if (result.status !== "PASS" || result.synthetic !== true ||
          result.activation !== "BLOCK" || result.host !== "isolated") throw new Error("check");
      return result;
    }
    const { config, name } = result;
    const entry = join(dirname(program), "adapters", "dsh_host.mjs");
    if (config.binary !== program || config.dshRoot !== root || config.bindingFile !== binding ||
        typeof config.write !== "boolean" || typeof config.bindingSha256 !== "string" ||
        !/^[a-f0-9]{64}$/.test(config.bindingSha256) || Object.keys(config).length !== 5 ||
        fileURLToPath(name) !== entry || await realpath(entry) !== entry) throw new Error("binding");
    return { config, entry: pathToFileURL(entry).href };
  } catch {
    throw new Error(check ? "environment_check_failed" : "binding_rejected");
  }
}
