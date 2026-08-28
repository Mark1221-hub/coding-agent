# coding-agent

一个最小可用的编程智能体（coding agent）：通过大语言模型（LLM）自主规划、读写文件、执行命令并完成编程任务。类似简化版的 Claude Code / Codex。

## 特性

- 手写 OpenAI 兼容客户端（httpx + SSE 流解析），不依赖官方 SDK；
- 不依赖任何 agent 框架，主循环、上下文管理、输出解析、终止条件、错误处理全部自写；
- 内置工具：执行命令、读写/精准编辑文件、列目录、ripgrep 代码搜索、glob 查找、git 状态；
- 上下文 token 预算管理：自动裁剪旧对话、截断长工具输出、摘要压缩；
- 双通道输出解析：原生 tool_calls + 文本协议兜底；
- tiktoken 精确 token 计数与费用统计（单价可配置，不可用时自动回退启发式估算）；
- 只读工具结果缓存（写操作后自动失效），减少重复读取；
- 文件修改补丁式 diff 预览（写文件/编辑文件后展示变更）；
- 批量任务并行：多个独立任务、独立子目录、独立会话，线程池限制并发；
- 本地 Web UI：浏览器中聊天式操作，实时展示工具调用、diff 与费用统计；
- 安全策略：危险命令检测 + 审批模式（auto/ask/deny）+ 路径越界防护 + 命令超时；
- 会话持久化（JSONL）与结构化日志；
- `--mock` 模式：无需 API key 即可演示完整流程；
- 单元测试（标准库 unittest，零额外测试依赖）。

## 安装

需要 Python 3.10+：

```bash
pip install -r requirements.txt
```

## 配置

复制 `.env.example` 为 `.env` 并填入 DeepSeek API key（或直接设置环境变量 `DEEPSEEK_API_KEY`）：

```bash
cp .env.example .env
```

默认使用 `https://api.deepseek.com` 与模型 `deepseek-chat`，可通过环境变量或命令行参数修改。

## 运行

Windows 一键运行（双击）：

```bash
run.bat        # 进入交互模式（需要已配置 .env）
demo.bat       # 无需 API key 的模拟演示
```

交互模式：

```bash
python -m agent
```

单条任务（一次性模式，适合演示）：

```bash
python -m agent "统计当前目录下所有 Python 文件的总行数"
```

无 API key 的模拟演示：

```bash
python -m agent --mock "列出当前目录"
```

常用参数：`--model`、`--base-url`、`--workspace`、`--max-steps`、`--approval {auto|ask|deny}`、`--no-stream`、`--session <name>`、`--list-tools`。详细见 `python -m agent --help`。

## Web UI

```bash
python -m agent --web
```

启动后自动打开浏览器（默认 `http://127.0.0.1:8000`，可用 `--port` 或 `AGENT_WEB_PORT` 修改）。界面支持：聊天式输入、实时工具调用卡片（参数/结果/diff 可展开）、token 与费用统计、停止当前任务、可用工具列表。会话自动持久化到 `.agent_sessions/`，刷新页面可继续。

无 API key 体验：`python -m agent --web --mock`。

界面风格参考 DeepSeek Harness：左侧会话列表（按工作区组织、可新建/删除/切换）、中央对话时间线、底部大输入框（“描述你想要构建的内容”）与性能统计条（轮次/步数/工具耗时/缓存命中率/输出 token/成本）。前端基于 **Vue 3** 重写：`agent/ui/index.html`（入口）、`agent/ui/app.js`（组件与逻辑）、`agent/ui/styles.css`（主题），Vue 运行库已下载到 `agent/ui/vendor/` 本地伺服（MIT License），**无需 npm 构建、离线可用、无外部 CDN**。

### PiDeck 风格 Web 壳子（当前 UI）

当前 Web UI 采用 [PiDeck](https://github.com/Skitre/PiDeck)（MIT，桌面 coding agent 界面）的布局：左侧工作区 + 会话栏（搜索/新建/删除、会话历史恢复）、中央聊天时间线（Markdown + 代码高亮、可展开的工具卡片、思考/状态提示）、右侧 Dock（文件树预览 + 变更 diff 面板）、底部输入区（发送/停止）。主题为浅色（白色/浅灰底 + Claude 风格陶土橙 accent）。技术栈为 React 19 + Vite 7 + Tailwind 4 + zustand + shadcn/radix 组件；数据层通过 `web/src/services/api.ts` 与 `eventStream.ts` 对接本项目后端（会话、消息、文件树、diff、实时事件流），Agent 核心逻辑（主循环、工具、上下文、安全）仍为自研。

### 工作区切换与历史项目

- 点击左侧栏顶部工作区名称打开“选择工作区”：可**输入文件夹路径打开**，或通过内置**目录浏览器**逐级选择（每个文件夹行右侧有“打开为工作区”图标，一键直达），或点击**快速访问图标**（主目录/桌面/文档/下载/磁盘）跳转浏览，或从**历史项目**列表一键切换（历史保存在 `~/.coding-agent/workspaces.json`，可在 UI 中移除）；
- 切换后 agent 的工作目录、会话列表、文件树、diff 面板全部跟随新工作区；每个工作区拥有独立的 `.agent_sessions/` 会话；
- 有运行中的任务时会拒绝切换（需先停止）。

```bash
# 首次构建（已提交 dist，可直接运行；如需改前端再构建）
cd web
pnpm install
pnpm build
```

Python 服务会自动优先伺服 `web/dist/` 构建产物。历史界面方案（open-code-chat Vue 版、opencode-web React 版）源码保留在本地，未包含在本仓库中。

## 批量任务并行

任务文件 `tasks.json`（也支持 JSONL，每行一个任务）：

```json
[
  {"name": "fix-login", "subdir": "tasks/fix-login", "task": "修复 login.py 的登录 bug"},
  {"name": "write-tests", "subdir": "tasks/write-tests", "task": "为 utils.py 编写单元测试"}
]
```

运行（每个任务独立子目录与独立会话，默认最多 3 个并发）：

```bash
python -m agent --tasks tasks.json --max-workers 3
```

批量模式是非交互的，危险命令默认按 `--approval` 处理（`ask` 在非交互下自动拒绝）。

## 计费与缓存

默认使用 tiktoken（`cl100k_base`）精确计数，未安装或下载失败时自动回退到启发式估算。费用按 DeepSeek 参考单价计算，可通过环境变量调整（见 `.env.example`）。每轮任务结束会输出调用次数、输入/输出 token、缓存命中数与估算成本。

只读工具（`read_file`、`list_dir`、`search_code`、`glob_files`、`git_status`）的结果在本次会话内缓存，`write_file`/`edit_file` 等写操作成功后会整体清空缓存；可用 `--no-tool-cache` 关闭。

## 测试

```bash
python -m unittest discover -s tests -v
```

## 目录结构

```
agent/
  cli.py        # 命令行入口与 REPL
  config.py     # 配置与凭据（环境变量 + .env）
  core.py       # Agent 主循环
  context.py    # 上下文/token 预算管理
  policy.py     # 终止条件
  safety.py     # 危险命令检测与审批
  session.py    # 会话持久化
  llm/          # OpenAI 兼容客户端、token 估算、FakeLLM
  parser/       # 模型输出解析（结构化 + 文本协议）
  tools/        # 工具接口、注册表与内置工具
  utils/        # 异常体系与日志
tests/          # 单元测试
```
