"""隔离验收的 CPU 浏览器与最小子进程环境。"""

import os
from pathlib import Path

CPU_BROWSER = [
    "--disable-gpu", "--disable-gpu-compositing", "--disable-gpu-rasterization",
    "--disable-accelerated-video-decode", "--disable-accelerated-video-encode",
    "--disable-webgl", "--disable-webgpu", "--disable-software-rasterizer",
    "--disable-features=Vulkan,WebGPU", "--disable-background-networking",
]
CPU_ENV = dict(CUDA_VISIBLE_DEVICES="-1", NVIDIA_VISIBLE_DEVICES="void", GGML_VK_VISIBLE_DEVICES="-1",
               ROCR_VISIBLE_DEVICES="-1", HIP_VISIBLE_DEVICES="-1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")


def sandbox(folder):
    """功能名：隔离测试宿主。适用条件：Windows 临时目录。
    子功能：只留系统命令、临时资料路径与 CPU 限制。不适用条件：不改用户环境或携带登录信息。
    """
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT", "COMSPEC"}}
    path = str(folder)
    env.update(PATH=str(Path(env["SYSTEMROOT"]) / "System32"), TEMP=path, TMP=path, HOME=path,
               USERPROFILE=path, LOCALAPPDATA=path, APPDATA=path, **CPU_ENV)
    return env


def dsh_env(folder, node, port):
    """功能名：准备单次 DSH 环境。适用条件：隔离宿主与本次脚本应答器。
    子功能：新建空白主目录，限制 Node 出站 TCP 只到本次回环端口。不适用条件：不连接模型、日常配置或遥测。
    """
    env = sandbox(folder)
    home = folder / "sandbox"
    home.mkdir()
    guard = folder / "only-fixture.cjs"
    guard.write_text("""
const {Socket} = require('node:net');
const connect = Socket.prototype.connect;
Socket.prototype.connect = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const opts = typeof first === 'object' ? first : {port:first, host:args[1]};
  const pipe = typeof opts.path === 'string' && opts.port == null;
  if (!pipe && !(opts.host === '127.0.0.1' && Number(opts.port) === PORT)) {
    return this.destroy(new Error('offline fixture only'));
  }
  return connect.apply(this, args);
};
""".replace("PORT", str(int(port))), encoding="ascii")
    env.update(PATH=str(node.parent) + os.pathsep + env["PATH"], DSH_HOME=str(home),
               NODE_OPTIONS='--require="' + guard.as_posix() + '"', DEEPSEEK_API_KEY="fixture",
               DO_NOT_TRACK="1", DSH_TELEMETRY="0", DEEPSEEK_BASE_URL="http://127.0.0.1:" + str(port))
    return env
