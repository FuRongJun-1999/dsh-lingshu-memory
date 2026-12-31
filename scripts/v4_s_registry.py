"""S3 真实 DSH 插件管理器使用的临时回环仓库与隔离目录，拒绝外部请求。"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from hashlib import sha512
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import unquote, urlsplit

from scripts.v4_qa import dsh_env

CARRIER = """
import {pathToFileURL} from 'node:url';
const {runCli}=await import(pathToFileURL(process.argv[1]));
await runCli({manageDesktopProfile:true,packageManager:{command:process.execPath,args:[process.env.LINGSHU_S_PNPM]}})
"""

NAME = "@furongjun1999/dsh-memory"
RELEASE = "1.1.2"


class LocalPackages(BaseHTTPRequestHandler):
    """只在隔离进程中提供指定的公开旧包和本机构建，绝不转发请求。"""

    def log_message(self, *_):
        """功能名：关闭请求原文日志。适用条件：本机离线仓库。
        子功能：仅由测试输出版本与断言。不适用条件：不收集凭据或访问其他仓库。
        """

    def do_GET(self):
        """功能名：提供离线元数据或安装包。适用条件：由临时目录的宿主管理器访问。
        子功能：固定摘要、版本、发布时间和字节。不适用条件：不替换宿主、版本要求或安装行为。
        """
        key = unquote(urlsplit(self.path).path.strip("/"))
        if key in self.server.files:
            data, mime = self.server.files[key].read_bytes(), "application/octet-stream"
        else:
            name = key if key in self.server.info else key.rpartition("/")[0]
            if name not in self.server.info:
                self.send_error(404)
                return
            pack = self.server.info[name]
            value = pack if key == name else pack["versions"].get(key.rpartition("/")[2])
            if value is None:
                self.send_error(404)
                return
            data, mime = json.dumps(value).encode(), "application/json"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def serve(prior, candidate):
    """功能名：只读提供核对过的本地包。适用条件：已有公开归档及本次候选。
    子功能：按原始包名、版本和内容生成最小回环仓库。不适用条件：不发布 npm 或改写包内兼容声明。
    """
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalPackages) as server:
        server.files, server.info = {}, {}
        address = f"http://127.0.0.1:{server.server_port}/"
        for path in [*sorted(prior.glob("*.tgz")), candidate]:
            with tarfile.open(path, "r:gz") as archive:
                item = json.load(archive.extractfile("package/package.json"))
            name, version = item["name"], item["version"]
            assert name in {NAME, "@deepseek-ai/cosmokit", "@deepseek-ai/schemastery", "@standard-schema/spec"}
            assert not any(x in item.get("scripts", {}) for x in ("install","postinstall","preinstall"))
            key = name+"/-/"+path.name
            server.files[key] = path
            integrity = base64.b64encode(sha512(path.read_bytes()).digest()).decode()
            item["dist"] = dict(tarball=address+key, integrity="sha512-"+integrity)
            item["_id"] = name+"@"+version
            data = server.info.setdefault(name, dict(name=name, versions={}, time={}, **{"dist-tags":{}}))
            assert version not in data["versions"]
            data["versions"][version] = item
            data["dist-tags"]["latest"] = version
            data["time"][version] = "2026-01-01T00:00:00.000Z"
        assert server.info[NAME]["dist-tags"]["latest"] == RELEASE
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(5)


class Host:
    def __init__(self, parent, node, dsh, pnpm, registry, profile="desktop"):
        """功能名：准备空白宿主。适用条件：匹配的 Node、pnpm 和独立 DSH 安装。
        子功能：固定回环网络、空白主目录及临时缓存，使用宿主原生初始化。不适用条件：不修改用户 profile 或 npm 设置。
        """
        self.work, self.node, self.dsh = parent.resolve(), node, dsh
        self.cli = dsh/"node_modules/@deepseek-ai/dsh/lib/bin.js"
        self.profile = profile
        self.env = dsh_env(parent, node, registry.server_port)
        self.home = Path(self.env["DSH_HOME"])
        self.directory = self.home/"profiles"/profile
        self.registry = f"http://127.0.0.1:{registry.server_port}/"
        self.folder = self.directory/"node_modules"/NAME
        self.version = json.loads(self.cli.parents[1].joinpath("package.json").read_bytes())["version"]
        shim = parent/"runner"
        shim.mkdir()
        (shim/"pnpm.cmd").write_text('@echo off\n"'+str(node)+'" "'+str(pnpm)+'" %*\n', encoding='ascii')
        self.env.update(PATH=str(shim)+os.pathsep+self.env["PATH"], PNPM_HOME=str(parent/"pnpm"), NO_UPDATE_NOTIFIER="1",
                        npm_config_registry=self.registry, pnpm_config_registry=self.registry, CI="1",
                        npm_config_ignore_scripts="true", pnpm_config_ignore_scripts="true",
                        NO_PROXY="127.0.0.1", COREPACK_ENABLE_NETWORK="0", LINGSHU_S_PNPM=str(pnpm))
        # DSH Desktop 由宿主先建空 profile，CLI 不提供桌面初始化子命令。
        self.run(["--input-type=module", "-e", """
