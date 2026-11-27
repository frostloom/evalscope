# 业务 Agent 评测

EvalScope 可以对接一个暴露 HTTP 聊天接口的业务 Agent，执行外部生成的评测集。
生成与执行是分开的：

- 编码 Agent 的 skill（[evalscope-evalgen](https://github.com/frostloom/evalgen-skill)）读取项目源码和知识库，生成
  `eval_set.v1.jsonl`，并把它导入 EvalScope；
- EvalScope 负责导入、预览、执行、裁判和报告。

EvalScope 不读取项目源码树。

## 1. 启动服务

服务只接受位于 `--eval-set-root` 目录之下的 JSONL：

```bash
evalscope service --host 127.0.0.1 --port 9010 --outputs ./outputs \
  --enable-project-eval --eval-set-root /path/to/eval-sets \
  --state-root /path/to/runtime-state
```

`--eval-set-root` 是导入 JSONL 的允许目录；`--state-root` 是终态检查读取运行时
状态目录的允许目录。两个参数都可以重复传入。

启用后，导航栏会出现 **评测集** 入口。

## 2. 安装生成 skill

把 skill 目录复制到编码 Agent 的 skill 发现路径。以 Claude Code 为例：

```bash
git clone https://github.com/frostloom/evalgen-skill.git ~/.claude/skills/evalscope-evalgen
```

其他编码 Agent 使用各自的 skill 路径。skill 只依赖 Python 3.11+ 和自带的
标准库脚本。

## 3. 生成并导入

让编码 Agent 生成业务 Agent 评测集。skill 会：

1. 只读扫描选定的源码和知识库；
2. 发现并探测业务 Agent；Agent 未启动时停下来，提示你先起服务；
3. 与你确认题目数量和难度比例；
4. 在评测集根目录下创建新的运行目录，生成并校验文件，再按交互形态抽题
   dry-run；
5. 通过 `POST /api/v1/project-eval/import` 导入文件。

每次生成都会创建一个新的评测集，旧集合不会被覆盖。如果你明确选择离线生成，
评测集会在没有 dry-run 的情况下导入，并标记为未验证。

## 4. 预览并运行

在 **评测集** 页选择一条记录，可以预览题目、参考答案、rubric 和终态检查。
填写业务 Agent 地址和裁判配置后，点击 **测试连接**：

- `online` — 服务可达，**运行** 按钮可用；
- `offline` — 先启动 Agent，再重新测试；
- `imported` — 尚未探测；首次运行会先探测，离线时返回 HTTP 409。

dry-run 通过的集合会显示 **已验证** 徽标；它只是质量提示，真正的运行门槛是
连接探测。

导入时带上 `--agent-url` 和 `--state-dir` 后，页面会预填业务 Agent 地址和
运行时状态目录。状态目录是业务状态所在的地方（例如包含 `agent.db` 的目录），
不是源码项目根目录。裁判 URL、模型和 Key 是运行时凭据，不会被保存。

运行结束后，报告详情会显示模型回复、参考答案、rubric 证据和终态检查证据。
每条终态检查可以展开查看 SQL 查询和返回行，或它观察到的 HTTP/JSON 值。
检查结果在 Agent 调用后立即采集并随预测保存；缓存 `rerun_review` 使用保存的
证据，不会重新读取实时状态。检查是只读断言；EvalScope 不会生成通用的数据库
前后 diff。任务输出目录还会写入 `run.json`，记录评测集摘要、trace 模式、检查类型、
Agent/状态路径和裁判模型 id。

## 5. 契约与限制

JSONL 契约、检查类型和 Agent 包络见 skill 的参考文档：

- [`references/jsonl-contract.md`](https://github.com/frostloom/evalgen-skill/blob/main/references/jsonl-contract.md)
- [`references/checks.md`](https://github.com/frostloom/evalgen-skill/blob/main/references/checks.md)
- [`references/agent-api.md`](https://github.com/frostloom/evalgen-skill/blob/main/references/agent-api.md)

主要限制：

- 检查是只读的，支持文件、SQLite、JSON 和 loopback HTTP；
- `http` 检查只允许 GET/HEAD，`http_json` 只允许 GET；
- 运行时的 `project_root` 必须位于服务启动时声明的 `--state-root` 目录下；
- `reset_url` 和检查 URL 必须使用 `http://127.0.0.1` 或 `http://localhost`；
- 标准 Agent 包络是 `POST /v1/eval/chat`，返回 `reply`，可选 `steps` /
  `tool_calls` / `trace`；如果业务 Agent 暴露的是其他 API，请使用独立的薄适配层，
  不要修改业务代码或 EvalScope 核心；
- 支持 L0 和 L2 inline trace；本版本不实现 `trace.mode=fetch`（L1），会直接报错；
- `run` 是阻塞请求；面板暂不提供文件选择器、题目编辑或运行轮询；
- Agent 不返回 trace 时，process 类判据为 `not_evaluable`；`must_pass` 的
  process 判据会把本次运行标记为 `needs_review`，但不会直接判失败。

题目生成、题目/Rubric/检查项编辑和版本管理仍留在 EvalScope 外部。本地编码 Agent
的模型会看到扫描出的源码/知识库摘录；Judge 看到的是参考答案、预期/禁止事实、
rubric 和检查证据，不会看到原始源码。

## 示例

[`examples/minimal`](https://github.com/frostloom/evalgen-skill/tree/main/examples/minimal)
包含一个单题示例，展示 JSONL 契约。
