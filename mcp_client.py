"""
MCP Client —— 演示 MCP Client 的工作原理

架构：
    本文件（MCP Client）
        ↓ 启动子进程
    mcp_server.py（MCP Server）
        ↓ 查询
    MySQL 数据库

流程：
    1. 启动 mcp_server.py 子进程，通过 stdin/stdout 建立连接
    2. 向 Server 请求工具列表（list_tools）
    3. 把工具列表转换成 OpenAI 格式，发给豆包 LLM
    4. LLM 决定调用哪个工具，返回工具调用请求
    5. Client 通过 MCP 协议把调用请求转发给 Server（call_tool）
    6. Server 查数据库，把结果返回给 Client
    7. Client 把结果发给 LLM，LLM 生成最终回答

使用方法：
    python mcp_client.py
"""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# ── 豆包客户端 ──────────────────────────────────────────────────────────────
llm = OpenAI(
    api_key=os.getenv("ARK_API_KEY"),
    base_url="https://ark.cn-beijing.volces.com/api/v3",
)
MODEL = os.getenv("ARK_MODEL", "doubao-seed-2-0-pro-260215")

SYSTEM_PROMPT = """你是一个学校信息查询助手，可以帮用户查询教师和学生的信息。
请用友好、简洁的方式回答用户的问题。如果查询结果为空，告知用户未找到相关信息。"""


def mcp_tools_to_openai(mcp_tools) -> list:
    """
    把 MCP Server 返回的工具列表转换成 OpenAI Function Calling 格式。

    MCP 格式：
        Tool(name=..., description=..., inputSchema={...})

    OpenAI 格式：
        {"type": "function", "function": {"name": ..., "description": ..., "parameters": {...}}}
    """
    result = []
    for tool in mcp_tools:
        result.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.inputSchema,   # MCP 的 inputSchema 就是 JSON Schema，直接复用
            },
        })
    return result


async def chat_once(session: ClientSession, openai_tools: list, messages: list) -> str:
    """
    发送一轮对话，自动处理工具调用，返回最终文本回复。
    和 chat.py 的 chat_once 逻辑一样，区别是工具调用通过 MCP 协议发给 Server。
    """
    while True:
        # 1. 发给 LLM
        response = llm.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=openai_tools,
            tool_choice="auto",
        )
        msg = response.choices[0].message

        # 2. 没有工具调用 → 直接返回
        if not msg.tool_calls:
            return msg.content

        # 3. 有工具调用 → 先把 LLM 的决策存入历史
        messages.append(msg)

        # 4. 逐个通过 MCP 协议调用工具
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments)
            print(f"  [MCP 调用] {tc.function.name}({args})")

            # ← 这里是 MCP Client 的核心：通过 MCP 协议调用 Server 上的工具
            mcp_result = await session.call_tool(tc.function.name, args)

            # mcp_result.content 是一个列表，每条记录是一个元素，需要全部拼接
            result_text = "\n".join(
                item.text for item in mcp_result.content if hasattr(item, "text")
            ) if mcp_result.content else "{}"

            # 5. 把工具结果加入消息历史
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result_text,
            })

        # 6. 继续循环，带着工具结果让 LLM 生成最终回答


async def main():
    # MCP Server 的启动参数：告诉 Client 怎么启动 Server 子进程
    server_params = StdioServerParameters(
        command=sys.executable,   # 当前 Python 解释器路径
        args=["mcp_server.py"],
        env={
            "DB_HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "DB_PORT": os.getenv("DB_PORT", "3306"),
            "DB_USER": os.getenv("DB_USER", "root"),
            "DB_PASSWORD": os.getenv("DB_PASSWORD", ""),
            "DB_NAME": os.getenv("DB_NAME", "school_db"),
        },
    )

    # 通过 stdio 和 Server 建立连接（Client 启动 Server 子进程，用 stdin/stdout 通信）
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:

            # ── 握手：初始化 MCP 连接 ──────────────────────────────────────
            await session.initialize()

            # ── 向 Server 请求工具列表 ────────────────────────────────────
            tools_response = await session.list_tools()
            mcp_tools = tools_response.tools
            print(f"从 MCP Server 获取到 {len(mcp_tools)} 个工具：")
            for t in mcp_tools:
                print(f"  - {t.name}：{t.description}")
            print()

            # 转成 OpenAI 格式，后续发给 LLM
            openai_tools = mcp_tools_to_openai(mcp_tools)

            # ── 聊天主循环 ────────────────────────────────────────────────
            print("=" * 50)
            print("  学校信息查询系统（MCP Client 模式）")
            print("  输入 quit 退出")
            print("=" * 50)

            messages = [{"role": "system", "content": SYSTEM_PROMPT}]

            while True:
                try:
                    user_input = input("\n你: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\n再见！")
                    break

                if not user_input:
                    continue
                if user_input.lower() in ("quit", "exit", "退出", "q"):
                    print("再见！")
                    break

                messages.append({"role": "user", "content": user_input})

                try:
                    reply = await chat_once(session, openai_tools, messages)
                    print(f"\nAI: {reply}")
                    messages.append({"role": "assistant", "content": reply})
                except Exception as e:
                    print(f"\n[错误] {e}")
                    messages.pop()


if __name__ == "__main__":
    asyncio.run(main())
