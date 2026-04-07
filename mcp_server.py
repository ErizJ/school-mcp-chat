"""
MCP Server —— 供 Claude Desktop 使用

配置方式见 README.md 的「Claude Desktop 接入」章节。
启动方式（通常由 Claude Desktop 自动调用）：
    python mcp_server.py
"""
from mcp.server.fastmcp import FastMCP
from db import query

mcp = FastMCP("SchoolDB")


@mcp.tool()
def get_teacher_info(name: str) -> dict:
    """
    根据教师姓名查询工号、院系、职称、邮箱。
    参数:
        name: 教师姓名，如 "张伟"
    """
    rows = query(
        "SELECT name, employee_no, department, title, email FROM teachers WHERE name = %s",
        (name,),
    )
    if rows:
        return rows[0]
    return {"error": f"未找到教师：{name}"}


@mcp.tool()
def get_student_info(name: str) -> dict:
    """
    根据学生姓名查询学号、班级、年级、专业。
    参数:
        name: 学生姓名，如 "王小明"
    """
    rows = query(
        "SELECT name, student_id, class_name, grade, major FROM students WHERE name = %s",
        (name,),
    )
    if rows:
        return rows[0]
    return {"error": f"未找到学生：{name}"}


@mcp.tool()
def list_teachers(department: str = "") -> list:
    """
    列出所有教师，可按院系筛选。
    参数:
        department: 院系名称，留空则返回全部
    """
    if department:
        return query(
            "SELECT name, employee_no, department, title FROM teachers WHERE department = %s",
            (department,),
        )
    return query("SELECT name, employee_no, department, title FROM teachers")


@mcp.tool()
def list_students(class_name: str = "", grade: int = 0) -> list:
    """
    列出所有学生，可按班级或年级筛选。
    参数:
        class_name: 班级名称，留空则不限
        grade: 年级（如 2024），0 则不限
    """
    if class_name and grade:
        return query(
            "SELECT name, student_id, class_name, grade, major FROM students WHERE class_name = %s AND grade = %s",
            (class_name, grade),
        )
    if class_name:
        return query(
            "SELECT name, student_id, class_name, grade, major FROM students WHERE class_name = %s",
            (class_name,),
        )
    if grade:
        return query(
            "SELECT name, student_id, class_name, grade, major FROM students WHERE grade = %s",
            (grade,),
        )
    return query("SELECT name, student_id, class_name, grade, major FROM students")


if __name__ == "__main__":
    mcp.run(transport="stdio")
