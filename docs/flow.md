# 系统流程详解：时序图 + 流程图 + 代码对照

> 本文档用 Mermaid 图表 + 代码片段，逐步拆解两种方案的完整执行流程。
> Mermaid 图在 GitHub / VS Code（Markdown Preview Mermaid Support）/ Obsidian 中可直接渲染。

---

## 目录

1. [方案 A：Function Calling（chat.py）](#方案-a--function-calling)
   - [启动流程图](#1a-启动流程图)
   - [对话时序图](#1b-单轮对话时序图)
   - [工具调用流程图](#1c-工具调用决策流程图)
2. [方案 B：MCP 协议（mcp_client + mcp_server）](#方案-b--mcp-协议)
   - [启动 & 握手时序图](#2a-启动--握手时序图)
   - [完整对话时序图](#2b-完整对话时序图)
   - [工具调用流程图](#2c-mcp-工具调用流程图)
3. [两种方案对比时序图](#3-两种方案对比时序图)
4. [消息历史结构演变](#4-消息历史结构演变)

---

## 方案 A — Function Calling

### 1a. 启动流程图

```mermaid
flowchart TD
    A([python chat.py]) --> B[加载 .env 环境变量\nload_dotenv]
    B --> C[初始化 OpenAI 客户端\n指向豆包 API]
    C --> D[定义 TOOLS 列表\n4 个 JSON Schema 工具描述]
    D --> E[初始化消息历史\nmessages = system prompt]
    E --> F([进入对话主循环 main])

    style A fill:#4A90D9,color:#fff
    style F fill:#27AE60,color:#fff
```

**对应代码（chat.py:22-27, 197）：**

```python
# 初始化客户端
client = OpenAI(
    api_key=os.getenv("ARK_API_KEY"),
    base_url="https://ark.cn-beijing.volces.com/api/v3",
)
MODEL = os.getenv("ARK_MODEL", "doubao-seed-2-0-pro-260215")

# 初始化消息历史
messages = [{"role": "system", "content": SYSTEM_PROMPT}]
```

---

### 1b. 单轮对话时序图

```mermaid
sequenceDiagram
    actor 用户
    participant main as main()
    participant chat_once as chat_once()
    participant LLM as 豆包 LLM API
    participant exec as execute_tool()
    participant db as MySQL

    用户->>main: 输入"张伟老师的工号是多少？"
    main->>main: messages.append({role:user, content:...})
    main->>chat_once: chat_once(messages)

    rect rgb(230, 245, 255)
        note over chat_once,LLM: 第 1 次 LLM 调用
        chat_once->>LLM: create(model, messages, tools=TOOLS)
        LLM-->>chat_once: message.tool_calls = [{name:"get_teacher_info", args:{name:"张伟"}}]
    end

    chat_once->>chat_once: messages.append(assistant msg with tool_calls)
    chat_once->>exec: execute_tool("get_teacher_info", {name:"张伟"})
    exec->>db: SELECT name,employee_no... WHERE name='张伟'
    db-->>exec: [{name:"张伟", employee_no:"T20240001", ...}]
    exec-->>chat_once: '{"name":"张伟","employee_no":"T20240001",...}'
    chat_once->>chat_once: messages.append({role:tool, tool_call_id:..., content:...})

    rect rgb(230, 255, 230)
        note over chat_once,LLM: 第 2 次 LLM 调用（携带工具结果）
        chat_once->>LLM: create(model, messages含工具结果, tools=TOOLS)
        LLM-->>chat_once: message.content = "张伟老师的工号是 T20240001..."
                          note right of LLM: 无 tool_calls → 直接返回文本
    end

    chat_once-->>main: "张伟老师的工号是 T20240001，..."
    main->>main: messages.append({role:assistant, content:...})
    main->>用户: 打印回复
```

---

### 1c. 工具调用决策流程图

> 这是 `chat_once()` 内部 `while True` 循环的完整逻辑（chat.py:161-188）

```mermaid
flowchart TD
    Start([进入 chat_once]) --> Call1[调用 LLM\nclient.chat.completions.create]
    Call1 --> Check{msg.tool_calls\n是否存在？}

    Check -- 否 --> Return([返回 msg.content\n结束本轮])

    Check -- 是 --> AppendAssist[messages.append assistant消息\n保存 LLM 的工具调用决策]
    AppendAssist --> Loop[遍历每个 tool_call]

    Loop --> ParseArgs[json.loads tc.function.arguments]
    ParseArgs --> Print[打印调用日志\n调用工具 name args]
    Print --> ExecTool[execute_tool name args\n查询 MySQL]
    ExecTool --> AppendTool[messages.append\nrole:tool, tool_call_id, content]
    AppendTool --> MoreTC{还有更多\ntool_call？}

    MoreTC -- 是 --> Loop
    MoreTC -- 否 --> Call1

    style Return fill:#27AE60,color:#fff
    style Start fill:#4A90D9,color:#fff
```

**对应代码（chat.py:161-188）：**

```python
def chat_once(messages: list) -> str:
    while True:                                         # ← 循环直到无工具调用
        response = client.chat.completions.create(
            model=MODEL, messages=messages,
            tools=TOOLS, tool_choice="auto",
        )
        msg = response.choices[0].message

        if not msg.tool_calls:                          # ← 无工具调用，直接返回
            return msg.content

        messages.append(msg)                            # ← 保存 assistant 消息
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments)
            print(f"  [调用工具] {tc.function.name}({args})")
            result = execute_tool(tc.function.name, args)   # ← 本地执行
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,                 # ← 与请求配对
                "content": result,
            })
        # while True → 继续循环，带工具结果再问 LLM
```

---

## 方案 B — MCP 协议

### 2a. 启动 & 握手时序图

```mermaid
sequenceDiagram
    participant Script as python mcp_client.py
    participant Client as mcp_client.py\nstdio_client()
    participant OS as 操作系统
    participant Server as mcp_server.py\n(子进程)
    participant DB as MySQL

    Script->>Client: asyncio.run(main())
    Client->>Client: 构造 StdioServerParameters\n(command=python, args=[mcp_server.py], env={DB_*})

    rect rgb(255, 243, 205)
        note over Client,Server: 启动子进程阶段
        Client->>OS: asyncio.create_subprocess_exec(python mcp_server.py)
        OS->>Server: 创建子进程，建立 stdin/stdout pipe
        Server->>Server: FastMCP("SchoolDB") 初始化\n注册 4 个 @mcp.tool() 函数
        Server->>Server: mcp.run(transport="stdio")\n开始监听 stdin
    end

    rect rgb(230, 245, 255)
        note over Client,Server: MCP 握手阶段（JSON-RPC 2.0）
        Client->>Server: {"jsonrpc":"2.0","id":1,"method":"initialize",\n"params":{"protocolVersion":"2024-11-05",...}}
        Server-->>Client: {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2024-11-05",\n"capabilities":{"tools":{}},...}}
        Client->>Server: {"jsonrpc":"2.0","method":"notifications/initialized"}\n(通知，无需响应)
    end

    rect rgb(230, 255, 230)
        note over Client,Server: 获取工具列表
        Client->>Server: {"jsonrpc":"2.0","id":2,"method":"tools/list"}
        Server-->>Client: {"result":{"tools":[{name:"get_teacher_info",...}, ...]}}
        Client->>Client: mcp_tools_to_openai()\n转换为 OpenAI 格式
    end

    Client->>Client: 打印工具列表，进入对话循环
```

**对应代码（mcp_client.py:116-144）：**

```python
server_params = StdioServerParameters(
    command=sys.executable,           # 当前 Python 解释器
    args=["mcp_server.py"],
    env={"DB_HOST": ..., "DB_PORT": ...},   # 显式传递 DB 配置
)

async with stdio_client(server_params) as (read_stream, write_stream):
    async with ClientSession(read_stream, write_stream) as session:

        await session.initialize()              # ← MCP 握手

        tools_response = await session.list_tools()   # ← 获取工具列表
        openai_tools = mcp_tools_to_openai(tools_response.tools)  # ← 格式转换
```

---

### 2b. 完整对话时序图

```mermaid
sequenceDiagram
    actor 用户
    participant Client as mcp_client.py\nchat_once()
    participant LLM as 豆包 LLM API
    participant Session as MCP Session\n(ClientSession)
    participant Server as mcp_server.py\n(@mcp.tool 函数)
    participant DB as MySQL

    用户->>Client: 输入"计算机学院有哪些老师？"
    Client->>Client: messages.append({role:user})

    rect rgb(230, 245, 255)
        note over Client,LLM: 第 1 次 LLM 调用
        Client->>LLM: create(messages, tools=openai_tools)
        LLM-->>Client: tool_calls=[{name:"list_teachers",\nargs:{department:"计算机学院"}}]
    end

    Client->>Client: messages.append(assistant msg)
    Client->>Session: await session.call_tool(\n  "list_teachers",\n  {department:"计算机学院"}\n)

    rect rgb(255, 243, 205)
        note over Session,DB: MCP 协议调用（JSON-RPC over stdio）
        Session->>Server: {"method":"tools/call",\n"params":{"name":"list_teachers",\n"arguments":{"department":"计算机学院"}}}
        Server->>DB: SELECT name,employee_no,department,title\nFROM teachers WHERE department='计算机学院'
        DB-->>Server: [{name:"张伟",...}, {name:"王强",...}]
        Server-->>Session: {"result":{"content":[{"type":"text","text":"[{...},{...}]"}]}}
    end

    Session-->>Client: mcp_result.content[0].text = "[{...},{...}]"
    Client->>Client: result_text = "\n".join(item.text ...)\nmessages.append({role:tool, content:result_text})

    rect rgb(230, 255, 230)
        note over Client,LLM: 第 2 次 LLM 调用（携带工具结果）
        Client->>LLM: create(messages含工具结果, tools=openai_tools)
        LLM-->>Client: content="计算机学院共有2位老师：张伟（教授）和王强（讲师）"
    end

    Client-->>用户: 打印最终回复
```

---

### 2c. MCP 工具调用流程图

> `chat_once()` 内部完整逻辑（mcp_client.py:69-111），与 chat.py 对比可见唯一差异在工具执行一步

```mermaid
flowchart TD
    Start([进入 async chat_once]) --> Call1[await LLM\nllm.chat.completions.create]
    Call1 --> Check{msg.tool_calls\n是否存在？}

    Check -- 否 --> Return([返回 msg.content])

    Check -- 是 --> AppendMsg[messages.append\nassistant msg]
    AppendMsg --> Loop[遍历每个 tool_call]

    Loop --> ParseArgs[json.loads arguments]
    ParseArgs --> Print[打印 MCP 调用日志]

    Print --> MCPCall["await session.call_tool(name, args)\n↓ JSON-RPC over stdio ↓\nmcp_server.py 执行对应函数\n↓\nMySQL 查询\n↓\n返回 MCP result"]

    MCPCall --> Extract["result_text = \n'\\n'.join(item.text\nfor item in mcp_result.content)"]
    Extract --> AppendTool[messages.append\nrole:tool, content:result_text]
    AppendTool --> MoreTC{还有更多\ntool_call？}

    MoreTC -- 是 --> Loop
    MoreTC -- 否 --> Call1

    style Return fill:#27AE60,color:#fff
    style Start fill:#4A90D9,color:#fff
    style MCPCall fill:#F39C12,color:#fff
```

**`chat.py` vs `mcp_client.py` 的唯一差异（高亮对比）：**

```python
# ── chat.py（本地直接执行）─────────────────────────────────────────
result = execute_tool(tc.function.name, args)   # 同步，本地函数调用

# ── mcp_client.py（通过 MCP 协议调用 Server）────────────────────────
mcp_result = await session.call_tool(tc.function.name, args)    # 异步，跨进程
result_text = "\n".join(
    item.text for item in mcp_result.content if hasattr(item, "text")
) if mcp_result.content else "{}"
```

---

## 3. 两种方案对比时序图

```mermaid
sequenceDiagram
    participant U as 用户
    participant CA as chat.py
    participant CB as mcp_client.py
    participant LLM as LLM API
    participant SRV as mcp_server.py
    participant DB as MySQL

    note over CA: 方案 A：Function Calling
    U->>CA: 提问
    CA->>LLM: messages + TOOLS
    LLM-->>CA: tool_calls
    CA->>DB: 直接查询（execute_tool）
    DB-->>CA: 查询结果
    CA->>LLM: messages + 工具结果
    LLM-->>CA: 最终回复
    CA->>U: 输出

    note over CB,SRV: 方案 B：MCP 协议（Server 是独立进程）
    U->>CB: 提问
    CB->>LLM: messages + openai_tools
    LLM-->>CB: tool_calls
    CB->>SRV: session.call_tool()（JSON-RPC over stdio）
    SRV->>DB: 查询
    DB-->>SRV: 查询结果
    SRV-->>CB: MCP result
    CB->>LLM: messages + 工具结果
    LLM-->>CB: 最终回复
    CB->>U: 输出
```

**核心差异一句话：** 方案 A 工具在调用方进程内执行；方案 B 工具在独立子进程里执行，通过标准 MCP 协议通信。

---

## 4. 消息历史结构演变

以"查询张伟老师信息"为例，展示 `messages` 列表在一次完整对话中的变化过程：

```
初始状态
messages = [
  { role: "system", content: "你是一个学校信息查询助手..." }
]

─── 用户输入后 ────────────────────────────────────────────────
messages = [
  { role: "system",    content: "你是一个学校信息查询助手..." },
  { role: "user",      content: "张伟老师的工号是多少？"      }
]

─── 第 1 次 LLM 返回 tool_calls 后 ───────────────────────────
messages = [
  { role: "system",    content: "你是一个学校信息查询助手..." },
  { role: "user",      content: "张伟老师的工号是多少？"      },
  { role: "assistant", content: null,
    tool_calls: [{ id: "call_abc", function: { name: "get_teacher_info",
                                               arguments: '{"name":"张伟"}' } }] }
]

─── 工具执行完，追加结果后 ────────────────────────────────────
messages = [
  { role: "system",    content: "你是一个学校信息查询助手..." },
  { role: "user",      content: "张伟老师的工号是多少？"      },
  { role: "assistant", tool_calls: [...] },
  { role: "tool",      tool_call_id: "call_abc",
    content: '{"name":"张伟","employee_no":"T20240001","department":"计算机学院",...}' }
]

─── 第 2 次 LLM 返回最终文本后 ───────────────────────────────
messages = [
  { role: "system",    content: "你是一个学校信息查询助手..." },
  { role: "user",      content: "张伟老师的工号是多少？"      },
  { role: "assistant", tool_calls: [...] },
  { role: "tool",      tool_call_id: "call_abc", content: "{...}" },
  { role: "assistant", content: "张伟老师的工号是 T20240001，他在计算机学院担任教授..." }
]

─── 下一轮用户继续提问，再 append user 消息，以此循环 ──────────
```

**关键约束（API 强制要求）：**

```
assistant (含 tool_calls)
  └── tool (tool_call_id 必须对应上面的 call id)
  └── tool (如有多个 tool_call，每个都要有对应的 tool 消息)
assistant (最终文本回复)
```

如果历史里有 `assistant tool_calls` 但没有对应的 `tool` 消息，API 会直接报错。这就是为什么 `chat_once` 出错时需要 `messages.pop()` 撤销 user 消息——防止下次调用时历史不完整。

---

*图表使用 [Mermaid](https://mermaid.js.org/) 语法，在 GitHub / VS Code（需安装 Markdown Preview Mermaid Support 插件）/ Obsidian 中可直接渲染为图形。*
