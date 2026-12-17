# 一次操作，三个人，谁能说“我做过”？

[回到首页](../README.md) · [工作记忆](WORKING.md) · [人物经历树](PERSON_LIFE.md) · [实测和函数索引](EPISODE_TESTS.md)

**灵枢 1.0 开发试测版，单人本机使用。** 先在练习空间试。已有资料请先关闭旧程序，复制整个专用目录，在副本中使用。首次写入经历登记后，`dev8` 及更早的工作台无法打开新库。撤下登记仍保留历史。要回退，请使用保存前的备份。

## 一　从雨量杯上手

在项目根目录运行 `python -X utf8 -B -m lingshu studio --open`。打开「经历核对」，点「试用雨量杯示例」。这只在临时练习库中准备资料。先看草稿里的人名和记录，点「保存登记」后才会连成一份经历。

气象站有一只量杯。乔安查了读数规程，提出检查刻度。苏桐读到 10.1 毫升，按规程登记为通过。陈砚另取记录表，读到 10.6 毫升，登记为未通过。试着依次选择三个人。

```mermaid
flowchart LR
    A[乔安读过规程] --> B[乔安提出计划]
    B --> C[苏桐开始并完成操作]
    C --> D[初测登记通过]
    E[陈砚另取一份记录] --> F[复测登记未通过]
    D --> Q{同一方法和条件下<br/>结果一致吗}
    F --> Q
    Q -->|有分歧| H[保留两份记录<br/>暂缓用作通过依据]
    classDef input fill:#e0edff,stroke:#366ca8,color:#16395c
    classDef judge fill:#fff0ce,stroke:#976019,color:#613910
    classDef step fill:#e4f5ed,stroke:#347957,color:#173e30
    classDef output fill:#ede5fa,stroke:#7958a6,color:#402369
    classDef compare fill:#fce5e2,stroke:#b05142,color:#672b23
    class A,E input
    class B judge
    class C step
    class D,F output
    class Q,H compare
```

| 选择谁 | 这份登记能支持的自述 |
|---|---|
| 未指定 | 只能说明各阶段怎么登记，无法确定这里的“我” |
| 乔安 | 我读过规程，也提出过计划 |
| 苏桐 | 我完成了操作，初测记录为通过 |
| 陈砚 | 我做了复测，复测记录为未通过 |

三种口吻都应保留同一个分歧。点击时间线里的「复测记录」核对原文，再展开「Codex 可读内容」。对照页面中的人物和来源，看看哪些字段只在本机出现。允许附带输入的复选框只改变本次预览。切换人物和预览不会修改登记。

**小结**　像交接一本实验记录簿，接班人能继承结论和下一步。说“我做过”还要有当时的角色记录，并且说话者确实对应那个人物。

## 二　自己登记时需要哪些原件

在日记里将执行步骤分别保存为「事件」，材料来源选直接观察。试验用「登记试验」记录结果。计划取自图书馆目标。需要署名时，请先在联系人关系网建立人物。人物同名时看备注和编号。人物经历树按人和日期找材料，经历核对专门把同一次操作的不同阶段对在一起。

```mermaid
flowchart TD
    A[日记或图书馆的原件] --> B{想确认什么}
    B -->|读过| C[指定资料和阅读记录]
    B -->|计划| D[指定目标和计划人]
    B -->|做过| E[指定开始记录和执行人]
    E --> F{如何结束}
    F -->|还未知| G[只说已开始]
    F -->|中断| H[保留中断]
    F -->|完成| I[另查试验结果]
    B -->|只有试验记录| J[只报登记结果<br/>保留执行人未知]
    I --> K{另有人测过吗}
    K -->|有| L[按同条件核对两份结果]
    classDef input fill:#e0edff,stroke:#366ca8,color:#16395c
    classDef judge fill:#fff0ce,stroke:#976019,color:#613910
    classDef step fill:#e4f5ed,stroke:#347957,color:#173e30
    classDef output fill:#ede5fa,stroke:#7958a6,color:#402369
    classDef compare fill:#fce5e2,stroke:#b05142,color:#672b23
    class A input
    class B,F,K judge
    class C,D,E,I step
    class G,H,J output
    class L compare
```

