/** Windows 插件启用后使用同版随包程序，旧绑定独立走原审批入口。 */
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { lstat, mkdir, mkdtemp, readdir, readFile, realpath } from "node:fs/promises";
import { basename, dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { promisify } from "node:util";
import { version } from "./bridge.mjs";

const pins = __PROGRAM_PINS__;
const name = `lingshu-${version}-windows-x64`;
const here = dirname(fileURLToPath(import.meta.url));
const run = promisify(execFile);
const safe = {windowsHide:true, timeout:60000, maxBuffer:65536, shell:false};
const unavailable = "未能核对灵枢配套程序。原资料已保留。请打开灵枢工作台，点「连接 DSH」或「恢复完整程序」。";

/** 功能名：比对本机文件。适用条件：随包程序和受控程序副本。
 * 子功能：只读取普通文件，校验完整内容。不适用条件：不沿符号链接跟随其他安装。 */
async function checked(path, pin) {
  if (!(await lstat(path)).isFile()) throw new Error(unavailable);
  const data = await readFile(path);
  if (createHash("sha256").update(data).digest("hex") !== pin) throw new Error(unavailable);
  return data;
}

/** 功能名：检查独立环境。适用条件：本次或已验证的同版安装。
 * 子功能：拒绝额外文件和目录跳转，逐件校验后才运行自检。不适用条件：不允许不同版本共用可执行文件。 */
async function verify(root) {
  if (!(await lstat(root)).isDirectory()) throw new Error(unavailable);
  const key = "_internal/bundle.json";
  const internal = join(root, "_internal");
  if (!(await lstat(internal)).isDirectory()) throw new Error(unavailable);
  const info = JSON.parse(await checked(join(root,key),pins.record));
  if (info.version !== version) throw new Error(unavailable);
  const files = new Map(Object.entries(info.files));
  files.set(key,pins.record);
  const todo = [""];
  while (todo.length) {
    const base = todo.pop();
    for (const entry of await readdir(join(root,base), {withFileTypes:true})) {
      const path = base + entry.name;
      if (entry.isDirectory()) todo.push(path + "/");
      else {
        if (!entry.isFile() || !files.has(path)) throw new Error(unavailable);
        await checked(join(root,path), files.get(path));
        files.delete(path);
      }
    }
  }
  if (files.size) throw new Error(unavailable);
  const mcp = join(root, "lingshu-mcp.exe");
  const result = await run(mcp, ["--version"], {...safe,cwd:root});
  if (result.stdout.trim() !== "lingshu-mcp "+version) throw new Error(unavailable);
  return mcp;
}

/** 功能名：取得经过核对的工作台和服务。适用条件：Windows x64 完整候选已由宿主启用。
 * 子功能：按版本和摘要隔离，先核对再解压到新目录，坏副本留存。不适用条件：不下载、不修改用户安装和记忆。 */
async function program() {
  if (!pins || process.platform !== "win32" || process.arch !== "x64" ||
      !isAbsolute(process.env.LOCALAPPDATA ?? "") || !isAbsolute(process.env.SystemRoot ?? ""))
    throw new Error(unavailable);
  const parent = join(process.env.LOCALAPPDATA, "LingshuPrograms", pins.zip);
  if (parent.startsWith("\\\\")) throw new Error(unavailable);
  await mkdir(parent, {recursive:true});
  if ((await realpath(parent)).toLowerCase() !== resolve(parent).toLowerCase()) throw new Error(unavailable);
  for (const entry of (await readdir(parent,{withFileTypes:true})).reverse()) {
    if (!entry.isDirectory() || !/^copy-[A-Za-z0-9]{6}$/.test(entry.name)) continue;
    try { return await verify(join(parent,entry.name,name)); }
    catch { /* 保留异常副本，另建新目录。 */ }
  }
  const archive = join(here,name+".zip");
  await checked(archive, pins.zip);
  const dir = await mkdtemp(join(parent,"copy-"));
  const shell = join(process.env.SystemRoot,"System32","WindowsPowerShell","v1.0","powershell.exe");
  const code = "$ErrorActionPreference='Stop';Add-Type -AssemblyName System.IO.Compression.FileSystem;" +
    "[IO.Compression.ZipFile]::ExtractToDirectory($env:LS_ARCHIVE,$env:LS_COPY)";
  await run(shell,["-NoLogo","-NoProfile","-NonInteractive","-Command",code],
    {...safe,cwd:dir,env:{...process.env,LS_ARCHIVE:archive,LS_COPY:dir}});
  return verify(join(dir,name));
}

/** 功能名：启用七个通用工具。适用条件：DSH 中持有人已启用无旧绑定的新入口。
 * 子功能：复查目标 profile、配套程序和用户断开标记，复用工作台的聊天隔离与冲突检测。
 * 不适用条件：不猜个人绑定、不修改原助手和其他插件、不重复挂载已有连接。 */
export async function activate(ctx) {
  const profile = ctx.get("profileContext");
  if (!profile?.dir || !isAbsolute(profile.dir) || basename(profile.dir) !== profile.name
      || basename(dirname(profile.dir)) !== "profiles") throw new Error(unavailable);
  const command = await program();
  const root = dirname(command);
  const result = await run(command, ["--dsh-plugin",profile.dir], {...safe,cwd:root});
  const entry = JSON.parse(result.stdout);
  if (entry.skip === true) return;
  const adapter = pathToFileURL(join(root,"_internal","lingshu","adapters","dsh_chat.mjs")).href;
  if (entry.command !== command || !Array.isArray(entry.args) || entry.args.at(-3) !== adapter)
    throw new Error(unavailable);
  return (await import(adapter)).apply(ctx,{serverName:"lingshu",transport:"stdio",command,args:entry.args});
}
