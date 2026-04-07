# 学校信息查询系统 —— 面试知识点与问答

> 本文档覆盖该项目涉及的所有核心知识点，并结合代码给出面试高频问题的参考答案。

---

## 目录

1. [项目整体架构](#1-项目整体架构)
2. [Function Calling（工具调用）](#2-function-calling工具调用)
3. [MCP 协议](#3-mcp-协议)
4. [JSON-RPC 2.0](#4-json-rpc-20)
5. [stdio Transport](#5-stdio-transport)
6. [asyncio 异步编程](#6-asyncio-异步编程)
7. [数据库设计](#7-数据库设计)
8. [LLM 对话上下文管理](#8-llm-对话上下文管理)
9. [综合对比题](#9-综合对比题)

---

## 1. 项目整体架构

### 架构概览

```
方案A：chat.py（直接 Function Calling）
┌─────────────────────────────────────────┐
│  用户输入 → LLM → 工具调用决策           │
│              ↓                          │
│         execute_tool()（本地执行）       │
│              ↓                          │
│           pymysql → MySQL               │
└─────────────────────────────────────────┘

方案B：mcp_client.py + mcp_server.py（MCP 协议）
┌──────────────────────────────────────────────────────┐
│  mcp_client.py                                       │
│  用户输入 → LLM → 工具调用决策                        │
│               ↓ session.call_tool()（MCP 协议）       │
│  ─────────────── stdin/stdout ──────────────────     │
│  mcp_server.py                                       │
│  @mcp.tool() 函数 → pymysql → MySQL                  │
└──────────────────────────────────────────────────────┘
```

### 面试问题

**Q：请介绍一下你这个项目的整体架构，它解决了什么问题？**

> 这个项目演示了两种让 LLM 访问数据库的方式：
>
> 第一种是 **直接 Function Calling**（`chat.py`）：工具定义和工具执行逻辑都写在同一个文件里，LLM 返回工具调用请求后，由本地的 `execute_tool()` 函数直接查 MySQL。优点是简单直接；缺点是工具和调用方紧耦合，换一个 AI 助手就要重新写一遍工具。
>
> 第二种是 **MCP 协议**（`mcp_client.py` + `mcp_server.py`）：把工具能力封装在独立的 MCP Server 中，任何支持 MCP 协议的客户端（Claude Desktop、Cursor、或我们自己的 `mcp_client.py`）都可以复用。这解决了工具能力无法跨 AI 平台复用的问题。

---

## 2. Function Calling（工具调用）

### 核心原理

Function Calling 是 LLM 的一项能力：开发者把工具以 **JSON Schema** 格式描述给模型，模型在回答时如果判断需要调用工具，会在响应里返回结构化的工具调用请求（不是直接执行，而是告诉调用方"我要调用哪个工具、传什么参数"），由开发者代码执行后把结果返回给模型，模型再生成最终回答。

### 关键流程（结合 chat.py）

```python
# 1. 定义工具 Schema（chat.py:29-94）
TOOLS = [{"type": "function", "function": {"name": "get_teacher_info", ...}}]

# 2. 带工具发请求
response = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
msg = response.choices[0].message

# 3. 判断是否有工具调用
if msg.tool_calls:          # 有 → 执行工具
    messages.append(msg)    # 把 assistant 消息（含 tool_calls）加入历史
    for tc in msg.tool_calls:
        result = execute_tool(tc.function.name, json.loads(tc.function.arguments))
        messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
    # 再次调用 LLM，让它根据工具结果生成最终回答
else:
    return msg.content      # 没有 → 直接返回文本
```

### 面试问题

**Q：Function Calling 的完整流程是什么？**

> 1. 开发者把工具定义（JSON Schema）和用户消息一起发给 LLM
> 2. LLM 判断是否需要工具：如果需要，返回 `tool_calls`，包含工具名和参数；如果不需要，直接返回文本
> 3. 开发者读取 `tool_calls`，本地执行工具，把结果以 `role: tool` 追加进消息历史
> 4. 再次调用 LLM，LLM 根据工具结果生成最终回答
> 5. 如果这次回答又需要工具，重复 2-4（即 `chat_once` 的 `while True` 循环）

**Q：为什么工具执行结果要用 `role: "tool"` 而不是 `role: "user"`？**

> OpenAI 消息协议规定了四种角色：`system`、`user`、`assistant`、`tool`。`tool` 角色专门用于传递工具调用结果，与对应的 `tool_call_id` 绑定，让 LLM 知道这条消息是哪次工具调用的结果，而不是用户说的话。用 `user` 的话会破坏对话结构，模型理解也会出错。

**Q：为什么 `chat_once` 里要先 `messages.append(msg)`（assistant 消息），再 append tool 结果？**

> 这是 OpenAI API 的协议要求：消息历史里必须保持完整的"assistant 发出工具调用请求 → tool 返回结果"链。如果只有 tool 结果而没有前面 assistant 的 `tool_calls` 消息，API 会报错，因为 `tool_call_id` 找不到对应的请求。

**Q：`tool_choice="auto"` 是什么意思？有哪些选项？**

> - `"auto"`（默认）：模型自己决定要不要调用工具
> - `"none"`：禁止调用任何工具，强制返回文本
> - `"required"`：强制必须调用工具
> - `{"type": "function", "function": {"name": "xxx"}}`：强制调用指定工具

---

## 3. MCP 协议

### 是什么

MCP（Model Context Protocol）是 Anthropic 提出的开放协议，定义了 **AI 客户端** 和 **工具服务端** 之间的标准通信格式。核心思想：把工具能力从特定 AI 产品中解耦出来，做成可复用的独立服务（MCP Server）。

### 核心概念

| 概念 | 说明 | 项目中的对应 |
|------|------|-------------|
| MCP Server | 暴露工具/资源/提示词的服务端 | `mcp_server.py` |
| MCP Client | 连接 Server、与 LLM 协作的客户端 | `mcp_client.py` |
| Tool | Server 暴露的可调用函数 | `@mcp.tool()` 装饰的函数 |
| Transport | 通信传输层（stdio / HTTP SSE） | `mcp.run(transport="stdio")` |
| Session | 一次完整的 Client-Server 连接 | `ClientSession` |

### 关键流程（结合 mcp_client.py）

```python
# 1. 启动 Server 子进程，建立 stdio 连接
async with stdio_client(server_params) as (read, write):
    async with ClientSession(read, write) as session:

        # 2. MCP 握手（协议版本协商）
        await session.initialize()

        # 3. 获取工具列表
        tools_response = await session.list_tools()

        # 4. 转换格式供 LLM 使用
        openai_tools = mcp_tools_to_openai(tools_response.tools)

        # 5. LLM 决定调用工具后，通过 MCP 转发
        mcp_result = await session.call_tool(tc.function.name, args)
```

### 面试问题

**Q：MCP 协议解决了什么痛点？**

> 在 MCP 出现之前，每个 AI 助手（Claude、GPT、Cursor 等）想接入数据库或外部服务，都要各自实现一遍工具对接代码。工具逻辑和 AI 客户端紧耦合，无法复用。MCP 定义了统一的通信协议，让工具服务端写一次，所有支持 MCP 的 AI 客户端都能接入。本项目中，`mcp_server.py` 既可以被我们自己的 `mcp_client.py` 使用，也可以直接配置到 Claude Desktop、Cursor 等工具里。

**Q：MCP Client 如何把 MCP 工具转成 LLM 能用的格式？**

> 见 `mcp_client.py` 的 `mcp_tools_to_openai()` 函数（第 46-66 行）：MCP 的 `Tool` 对象有 `name`、`description`、`inputSchema` 三个字段，其中 `inputSchema` 本身就是标准的 JSON Schema，和 OpenAI Function Calling 的 `parameters` 字段格式完全一致，可以直接复用，不需要转换。

**Q：`session.initialize()` 做了什么？**

> 执行 MCP 握手：Client 发送 `initialize` 请求（携带自己支持的协议版本），Server 回复 `initialize` 响应（确认协议版本、返回 Server 能力信息），Client 再发一个 `initialized` 通知表示握手完成。这是标准的 JSON-RPC 2.0 握手流程。

**Q：`FastMCP` 中 `@mcp.tool()` 装饰器做了什么？**

> 它把被装饰的 Python 函数注册为一个 MCP Tool：
> 1. 从函数名生成 Tool 的 `name`
> 2. 从函数 docstring 生成 Tool 的 `description`
> 3. 通过 Python 的类型注解（`name: str`, `grade: int = 0`）自动生成 `inputSchema`（JSON Schema）
>
> 所以我们只要写普通的 Python 函数，框架会自动处理协议细节。

---

## 4. JSON-RPC 2.0

### 是什么

MCP 底层的通信格式。一种轻量级远程过程调用协议，使用 JSON 作为数据格式。

### 核心消息格式

**请求（Request）：**
```json
{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
        "name": "get_teacher_info",
        "arguments": {"name": "张伟"}
    }
}
```

**成功响应（Response）：**
```json
{
    "jsonrpc": "2.0",
    "id": 1,
    "result": {
        "content": [{"type": "text", "text": "{\"name\": \"张伟\", ...}"}]
    }
}
```

**错误响应（Error Response）：**
```json
{
    "jsonrpc": "2.0",
    "id": 1,
    "error": {"code": -32601, "message": "Method not found"}
}
```

**通知（Notification，无需回复）：**
```json
{
    "jsonrpc": "2.0",
    "method": "notifications/initialized"
}
```

### 面试问题

**Q：MCP 为什么选择 JSON-RPC 2.0 作为底层协议？**

> JSON-RPC 2.0 是一个简单、成熟、语言无关的 RPC 协议：消息结构极简（只有 `jsonrpc`、`id`、`method`、`params`/`result`/`error` 几个字段），无状态，易于在任何传输层（stdio、HTTP、WebSocket）上运行，且有清晰的请求-响应和单向通知两种模式，非常适合 MCP 这种工具调用场景。

**Q：JSON-RPC 2.0 的 `id` 字段有什么作用？**

> 用于将请求和响应配对。在异步场景下，Client 可以同时发出多个请求，每个请求有唯一的 `id`，Server 的响应带上同样的 `id`，Client 就知道这个响应对应哪个请求。没有 `id` 的消息是"通知"（Notification），不需要响应。

---

## 5. stdio Transport

### 是什么

MCP 支持两种传输层：

| Transport | 通信方式 | 适用场景 |
|-----------|----------|----------|
| stdio | 子进程的 stdin/stdout | 本地工具，Client 直接启动 Server |
| HTTP SSE | HTTP + Server-Sent Events | 远程服务，网络访问 |

本项目使用 stdio：

```python
# mcp_server.py
mcp.run(transport="stdio")   # Server 从 stdin 读消息，往 stdout 写响应

# mcp_client.py
server_params = StdioServerParameters(
    command=sys.executable,
    args=["mcp_server.py"],
    env={...}                # 把数据库配置传给子进程
)
async with stdio_client(server_params) as (read_stream, write_stream):
    ...
```

### 面试问题

**Q：stdio Transport 是如何工作的？**

> Client（`mcp_client.py`）用 Python 的 `asyncio.create_subprocess_exec()` 启动 `mcp_server.py` 子进程，拿到子进程的 stdin pipe 和 stdout pipe。之后的所有 MCP 消息（JSON-RPC 格式）都通过这两个管道传输：Client 往子进程的 stdin 写请求，从子进程的 stdout 读响应。子进程被 Server 独占，不监听任何网络端口，安全且简单。

**Q：为什么 `mcp_client.py` 要把 DB 环境变量显式传给 Server 子进程？**

> 因为通过 `StdioServerParameters` 启动子进程时，子进程默认不继承父进程的完整环境变量（MCP SDK 的安全设计）。如果不显式传递，`mcp_server.py` 调用 `load_dotenv()` 时虽然能读 `.env` 文件，但在某些部署环境下 `.env` 路径可能不一致。显式传递是更可靠的做法，保证 Server 一定能拿到正确的数据库配置。

**Q：stdio 和 HTTP SSE 方式如何选择？**

> - 选 **stdio**：工具和 Client 在同一台机器上，工具是本地进程（如操作本地文件系统、本地数据库），配置简单，Claude Desktop/Cursor 用的就是这种方式
> - 选 **HTTP SSE**：工具需要远程访问、或被多个 Client 共享，或需要部署为独立服务（如公司内网的统一工具服务）

---

## 6. asyncio 异步编程

### 为什么 mcp_client.py 用 async

MCP SDK 的客户端 API 全部是异步的（`await session.initialize()`、`await session.call_tool()` 等），因为底层的 I/O 操作（子进程通信、网络请求）天然适合异步。

### 项目中的关键用法

```python
# 入口：asyncio.run() 启动事件循环
if __name__ == "__main__":
    asyncio.run(main())

# async with：异步上下文管理器，自动处理资源生命周期
async with stdio_client(server_params) as (read, write):
    async with ClientSession(read, write) as session:
        ...

# await：等待异步操作完成
await session.initialize()
mcp_result = await session.call_tool(name, args)

# 同步的 OpenAI 调用在 async 函数里直接调用（不需要 await，因为 openai 库是同步的）
response = llm.chat.completions.create(...)
```

### 面试问题

**Q：`async with` 和普通 `with` 有什么区别？**

> 普通 `with` 调用对象的 `__enter__` 和 `__exit__` 方法，是同步的。`async with` 调用 `__aenter__` 和 `__aexit__`，支持在进入/退出上下文时执行异步操作（比如建立网络连接、关闭子进程）。`stdio_client` 和 `ClientSession` 的 `__aenter__` 会异步启动子进程并建立连接，`__aexit__` 会异步关闭连接并终止子进程，保证资源被正确释放。

**Q：为什么不把所有工具调用并发执行（`asyncio.gather`）？**

> 在当前场景下，LLM 的 `tool_calls` 里的多个工具调用必须全部执行完，结果才能一起发回给 LLM。虽然可以用 `asyncio.gather()` 并发执行，但：
> 1. 实际上 LLM 很少同时调用多个工具（本项目每轮基本只有 1 个）
> 2. 顺序执行更简单，便于调试
> 如果对性能有要求，可以把循环改为 `results = await asyncio.gather(*[session.call_tool(tc.function.name, ...) for tc in msg.tool_calls])`。

**Q：`asyncio.run(main())` 和直接调用 `main()` 有什么区别？**

> `main()` 是协程函数，调用它只是创建了一个协程对象，不会执行任何代码。`asyncio.run()` 创建事件循环，把协程提交给事件循环执行，直到协程完成后关闭事件循环。它是异步程序的入口点。

---

## 7. 数据库设计

### 表结构

```sql
-- 教师表
CREATE TABLE teachers (
    id           INT PRIMARY KEY AUTO_INCREMENT,
    name         VARCHAR(50)  NOT NULL,
    employee_no  VARCHAR(20)  NOT NULL UNIQUE,  -- 唯一约束防重复
    department   VARCHAR(100),
    title        VARCHAR(50),
    email        VARCHAR(100)
);

-- 学生表
CREATE TABLE students (
    id          INT PRIMARY KEY AUTO_INCREMENT,
    name        VARCHAR(50) NOT NULL,
    student_id  VARCHAR(20) NOT NULL UNIQUE,    -- 唯一约束防重复
    class_name  VARCHAR(50),
    grade       INT,
    major       VARCHAR(100)
);
```

### SQL 安全（参数化查询）

```python
# db.py 中使用参数化查询，绝对不拼接 SQL
rows = query(
    "SELECT * FROM teachers WHERE name = %s",
    (args["name"],)   # 参数单独传递，pymysql 负责转义
)
```

### 面试问题

**Q：什么是 SQL 注入？项目里是如何防止的？**

> SQL 注入是攻击者通过在用户输入中插入恶意 SQL 片段来操纵查询。例如，如果直接拼接：
> ```python
> f"SELECT * FROM teachers WHERE name = '{user_input}'"
> ```
> 攻击者输入 `' OR '1'='1` 就能绕过条件查出所有记录。
>
> 本项目通过**参数化查询**防止 SQL 注入：`%s` 是占位符，参数通过元组单独传递，pymysql 驱动会对参数进行转义处理，用户输入的内容永远不会被当作 SQL 代码执行。

**Q：`INSERT IGNORE` 的作用是什么？为什么需要唯一约束配合？**

> `INSERT IGNORE` 在插入时如果遇到**唯一约束冲突**（Duplicate Key），会静默跳过而不是报错，使 `init_db.py` 可以多次运行而不报错、不重复插入数据。
>
> 关键点：`INSERT IGNORE` 只能防止**违反约束**时的重复插入。如果字段上没有 `UNIQUE` 约束，`INSERT IGNORE` 无法识别重复，每次运行都会插入新行，导致数据重复。因此 `employee_no` 和 `student_id` 必须加 `UNIQUE` 约束才能让 `INSERT IGNORE` 真正起效。

**Q：项目的数据库连接有什么可以优化的地方？**

> 目前 `db.py` 的 `query()` 函数每次调用都新建一个 `pymysql` 连接，查询完立即关闭。在这个教学项目里没问题，但在生产环境中，频繁建立/关闭 TCP 连接有额外开销。优化方案是使用**连接池**（如 `DBUtils.PooledDB` 或 `SQLAlchemy` 的连接池），复用已有连接，提升并发性能。

---

## 8. LLM 对话上下文管理

### 多轮对话的实现

```python
# 初始化时只有 system 消息
messages = [{"role": "system", "content": SYSTEM_PROMPT}]

# 每轮对话后追加消息，实现"记忆"
messages.append({"role": "user", "content": user_input})
reply = chat_once(messages)                        # messages 在函数内被修改（追加 tool 消息）
messages.append({"role": "assistant", "content": reply})
```

### 错误时保护上下文

```python
# chat.py:219-222 —— 出错时撤销 user 消息，避免历史污染
try:
    reply = chat_once(messages)
except Exception as e:
    messages.pop()   # 撤销刚 append 的 user 消息
```

### 面试问题

**Q：如何实现多轮对话的"记忆"？**

> LLM 本身是无状态的，每次调用都是独立的。多轮对话的"记忆"是通过**客户端维护消息历史**实现的：把所有历史消息（system、user、assistant、tool）每次都完整发给 LLM，LLM 才能"知道"之前说过什么。本项目用 `messages` 列表保存全部历史，每轮对话后追加新消息。

**Q：消息历史无限增长会有什么问题？如何解决？**

> LLM 有**上下文窗口限制**（如 4K、8K、128K tokens），历史过长时：
> 1. 超出限制直接报错
> 2. 处理更多 token 导致响应变慢、费用升高
>
> 解决方案：
> - **滑动窗口**：只保留最近 N 轮对话（保留 system 消息）
> - **摘要压缩**：用 LLM 把旧历史压缩成摘要，替换原始消息
> - **Token 计数**：精确计算 token 数，超阈值时裁剪最旧的消息

**Q：为什么出错时要 `messages.pop()`？**

> 保持消息历史的一致性。如果 `chat_once()` 内部出错（如 API 超时），消息历史里已经有了 user 消息，但没有对应的 assistant 回复，导致历史不完整。下轮对话 LLM 看到"用户说了话但 AI 没回"的截断历史，可能产生混乱。`messages.pop()` 撤销这条 user 消息，让历史回到出错前的干净状态。

---

## 9. 综合对比题

**Q：Function Calling 和 MCP 有什么本质区别？**

| 维度 | Function Calling | MCP |
|------|-----------------|-----|
| 工具执行位置 | Client 本地（`execute_tool()`） | 独立 Server 进程 |
| 工具复用性 | 绑定具体 AI SDK，难以复用 | 标准协议，任意 MCP Client 可用 |
| 部署复杂度 | 低（单文件） | 高（需启动 Server） |
| 适用场景 | 原型开发、简单工具 | 生产级工具服务、跨平台复用 |
| 协议标准化 | 各家 AI 厂商各自定义 | Anthropic 主导的开放标准 |
| 本项目体现 | `chat.py` | `mcp_client.py` + `mcp_server.py` |

**Q：如果让你在生产环境中选择，你会用哪种方式？为什么？**

> 视场景而定：
> - **工具只为一个产品服务、快速迭代阶段**：用 Function Calling，代码简单，易于调试
> - **工具需要被多个 AI 平台复用**（如公司的数据库既要接 Claude Desktop 又要接内部 AI 系统）：用 MCP，一次实现多处复用
> - **工具需要独立部署、独立扩展**（如工具服务需要单独做权限控制、监控、扩容）：用 MCP HTTP SSE 模式，把 Server 部署为独立服务

**Q：项目里用的是豆包（Doubao）API，但代码里 import 的是 openai，为什么能用？**

> 豆包的 API 完全兼容 OpenAI 的 API 格式（即"OpenAI 兼容接口"），只需要把 `base_url` 指向豆包的 API 地址，把 `api_key` 换成豆包的 key，其余代码（工具定义格式、消息格式、响应解析）完全不需要改。这是目前国内外很多 LLM 厂商的通行做法，极大降低了切换模型的成本。

---

*文档基于 `school-mcp-chat` 项目代码生成，结合面试实际场景整理。*
