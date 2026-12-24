#!/usr/bin/env node
import { isAbsolute } from "node:path";
import { parseArgs } from "node:util";
import { createRequire } from "node:module";
import { run } from "./bridge.mjs";

const { version } = createRequire(import.meta.url)("./package.json");
const help = `灵枢 ${version} · DSH 受管插件
dsh-memory check --binary <绝对路径> --dsh-root <绝对路径>  隔离合成验收
dsh-memory patch --binary <路径> --dsh-root <路径> --binding <绑定文件绝对路径>
只打印本机配置补丁，请勿对外发送。未启用旧插件初始化或数据迁移。`;

/** 功能名：提供安装入口。适用条件：本机持有人操作新版插件。
 * 子功能：运行隔离试接或生成受限补丁。不适用条件：读取旧配置或直接写入 profile。 */
async function main([op = "--help", ...args]) {
  if (args.length === 0) {
    if (op === "--help" || op === "-h") return console.log(help);
    if (op === "--version" || op === "-v") return console.log(version);
  }
  if (!["check", "patch"].includes(op)) throw new Error("usage");
  const keys = ["binary", "dsh-root"];
  if (op === "patch") keys.push("binding");
  const options = Object.fromEntries(keys.map(k => [k, { type: "string", multiple: true }]));
  const { values } = parseArgs({ args, options, strict: true });
  if (!keys.every(k => values[k]?.length === 1 && isAbsolute(values[k][0]))) throw new Error("usage");
  const result = await run(values.binary[0], op, values["dsh-root"][0], ...(values.binding ?? []));
  const output = op === "check" ? result :
    [{ id: "furongjun1999-dsh-memory-v1", disabled: false, config: result.config }];
  console.log(JSON.stringify(output, null, 2));
}

main(process.argv.slice(2)).catch(error => {
  const messages = new Map([
    ["package_conflict", "DSH 会优先解析另一份同名包，或无法核对其位置。请先核对宿主和测试 profile 的安装来源，保留旧环境。"],
    ["invalid_binary", "请指定可信的灵枢原生程序绝对路径。"],
    ["binding_rejected", "绑定不可用，请核对路径、身份、权限及当前签发版本。"],
    ["environment_check_failed", "请核对松笺安装目录、DSH 0.2.2-rc.5 或 0.3.0-rc.5 安装根目录、Node 版本与依赖。"]
  ]);
  console.error(messages.get(error.message) ?? help);
  process.exitCode = 2;
});
