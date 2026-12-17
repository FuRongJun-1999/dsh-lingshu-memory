"""跨进程验收固定工作位置、改派与读数。默认离线，可用已安装的可选 SDK 复核传输。"""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

EVENT = "练习册重印"
PLAN = {"owner": "负责人丁", "day": "2030-03-12"}
CHECK = {"rule": "method", "fact": "event", "value": 48, "unit": "页"}
BRIEF = {
    "why": "避免把已经撤回的插页印进新稿",
    "next": "逐页核对红色目录",
    "wait": None,
    "needs": [{"id": "method", "role": "rule"}, {"id": "event", "role": "fact"}],
    "candidates": [
        {"kind": "agent", "name": "甲组", "skill": "逐页核对"},
        {"kind": "program", "name": "乙组", "skill": "按页比对"},
    ],
}
ROOT = "重印练习册"
TITLE = "核页"


def require(condition, code):
    """功能名：遇到与预先期望不符的结果立即停止。
    适用条件：独立验收器已经比较实际值与预期。
    子功能：保留失败阶段，在优化解释器中也执行。
    不适用条件：不把跳过的场景计作通过。
    """
    if not condition:
        raise AssertionError(code)


def command(module, *args):
    """功能名：为新进程明确解释器和编码。
    适用条件：从仓库根目录或已安装的隔离运行环境启动。
    子功能：安装包测试继承隔离要求，按参数列表执行。
    不适用条件：不使用命令模板或账户配置。
    """
    return [
        sys.executable,
        *(["-I"] if sys.flags.isolated else []),
        "-X",
        "utf8",
        "-B",
        "-m",
        module,
        *args,
    ]


class Lab:
    """只接受临时目录的验收夹具。每一步由不同进程重新读取。"""

    def __init__(self, folder):
        """功能名：建立长期目标、同名干扰项和一项可验收的临时任务。
        适用条件：空白练习目录。
        子功能：录入独立实录与方法、未处理目标和已处理同名项，预先约定读数。
        不适用条件：不读取项目中的工作现场实现来推算预期。
        """
        self.folder = folder
        self.count = 0
        self.head = self.cli("init")["head"]
        additions = []
        for part, kind, title, origin in (
            ("library", "method", "按页登记", "stated"),
            ("diary", "event", "样书送达", "observed"),
        ):
            additions.append(
                {
                    "op": "add",
                    "note": {
                        "id": kind,
                        "part": part,
                        "kind": kind,
                        "title": title,
                        "body": "未委托的原文",
                        "event": EVENT,
                        "occurred": "2025-01-01T00:00:00+08:00",
                        "source": kind,
                        "origin": origin,
                    },
                }
            )
        self.head = self.cli(
            "submit", "--expected", self.head, "--token", "seed", data=additions
        )["digest"]
        self.root = self.write("new_plan", kind="goal", title=ROOT, settings=PLAN)
        self.write(
            "new_plan", kind="goal", title=TITLE, settings=PLAN | {"handled": True}
        )
        self.target = self.write(
            "new_plan",
            kind="goal",
            title=TITLE,
            settings=PLAN | {"parent": self.root, "check": CHECK},
        )
        self.pin = self.write(
            "pin_work", target=self.target, previous=None, brief=BRIEF
        )

    def cli(self, op, *params, data=None, reject=None):
        """功能名：在新进程发起一条命令行请求。
        适用条件：请求仅含合成内容。
        子功能：检查成功、拒绝码、输出通道及超时。
        不适用条件：不重试失败，也不共享进程内对象。
        """
        self.count += 1
        result = subprocess.run(
            command("lingshu", op, "--workspace", str(self.folder), *params),
            input=json.dumps(data).encode() if data is not None else b"",
            capture_output=True,
            timeout=30,
            check=False,
        )
        if reject:
            require(
                result.returncode == 2
                and not result.stdout
                and json.loads(result.stderr) == {"error": reject},
                op + " rejection",
            )
            return None
        require(result.returncode == 0, op + " failed")
        return json.loads(result.stdout)

    def write(self, action, *, reject=None, **fields):
        """功能名：提交一次合成持有人决定。
        适用条件：已知前次操作的账本锚点。
        子功能：明确标记和版本，成功后才记录新锚点，新建计划取任务编号，其他动作取末项编号。
        不适用条件：不把操作回执当作完成记录。
        """
        data = {
            "action": action,
            "event": EVENT,
            "token": f"step-{self.count}",
            **fields,
        }
        result = self.cli("work", "--expected", self.head, data=data, reject=reject)
        if result:
            self.head = result["digest"]
            return (
                result["ids"][0 if action == "new_plan" else -1]
                if result["ids"]
                else None
            )
        return None

    def read(self, action="resume_work", **fields):
        """功能名：以另一进程检查本轮可见状态。
        适用条件：账本应仍处于当前验收锚点。
        子功能：复核输出摘要和授权标志。
        不适用条件：不从过期回执拼装结论。
        """
        result = self.cli(
            "work",
            "--expected",
            self.head,
            data={"action": action, "event": EVENT, **fields},
        )
        require(
            result["head"] == self.head and result.get("action_authorized") is False,
            "read binding",
        )
        return result

    def send(self, prior=None):
        """功能名：模拟按次序给两个执行方登记分工。
        适用条件：同一明确的工作位置。
        子功能：甲组先接，再改派给乙组。
        不适用条件：不调用外部程序或模型。
        """
        return self.write(
            "dispatch_work",
            pin=self.pin,
            previous=prior,
            person="乙组" if prior else "甲组",
            minutes=18,
        )

    def config(self, option, ident, tool):
        """功能名：从安装包读取本次唯一工具的配置。
        适用条件：独立安装的程序含可选传输依赖。
        子功能：核对配置、预览文本和工具白名单。
        不适用条件：不写入使用者的配置文件。
        """
        base = command(
            "lingshu.codex_mcp",
            "--workspace",
            str(self.folder),
            "--event",
            EVENT,
            option,
            ident,
        )
        raw = subprocess.check_output([*base, "--print-config"], timeout=30)
        cfg = tomllib.loads(raw.decode())["mcp_servers"]["lingshu_studio"]
        require(
            cfg["enabled_tools"] == [tool]
            and cfg["required"] is True
            and self.head in cfg["args"],
            "fixed tool",
        )
        preview = subprocess.check_output([*base, "--preview"], timeout=30)
        guide = subprocess.check_output(
            [*base, "--print-guidance"], timeout=30
        ).decode()
        require(
            "lingshu_studio." + tool in guide
            and EVENT not in guide
            and ident not in guide
            and str(self.folder) not in guide,
            "project guidance",
        )
        return cfg, preview.decode().rstrip()


