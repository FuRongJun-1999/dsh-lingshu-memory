"""仅 CI 跨两台空白机的互操作验证。两边独立读取同一公开样例，不传输恢复材料。"""

import hashlib
import json
import os
import sys
from uuid import UUID
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from unittest.mock import patch

from lingshu.adapters import backup_package as package, backup_restore, backup_seal as seal, renewal_data
from lingshu.adapters import persona_registry
from lingshu.adapters.instance import open_instance
from lingshu.adapters.instance_data import open_clean
from lingshu.adapters.persona_materials import notes
from lingshu.persona import Persona

VECTOR = "143390373f44a0876267946c2475718c8f3081e6e3a7264d6f50b4d19be18d1a"
TEXT = "这是一条公开的跨机合成记录。LEAF-2581"


def fixture():
    """功能名：读取公开格式样例。适用条件：两台独立虚拟机签出指定版本的 C2SP 测试资料。
    子功能：先核对固定文件印记，再读取唯一公开样例身份。不适用条件：不用于生产、个人资料或保密性测试。
    """
    raw = Path("public-vector/age/testdata/armor_x25519").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == VECTOR
    values = [line[10:] for line in raw.splitlines() if line.startswith(b"identity: ")]
    assert len(values) == 1
    return seal.provider().x25519.Identity.from_str(values[0].decode("ascii"))


def generate(home, target, key, device):
    """功能名：生成仅含合成记录的公开格式样例。适用条件：第一个独立工作机。
    子功能：替换仅本次测试的身份生成器，按实际导出流程生成样例与核对摘要。不适用条件：不对外传输恢复文件。
    """
    target.mkdir()
    store = open_instance(home / "temporary", create=True)
    notes(Persona(store), [("library", "换机验收", TEXT)], "双机公开样例")
    recovery = home / "sample.lingshu-key"
    with patch.object(seal, "identity", return_value=key):
        package.export(store, target / "sample.lingshu", recovery)
    assert seal.read_recovery(recovery) == str(key).encode("ascii")
    expected = dict(machine=device, head=store.read().head, companion=hashlib.sha256(recovery.read_bytes()).hexdigest())
    (target / "check.json").write_text(json.dumps(expected), encoding="ascii")
    print("PASS producer: exported public synthetic record and verified companion, only ciphertext and checks for transfer")


def receive(home, target, key, device):
    """功能名：在第二台干净机器恢复公开样例。适用条件：只有公开密文、版本固定的测试向量和核对摘要。
    子功能：独立比对配套文件、工作机、记录、每个文件和账本。不适用条件：不连接真实助手或修改日常配置。
    """
    expected = json.loads((target / "check.json").read_bytes())
    assert device["vm"] != expected["machine"]["vm"]
    assert device["build"] != expected["machine"]["build"]
    recovery = home / "second-device.lingshu-key"
    recovery.write_bytes(seal.RECOVERY + str(key).encode("ascii"))
    recovery.chmod(0o600)
    assert expected["companion"] == hashlib.sha256(recovery.read_bytes()).hexdigest()
    copy = home / "isolated"
    with TemporaryFile(dir=home) as plain:
        seal.unseal(target / "sample.lingshu", plain, recovery)
        data = package.unpack(plain, "portable", copy)
    assert data["overview"] == renewal_data.describe(copy, legacy=False)
    assert package.inventory(copy, "portable")["files"] == data["files"]
    # 这是额外解开的逐文件核对样本。正式打开会将它登记为主库，影响下面真实的首次启用。
    store = open_clean(copy)
    owner = store.scope.owner
    assert persona_registry.load(owner) is None
    assert store.read().head == expected["head"]
    assert any(TEXT in path.read_text(encoding="utf8") for path in (copy / "originals").rglob("*.md"))
    preview = backup_restore.Preview(target / "sample.lingshu", recovery, owner_for=Persona)
    try:
        assert not preview.review().shared
        assert persona_registry.load(owner) is None
        assert preview.info["active"] == 1 and TEXT in str(preview.info["records"])
        live = preview.activate()
    finally:
        preview.close()
    # 必须由启用动作先登记，重开时不能补登记或把检查用的副本认作工作库。
    primary, = persona_registry.entries(owner)
    assert primary["primary"] and primary["state"] == "present"
    # Windows TEMP 可能使用 8.3 短名。登记保存规范路径，同时核实目录实体，禁止认错对照样本。
    registered = Path(primary["path"])
    assert registered == live.resolve(strict=True)
    assert registered.samefile(live) and not registered.samefile(copy)
    assert package.inventory(copy, "portable")["files"] == data["files"]
    active = open_instance(live)
    assert active.read().head == expected["head"] and active.scope.owner == store.scope.owner
    assert Persona(active).dashboard()["mode"] == "ask"
    assert any(TEXT in path.read_text(encoding="utf8") for path in (live / "originals").rglob("*.md"))
    print("PASS receiver: distinct VM, companion, manifest, ledger, original, preview and isolated activation")


def main():
    """功能名：限制跨机验收环境。适用条件：GitHub 临时工作机。
    子功能：隔离所有实例和客户端地址，结束清除工作库。不适用条件：不在用户日常环境接收文件。
    """
    if not __debug__ or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("requires disposable CI")
    destination = Path(os.environ["RUNNER_TEMP"]) / "public-interoperability"
    vm = UUID(os.environ["TEST_VM"])
    assert 0 < vm.int < (1 << 128) - 1
    device = dict(vm=hashlib.sha256(vm.bytes).hexdigest(), build=sys.getwindowsversion().build)
    print("Windows build", device["build"])
    with TemporaryDirectory() as tmp, patch.dict(os.environ, dict(
            LOCALAPPDATA=tmp, HOME=tmp, USERPROFILE=tmp, CODEX_HOME=tmp + "/codex", DSH_HOME=tmp + "/dsh")):
        action = {"original": generate, "receiver": receive}[os.environ["GITHUB_JOB"]]
        action(Path(tmp), destination, fixture(), device)


if __name__ == "__main__":
    main()
