# Discord LLM Bot (DCchat)

[English](./README.md) | 中文

![Python 3.12+](https://img.shields.io/badge/Python-3.12+-blue.svg?logo=python&logoColor=white) ![discord.py](https://img.shields.io/badge/discord.py-blue.svg?logo=discord&logoColor=white) ![LiteLLM](https://img.shields.io/badge/LiteLLM-green.svg) ![ChromaDB](https://img.shields.io/badge/ChromaDB-orange.svg) ![SQLite](https://img.shields.io/badge/aiosqlite-lightgrey.svg?logo=sqlite&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-Supported-blue?logo=docker&logoColor=white)

DCchat 是一个基于 [LiteLLM](https://github.com/BerriAI/litellm) 构建的轻量级、高度可定制的 Discord AI 助手。它支持多轮对话、内置记忆系统（知识库/RAG）、文档阅读功能，并提供完善的频道权限管理。

本项目专注于高性能和低资源占用。通过使用轻量级的文档切片工具和异步处理架构，确保在大文本处理和多人并发时，系统依然流畅稳定，不会导致 Discord 机器人掉线。

---

## 🚀 核心功能

### 🧠 三层记忆系统
1. **短时聊天上下文**：
   - 当你 `@Bot` 提问时，机器人会自动阅读当前频道最近的聊天记录，理解当前的谈话背景。
   - 可以在 `config.yaml` 中修改 `context.history_limit` 来调整机器人回顾的消息数量。
   
2. **碎片化记忆保存**：
   - 对频道里有价值的消息添加特定 Emoji（默认使用 💾），或者右键点击消息选择 **App -> Save to Brain**。
   - 机器人会永久记住这条信息。当以后有人问到相关问题时，它会自动回忆并用于解答。
   
3. **文档知识库**：
   - 通过斜杠命令直接上传 TXT、Markdown 和 PDF 文件。机器人会自动阅读、分段并记住文档中的所有内容。

### 🛡️ 频道控制与权限管理
- **频道黑白名单**：通过 `/channel_allow` 或 `/channel_deny` 命令，灵活设置机器人可以在哪些频道说话，在哪些频道保持安静。
- **自定义冷却时间（防刷屏）**：
  - 可以设置全局默认的提问冷却时间（例如每人间隔 10 秒）。
  - 支持通过 `/channel_cooldown` 为特定频道单独设置冷却（例如：问答频道无冷却，闲聊频道 60 秒冷却）。
- **身份组（Role）权限控制**：使用 `/role_add` 等命令，直接在 Discord 内配置哪些身份组有权向知识库上传文档或保存记忆，防止数据被滥用。无配置时默认为全员开放。
- **服务器数据隔离**：机器人的知识库按服务器（Guild）严格物理隔离。在 A 服务器上传的文档，B 服务器绝对无法访问。

---

## 🛠️ 安装与部署（推荐使用 Docker）

我们强烈推荐使用 Docker Compose 进行部署，只需几个简单步骤即可一键运行：

```bash
# 1. 克隆代码后，复制并配置环境变量
cp .env.example .env

# 编辑 .env 文件，填入你的 DISCORD_TOKEN 和 AI 模型的 API KEY（如 OPENAI_API_KEY）

# 2. 生成运行配置文件
cp config.default.yaml config.yaml

# 编辑 config.yaml，根据里面的中文注释修改你想用的模型、冷却时间和权限设置。

# 3. 启动机器人！
docker compose up -d --build
```
> **关于数据保存：** 
> 启动后，项目目录下会自动生成一个 `data/` 文件夹。里面保存了机器人的设置数据库 (`bot_storage.db`) 和向量知识库 (`chromadb/`)。即使重新构建 Docker 容器，你的数据也安全无恙。

---

## ⚙️ 命令参考大全

### 1. 基础聊天命令
| 命令/操作 | 功能说明 |
|:---|:---|
| **@Bot** `<你想说的话>` | 向机器人提问，它会结合上下文和记忆库进行回答。 |
| 贴上 **💾** Emoji | 将当前消息保存到机器人的永久记忆中。 |
| 右键消息 -> App -> **Save to Brain** | 同上，将指定消息保存到永久记忆中。 |
| `/ping` | 测试网络延迟，检查机器人和 AI 接口是否正常连接。 |

### 2. 知识库管理（需要指定身份组或管理员权限）
所有数据均保存在本地，且按服务器完全隔离。

| 斜杠命令 | 参数 | 功能说明 |
|:---|:---|:---|
| `/upload` | `file` (文件附件) | 上传 `.txt`、`.md` 或 `.pdf` 文档到知识库。 |
| `/docs` | 无 | 查看当前服务器已经上传的所有文档列表。 |
| `/forget` | `doc_id` | 从知识库中完全删除指定的整个文档。 |
| `/memories` | 无 | 查看最近通过 💾 或右键菜单手动保存的记忆片段列表。 |
| `/forget_memory`| `memory_id` | 从知识库中删除一条指定的错存或无效记忆片段。 |
| `/role_add` | `role` (身份组) | 允许特定身份组成员写入知识库。 |
| `/role_remove`| `role` (身份组) | 移除指定身份组的知识库写入权限。 |
| `/role_list` | 无 | 查看当前服务器拥有写入权限的身份组列表。 |

### 3. 频道控制命令（仅限服务器管理员使用）

| 斜杠命令 | 参数 | 功能说明 |
|:---|:---|:---|
| `/channel_allow` | 无 | 允许机器人在当前频道内回复消息。 |
| `/channel_deny` | 无 | 禁止机器人在当前频道内回复消息（完全屏蔽）。 |
| `/channel_list` | 无 | 列出当前服务器所有的频道特殊规则和冷却时间设置。 |
| `/channel_reset` | 无 | 撤销对当前频道的特殊设置，恢复为默认规则。 |
| `/channel_cooldown`| `seconds` (秒) | 为当前频道单独设置提问冷却时间。<br>• `-1`：跟随全局默认设置。<br>• `0`：无冷却，可随时提问。<br>• `60`：本频道所有人每次提问后需等待 60 秒。 |

---

## 🔧 自定义你的 AI 助手 (`prompts.yaml`)
你可以通过修改 `prompts.yaml` 文件，轻松改变机器人的性格和回复风格。

修改其中的 `persona` (人设) 和 `rules` (规则) 字段，让它变成一个幽默的群友、严肃的技术专家或任何你想要的角色。
系统会自动将当前的时间、服务器名称、频道名称和提问者的名字（`{{time}}`, `{{guild}}` 等变量）交给 AI，让它随时清楚自己在和谁、在哪里聊天。
