"""
命令行聊天入口 —— 使用豆包 API（OpenAI 兼容）+ Function Calling

使用方法：
    python chat.py

对话示例：
    你: 张伟老师的工号是多少？
    你: 王小明的学号是什么？
    你: 计算机学院有哪些老师？
    你: 2024级学生有哪些？
"""
import os
import json
from openai import OpenAI
from dotenv import load_dotenv
from db import query

load_dotenv()

# ── 豆包客户端 ────────────────────────────────────────────────────────────────
client = OpenAI(
    api_key=os.getenv("ARK_API_KEY"),
    base_url="https://ark.cn-beijing.volces.com/api/v3",
)
MODEL = os.getenv("ARK_MODEL", "doubao-seed-2-0-pro-260215")

# ── 工具定义（Function Calling Schema）────────────────────────────────────────
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_teacher_info",
            "description": "根据教师姓名查询其工号、所在院系、职称、邮箱",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "教师姓名，如：张伟"}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_student_info",
            "description": "根据学生姓名查询其学号、班级、年级、专业",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "学生姓名，如：王小明"}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_teachers",
            "description": "列出教师列表，可按院系筛选；不传 department 则返回全部教师",
            "parameters": {
                "type": "object",
                "properties": {
                    "department": {
                        "type": "string",
                        "description": "院系名称，如：计算机学院；不填则返回全部",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_students",
            "description": "列出学生列表，可按班级或年级筛选；不传参数则返回全部学生",
            "parameters": {
                "type": "object",
                "properties": {
                    "class_name": {
                        "type": "string",
                        "description": "班级名称，如：计算机2401",
                    },
                    "grade": {
                        "type": "integer",
                        "description": "年级，如：2024",
                    },
                },
            },
        },
    },
]

# ── 工具执行器 ────────────────────────────────────────────────────────────────
def execute_tool(name: str, args: dict) -> str:
    try:
        if name == "get_teacher_info":
            rows = query(
                "SELECT name, employee_no, department, title, email FROM teachers WHERE name = %s",
                (args["name"],),
            )
            result = rows[0] if rows else {"error": f"未找到教师：{args['name']}"}

        elif name == "get_student_info":
            rows = query(
                "SELECT name, student_id, class_name, grade, major FROM students WHERE name = %s",
                (args["name"],),
            )
            result = rows[0] if rows else {"error": f"未找到学生：{args['name']}"}

        elif name == "list_teachers":
            dept = args.get("department", "")
            if dept:
                rows = query(
                    "SELECT name, employee_no, department, title FROM teachers WHERE department = %s",
                    (dept,),
                )
            else:
                rows = query("SELECT name, employee_no, department, title FROM teachers")
            result = rows

        elif name == "list_students":
            class_name = args.get("class_name", "")
            grade = args.get("grade", 0)
            if class_name and grade:
                rows = query(
                    "SELECT name, student_id, class_name, grade, major FROM students WHERE class_name = %s AND grade = %s",
                    (class_name, grade),
                )
            elif class_name:
                rows = query(
                    "SELECT name, student_id, class_name, grade, major FROM students WHERE class_name = %s",
                    (class_name,),
                )
            elif grade:
                rows = query(
                    "SELECT name, student_id, class_name, grade, major FROM students WHERE grade = %s",
                    (grade,),
                )
            else:
                rows = query("SELECT name, student_id, class_name, grade, major FROM students")
            result = rows

        else:
            result = {"error": f"未知工具：{name}"}

    except Exception as e:
        result = {"error": str(e)}

    return json.dumps(result, ensure_ascii=False, default=str)


# ── 聊天主循环 ────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """你是一个学校信息查询助手，可以帮用户查询教师和学生的信息。
你有以下能力：
- 根据姓名查询教师的工号、院系、职称、邮箱
- 根据姓名查询学生的学号、班级、年级、专业
- 列出某个院系的所有教师
- 列出某个班级或年级的所有学生

请用友好、简洁的方式回答用户的问题。如果查询结果为空，告知用户未找到相关信息。"""


def chat_once(messages: list) -> str:
    """发送一轮对话，自动处理 Function Calling，返回最终文本回复"""
    while True:
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
        )
        msg = response.choices[0].message

        # 没有工具调用 → 直接返回文本
        if not msg.tool_calls:
            return msg.content

        # 有工具调用 → 执行工具，把结果追加进消息历史，继续循环
        messages.append(msg)  # assistant 消息（含 tool_calls）

        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments)
            print(f"  [调用工具] {tc.function.name}({args})")
            result = execute_tool(tc.function.name, args)
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result,
            })
        # 继续循环，让模型根据工具结果生成最终回答


def main():
    print("=" * 50)
    print("  学校信息查询系统（豆包 AI 驱动）")
    print("  输入 quit 或 exit 退出")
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
            reply = chat_once(messages)
            print(f"\nAI: {reply}")
            # 把最终回复也加入历史，支持多轮对话
            messages.append({"role": "assistant", "content": reply})
        except Exception as e:
            print(f"\n[错误] {e}")
            # 出错时移除刚才加入的 user 消息，避免历史污染
            messages.pop()


if __name__ == "__main__":
    main()