import {createRequire} from 'node:module';
const req=createRequire(process.argv[1]);
const boot=req('@deepseek-ai/dsh-app-boot');
boot.initProfile(process.argv[2],[]);
""", self.cli, self.directory])
        (self.directory/".npmrc").write_text("registry="+self.registry+"\nignore-scripts=true\n",encoding="ascii")
        self.original = (self.directory/"cordis.patch.yml").read_bytes()

    def run(self, argv, *, required=True, timeout=95):
        """功能名：运行独立客户端。适用条件：本机固定命令和参数。
        子功能：核对退出码与超时，不使用人的认证信息。不适用条件：不在宿主之外替插件模拟成功。
        """
        result = subprocess.run([self.node,*argv], cwd=self.work, env=self.env, capture_output=True,
                                timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = (result.stdout+result.stderr).decode("utf8","replace")
        if required and result.returncode:
            raise AssertionError((result.returncode,text[-1350:]))
        return result.returncode, text

    def installed(self):
        """功能名：核对当前安装件。适用条件：每次安装、失败恢复或主动回退后。
        子功能：读取真实模块版本及 profile 的选择。不适用条件：不把磁盘存在当作已运行。
        """
        manifest = self.folder/"package.json"
        return json.loads(manifest.read_bytes())["version"] if manifest.exists() else None

    def add(self, version, *, rejected=False):
        """功能名：从 DSH 原生 profile 入口安装。适用条件：已准备隔离 profile 和回环仓库。
        子功能：执行原始 add 命令，核对成功或兼容拦截、其他设置和版本豁免。不适用条件：不由 Python 代替宿主决定兼容性。
        """
        old = self.installed()
        # 与桌面安装器相同的公开 runCli 接口。只操作本次 initProfile 生成的目录。
        prefix = ["--input-type=module", "-e", CARRIER] if self.profile == "desktop" else []
        code, output = self.run([*prefix, self.cli, "plugin", "--profile", self.profile, "add", NAME+"@"+version], required=False)
        print(self.version, self.profile, "add", version, "exit", code, "actual", self.installed(),flush=True)
        if rejected:
            assert code != 0 and self.installed() == old and version in output, output[-990:]
            print("refused", output[-360:],flush=True)
        else:
            assert code==0 and self.installed()==version, output[-1300:]
        assert (self.directory/"cordis.patch.yml").read_bytes()==self.original
        return output


@contextmanager
def isolated(node, dsh, pnpm, registry, profile="desktop"):
    """功能名：管理单格隔离生命周期。适用条件：单独一个宿主用例。
    子功能：只在临时区生成资料与安装目录。不适用条件：不接收现有个人资料路径。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("需要 CPU 模式和断言")
    with TemporaryDirectory(prefix="s3-host-") as parent:
        yield Host(Path(parent), node, dsh, pnpm, registry, profile)
