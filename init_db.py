"""
运行此脚本会：
1. 创建 school_db 数据库（如不存在）
2. 创建 teachers、students 表
3. 插入示例数据

使用方法：
    python init_db.py
"""
import os
import pymysql
from dotenv import load_dotenv

load_dotenv()


def init():
    # 先不指定数据库，用于建库
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        charset="utf8mb4",
    )
    db_name = os.getenv("DB_NAME", "school_db")

    with conn.cursor() as cur:
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` DEFAULT CHARSET utf8mb4")
        cur.execute(f"USE `{db_name}`")

        # ── 教师表 ──────────────────────────────────────────────
        cur.execute("""
            CREATE TABLE IF NOT EXISTS teachers (
                id           INT PRIMARY KEY AUTO_INCREMENT,
                name         VARCHAR(50)  NOT NULL COMMENT '姓名',
                employee_no  VARCHAR(20)  NOT NULL UNIQUE COMMENT '工号',
                department   VARCHAR(100) COMMENT '院系',
                title        VARCHAR(50)  COMMENT '职称',
                email        VARCHAR(100) COMMENT '邮箱'
            ) COMMENT='教师信息表'
        """)

        # ── 学生表 ──────────────────────────────────────────────
        cur.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id          INT PRIMARY KEY AUTO_INCREMENT,
                name        VARCHAR(50) NOT NULL COMMENT '姓名',
                student_id  VARCHAR(20) NOT NULL UNIQUE COMMENT '学号',
                class_name  VARCHAR(50) COMMENT '班级',
                grade       INT         COMMENT '年级',
                major       VARCHAR(100) COMMENT '专业'
            ) COMMENT='学生信息表'
        """)

        # ── 示例教师数据 ────────────────────────────────────────
        teachers = [
            ("张伟",   "T20240001", "计算机学院", "教授",   "zhangwei@school.edu"),
            ("李静",   "T20240002", "数学学院",   "副教授", "lijing@school.edu"),
            ("王强",   "T20240003", "计算机学院", "讲师",   "wangqiang@school.edu"),
            ("陈梅",   "T20240004", "英语学院",   "教授",   "chenmei@school.edu"),
            ("刘洋",   "T20240005", "物理学院",   "副教授", "liuyang@school.edu"),
        ]
        cur.executemany(
            "INSERT IGNORE INTO teachers (name, employee_no, department, title, email) VALUES (%s,%s,%s,%s,%s)",
            teachers,
        )

        # ── 示例学生数据 ────────────────────────────────────────
        students = [
            ("王小明", "S20240101", "计算机2401", 2024, "计算机科学与技术"),
            ("陈雨",   "S20240102", "数学2401",   2024, "数学与应用数学"),
            ("李浩",   "S20240103", "计算机2401", 2024, "计算机科学与技术"),
            ("赵敏",   "S20240201", "英语2402",   2024, "英语"),
            ("孙磊",   "S20230101", "计算机2301", 2023, "软件工程"),
            ("周婷",   "S20230102", "物理2301",   2023, "物理学"),
        ]
        cur.executemany(
            "INSERT IGNORE INTO students (name, student_id, class_name, grade, major) VALUES (%s,%s,%s,%s,%s)",
            students,
        )

    conn.commit()
    conn.close()
    print(f"✅ 数据库 [{db_name}] 初始化完成，教师 {len(teachers)} 条，学生 {len(students)} 条。")


if __name__ == "__main__":
    init()