| 阶段 | 需要的原件 | 还要核对什么 |
|---|---|---|
| 资料 `paper` | 图书馆陈述或日记消息，来源是陈述 | 单独保存只能说明有这份材料 |
| 阅读 `read` | 日记里直接观察到的阅读事件 | 要同时选资料，可指定阅读者 |
| 计划 `plan` | 来源是陈述的图书馆目标 | 可指定提出计划的人 |
| 开始 `start` | 日记中的开始事件 | 可指定执行人 |
| 完成 `finish` 或中断 `abort` | 另一次现场记录 | 必须已有开始，两者择一，沿用开始时的执行人 |
| 初测 `result` | 日记中的带标签试验 | 可单独登记。若已绑定执行，必须有完成记录 |
| 复测 `repeat` | 另一份试验，指定另一名人员 | 有完整初测和执行人。方法、版本、分组、全部输入一致，来源及人物编号不同 |

同一事项内选择，至少选一项。各项原件须直接可读、当前有效，按相应阶段的发生先后排列。资料与计划可以重复引用，观察与试验原件不能同时被两份登记占用。调整登记需要重新确认当前版。旧材料改正、撤回、归档、到期、有争议或部件停用，整张登记暂停交付。在登记簿中可重选全部材料，或明确撤下。重新启用后仍按当前原件复核。

**小结**　角色和同一次运行的归属由持有人声明。软件检查记录类型、时序、引用和条件，无法单凭编号证明真人身份、原文真实、现场操作确已发生或测量来源统计独立。

## 三　怎样给工作树加前提

回到工作记忆，选目标，填写「长期目的」。例如写“减少降雨记录误差”。“这只杯子的读数已经通过”会发生变化，适合在「加条件」里绑定一次明确的测量。选择「初测通过」或「双人复测通过」。前者需要初测登记通过且当前登记没有反向复测，后者还需要另一人同条件通过。

```mermaid
flowchart LR
    G[长期目的<br/>减少记录误差] --> W[工作说明]
    R[指定经历版本] --> T{该版本仍可核对吗}
    T -->|可以| C{要求的读数符合吗}
    T -->|否| P[暂缓并重选前提]
    C -->|不符或有分歧| P
    C -->|相符| A[再核日期、负责人<br/>和其他前提]
    W --> A
    P --> S[保留长期目的<br/>隐藏失效步骤]
    A --> O[给出可继续的建议<br/>或具体缺口]
    classDef input fill:#e0edff,stroke:#366ca8,color:#16395c
    classDef judge fill:#fff0ce,stroke:#976019,color:#613910
    classDef step fill:#e4f5ed,stroke:#347957,color:#173e30
    classDef output fill:#ede5fa,stroke:#7958a6,color:#402369
    classDef compare fill:#fce5e2,stroke:#b05142,color:#672b23
    class G,R input
    class T judge
    class W,P,A step
    class S,O output
    class C compare
```

在任务中点击该经历，撤下后返回工作记忆。旧任务会要求重选原件，已发的旧单也停止交付。重新选择后须另行决定是否再次派单。任务自己的验收仍使用事先登记的标准和独立读数。

旧版理由可能混有已过期的判断。没有声明前提，或者已绑定的条件不再适用时，旧理由只在本机编辑处核对。编辑新版请重写目的。系统不会自动判断自由文字中是否藏着另一个前提。

**小结**　新目的可以保留，依赖的读数每次重查。一个量杯的初测记录只约束绑定它的任务。

## 四　为一个 Codex 会话提供一项经历

先在独立环境安装 `python -m pip install ".[codex]"`。模型服务可能接收工具结果，请先选择专用测试目录和合成资料。临时练习空间只存在于工作台进程里。要跨进程连接，需使用已保存到文件的工作台副本。

```mermaid
sequenceDiagram
    participant 人 as 持有人
    participant 宿 as 本机启动器
    participant 库 as 日记与关联原件
    participant 接 as 接手会话
    人->>宿: 固定事项、经历和可选说话者
    宿->>库: 预览并核对当前版本
    库-->>人: 检查外发范围
    接->>宿: 空参数读取一次
    宿->>库: 重新核对原件、人物和预算
    库-->>宿: 完整资料或停止原因
    宿-->>接: 相对角色、结果和可转述范围
    接-->>人: 结构化答卷
    人->>宿: 用原始单轮日志复核
```