def acceptance(folder):
    """功能名：重新打开工作位置并独立验收改派。
    适用条件：同名任务、长期目标和两个候选已经给定。
    子功能：核对绑定、预算、禁止越权提交、迟报、自验拒绝、独立读数、撤回与稳定重读。
    不适用条件：未经过宿主通信，人员和实测来源均为合成。
    """
    lab = Lab(folder)
    first = lab.read()
    require(
        first["status"] == "ready"
        and first["task"]["id"] == lab.target
        and [r["title"] for r in first["path"]] == [ROOT]
        and first["next"] == "逐页核对红色目录",
        "resume",
    )
    require(lab.read(max_bytes=256)["status"] == "budget", "budget")
    lab.cli(
        "submit",
        "--expected",
        lab.head,
        "--token",
        "raw",
        data=[{"op": "withdraw", "target": lab.pin}],
        reject="control",
    )
    old = lab.send()
    order = lab.read("read_order", job=old)
    require(
        order["executor"]["name"] == "甲组"
        and order["minutes"] == 18
        and "乙组" not in str(order)
        and "value" not in order["check"],
        "worker scope",
    )
    current = lab.send(old)
    require(lab.read("read_order", job=old)["status"] == "inactive", "old order")
    report = {"state": "submitted", "source": "print", "summary": "清点待验"}
    late = lab.write("return_work", job=old, person="甲组", report=report)
    actual = {"value": 48, "unit": "页", "reviewer": "复核丙", "source": "independent"}
    lab.write(
        "review_work",
        job=old,
        reply=late,
        previous=None,
        result=actual,
        reject="work_late",
    )
    require(lab.read()["job"]["id"] == current, "reassigned")
    reply = lab.write("return_work", job=current, person="乙组", report=report)
    lab.write(
        "review_work",
        job=current,
        reply=reply,
        previous=None,
        result=actual | {"reviewer": "乙组"},
        reject="plan_independent",
    )
    lab.write("review_work", job=current, reply=reply, previous=None, result=actual)
    checked = lab.read()
    require(
        checked["job"]["assessment"] == "matched"
        and checked["task"]["status"] == "pending"
        and checked["path"][0]["assessment"] == "unset",
        "no self-completion",
    )
    lab.head = lab.cli(
        "submit",
        "--token",
        "withdraw",
        "--expected",
        lab.head,
        data=[{"op": "withdraw", "target": "method"}],
    )["digest"]
    blocked = lab.read()
    require(
        blocked["status"] == "blocked"
        and not blocked["next"]
        and "按页登记" not in str(blocked)
        and lab.read() == blocked,
        "withdraw",
    )
    require(lab.cli("status")["head"] == lab.head, "changed on read")
    print(
        f"working: {lab.count} isolated commands, three rejections, one late result, independent recheck PASS"
    )


async def transport(folder):
    """功能名：使用已安装的标准输入输出服务复验接力。
    适用条件：安装了可选依赖，两个服务实例分别代表主持和接手方。
    子功能：逐字比对预览，拒绝额外参数和写入，保持连接核对改派和位置更换。
    不适用条件：不联网调用模型，也不对外提交资料。
    """
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    lab = Lab(folder)
    job = lab.send()
    for tool, option, ident in (
        ("read_order", "--work-job", job),
        ("resume_work", "--work-pin", lab.pin),
    ):
        config, expected = lab.config(option, ident, tool)
        params = StdioServerParameters(command=config["command"], args=config["args"])
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            (only,) = (await client.list_tools()).tools
            require(only.name == tool and only.annotations.read_only_hint, "tool list")
            for name, args in (
                (tool, {"event": "旁支"}),
                ("pin_work", {}),
                ("recall", {"queries": ["核页"]}),
            ):
                require(
                    (await client.call_tool(name, args)).is_error,
                    "unexpected permission",
                )
            before = await client.call_tool(tool, {})
            require(
                not before.is_error and before.content[0].text == expected, "preview"
            )
            require(lab.cli("status")["head"] == lab.head, "read mutated journal")
            if tool == "read_order":
                lab.send(job)
                after = await client.call_tool(tool, {})
                require(
                    not after.is_error
                    and json.loads(after.content[0].text)["status"] == "inactive"
                    and "核页" not in after.content[0].text,
                    "reassign",
                )
            else:
                lab.write("pin_work", target=lab.root, previous=lab.pin, brief=BRIEF)
                after = await client.call_tool(tool, {})
                require(
                    after.is_error
                    and json.loads(after.content[0].text)
                    == {"status": "work_unavailable"},
                    "new target",
                )
    print(
        "working MCP: 2 bound tools, 2 exact previews, 6 rejections and 2 live changes PASS"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mcp", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        if args.mcp:
            asyncio.run(transport(Path(directory) / "bound"))
        else:
            acceptance(Path(directory) / "local")
