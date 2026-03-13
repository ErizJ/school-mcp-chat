# school-mcp-chat

用自然语言聊天方式查询学校数据库，由豆包大模型驱动。

## 项目结构

```
school-mcp-chat/
├── .env.example     # 配置模板，复制为 .env 并填写
├── requirements.txt
├── db.py            # 数据库连接工具
├── init_db.py       # 建表 + 插入示例数据
├── chat.py          # 命令行聊天（豆包 API + Function Calling）
└── mcp_server.py    # MCP Server（供 Claude Desktop 接入）
```

---

## 快速开始

### 第一步：安装依赖

```bash
cd school-mcp-chat
pip install -r requirements.txt
```

### 第二步：配置环境变量

```bash
cp .env.example .env
```

用任意编辑器打开 `.env`，填写以下两项：

| 字段 | 说明 |
|------|------|
| `ARK_API_KEY` | 豆包 API Key，在 [火山引擎控制台](https://console.volcengine.com/ark) 获取 |
| `ARK_MODEL` | 推理接入点 ID 或模型名，例如 `doubao-pro-4k` |
| `DB_PASSWORD` | 本地 MySQL root 密码 |

### 第三步：初始化数据库

```bash
python init_db.py
```

输出 `✅ 数据库 [school_db] 初始化完成` 即成功。

### 第四步：启动聊天

```bash
python chat.py
```

---

## 对话示例

```
你: 张伟老师的工号是多少？
  [调用工具] get_teacher_info({'name': '张伟'})

AI: 张伟老师的工号是 T20240001，他在计算机学院担任教授。

你: 王小明的学号是什么？
  [调用工具] get_student_info({'name': '王小明'})

AI: 王小明的学号是 S20240101，目前就读于计算机2401班，2024级，专业是计算机科学与技术。

你: 计算机学院有哪些老师？
  [调用工具] list_teachers({'department': '计算机学院'})

AI: 计算机学院目前有以下教师：
  1. 张伟 - 工号 T20240001，教授
  2. 王强 - 工号 T20240003，讲师

你: 2024级有哪些学生？
  [调用工具] list_students({'grade': 2024})

AI: 2024级共有 4 位学生：...
```

---

## Claude Desktop 接入（可选）

如果你想在 Claude Desktop 里直接对话，可以接入 MCP Server：

**1. 找到 Claude Desktop 配置文件**

macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`

**2. 添加以下内容**

```json
{
  "mcpServers": {
    "school-db": {
      "command": "python",
      "args": ["/Users/tal/Downloads/school-mcp-chat/mcp_server.py"],
      "env": {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "3306",
        "DB_USER": "root",
        "DB_PASSWORD": "你的MySQL密码",
        "DB_NAME": "school_db"
      }
    }
  }
}
```

**3. 完全退出并重新打开 Claude Desktop**

左下角出现 🔨 工具图标即接入成功，之后直接在 Claude Desktop 里提问即可。

---

## 扩展说明

### 豆包 ARK_MODEL 填什么？

- 去 [火山引擎 > 方舟 > 在线推理](https://console.volcengine.com/ark/region:ark+cn-beijing/endpoint) 创建一个推理接入点
- 接入点 ID 格式类似 `ep-20240611222555-xxxxx`，填入 `ARK_MODEL`
- 或者直接填模型名称如 `doubao-pro-4k`（需账号已开通对应模型权限）

### 如何添加更多查询能力？

在 `chat.py` 的 `TOOLS` 列表里新增工具定义，并在 `execute_tool()` 函数里添加对应的执行逻辑即可。