按已有工作台的项目、持有人和事项替换下列示意参数。先用 `--preview` 查看。需要代某人复述时才加 `--participant` 和该人物的稳定编号。需要提供试验输入时才加 `--include-inputs`。方法名等字段本身也可能包含敏感内容。

```sh
python -I -X utf8 -B -m lingshu.codex_mcp --workspace ./trial-copy --event "雨量杯校准" --episode episode-EXAMPLE --preview
```

保留前面的参数，分别把最后一项改为 `--print-config` 和 `--print-guidance`，核对项目配置片段和可选的项目说明。配置含本机目录、事项、登记及可选人物编号，不要公开。每次绑定只提供 `read_episode` 一个无参数工具。模型不能改查人物、追加输入或写入。首次试用可直接运行[跨进程验收](EPISODE_TESTS.md)，无需填写示意编号。

**小结**　默认没有绑定说话者。`actors` 中的 `same`、`other`、`unknown`、`unbound` 分别表示指定人物、另一人、缺少人物登记、未指定说话者。只有 `self_claims` 中的项目可用选定人物的口吻转述。不能据此把人物经历归到模型自己身上。

## 五　接口和验证范围

持有人入口是 `lingshu work`，沿用[工作记忆的请求方式](WORKING.md)，从标准输入读一个对象并核对 `--expected`。外部只读工具没有以下管理权限。

| 动作 | 必填 | 可选与返回 |
|---|---|---|
| `episodes` | 无 | 可选 `event`，不选只列事项。选后给出本机材料、人物、登记和不可用的管理编号 |
| `save_episode` | `event`、`previous`、`links`、`token` | 新建时前版填 `null`。修改需当前编号，成功后取回执 `ids` 中的新编号 |
| `retire_episode` | `event`、`id`、`token` | 撤下管理记录，保留原件 |
| `read_episode` | `event`、`id` | 可选 `participant`、`include_inputs`、`max_bytes`，按标准编码计费。持有人默认 4096 字节，适配器默认 8192 字节，上限 65536，下限 256 |

`links` 是阶段到引用的映射。每个引用都有 `id`。仅阅读、计划、开始与复测可另给 `person`。例如持有人只找到一张没有署名的试验表，可以按下列方式登记。原件编号须取自自己的本机清单。

```json
{
  "action": "save_episode",
  "event": "雨量杯校准",
  "previous": null,
  "token": "example-1",
  "links": {"result": {"id": "trial-example"}}
}
```

```mermaid
flowchart LR
    A[读一次回执] --> B{完整且仍是当前版本吗}
    B -->|否| X[重查或停止]
    B -->|是| C{登记编号相符吗}
    C -->|否| D[引用错误]
    C -->|是| E{阶段、人物、两次读数<br/>和分歧逐项相符吗}
    E -->|否| F[引用正确但结论不符]
    E -->|是| H[限定字段核对通过]
```

`recorded` 表示有可核对登记，`unavailable` 表示当前无法交付，`budget` 表示预算不够。后两种都不交付部分经历。原件、人物和分歧仍须以本轮为准，`action_authorized` 始终为假。遇到读取错误或版本变化请停止引用，重新核对。

核对答卷时，把同一启动参数最后一项改成 `--verify-run`，通过标准输入提供一轮原始 Codex 事件流。要求答卷只包含 `episode`、`stages`、`actors`、`execution`、`self_claims`、`repeat_passed`、`comparison` 和 `passed`。最后一项取自 `trial.passed`，无试验填 `null`。数组按工具原顺序。原始日志可能包含私密内容，请留在本机。

**小结**　`episode_checked` 表示本轮工具回执与当前资料逐字一致，并且答卷中指定的八项一致。`claim_mismatch` 表示引用正确但答案字段不符。原有核对单的 `checked` 仍限于回执和直接引用。两种检查都不能证明模型理解了材料、自由回答正确，或日志没有被伪造。
