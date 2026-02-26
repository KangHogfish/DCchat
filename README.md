# Discord LLM Bot (DCchat)

这是一个基于 [LiteLLM](https://github.com/BerriAI/litellm) 构建的轻量级、高度可定制的 Discord AI 助手。它不仅能进行流畅的多轮对话，还具备**长短时记忆（RAG 知识库）**、**文档级阅读理解**、以及**完善的频道与权限管控机制**。

该项目经历了从纯净骨架到复杂记忆增强架构的五阶段迭代，设计始终保持“轻依赖、高性能”：放弃了笨重的 LlamaIndex，自建了轻量切片器，并将所有本地 CPU 密集的 Embedding 转入异步线程池架构，保证了网关不掉线。

---

## 🚀 核心特性与架构亮点

### 🧠 立体记忆系统
1. **短时上下文回溯（Short-Term Memory）**：
   - 每次 `@Bot` 时，自动向上回溯当前频道的聊天记录作为大模型阅读的上下文。
   - `config.yaml` 中配置 `context.history_limit` 控制回溯行数。
2. **零碎长时记忆（RAG - Snippets）**：
   - 用户只需在任意有价值的消息上添加特定 Emoji（默认 💾），或者右键该消息选择 **App -> Save to Brain**。
   - 消息内容会自动嵌入（Embedding）向量空间并打上标签。下次 @Bot 问相关问题时，它会瞬间调起这段记忆回忆并结合在对话中。
3. **文档知识库（RAG - Documents）**：
   - 提供斜杠命令上传 TXT、Markdown 和 PDF，自动执行重叠感知的高质量段落切片（Chunking）。

### 🛡️ 高级护栏与频道管控
- **双重频道响应控制（可做黑白名单）**：支持 `/channel_allow` / `/channel_deny`。
- **防止恶意刷屏（双重 Cooldown）**：
  - 支持**全局默认用户冷却**。
  - 支持通过 `/channel_cooldown` **单频道覆盖冷却（例如允许问答频道 0CD，但在闲聊区强制 60s CD）**。
- **细粒度角色控制（Admin RBA）**：管理动作（清理知识库、静默频道）自动防御只开放给频道 Admin；上传文档、抓取记忆可通过 `config.yaml` 限制仅仅某些 Discord 身份组（Role）可见，从而保护向量库不被随意污染。

### ⚡ 异步极速并发
- 所有的数据库同步和模型计算都经过 `asyncio.to_thread` 和 `aiosqlite` 精心包装处理，无论是多人并发 `@Bot` 还是大文件在后台计算 Embedding，都不会引起 Discord 客户端响应阻塞或断连（Gateway Timeout）。

---

## 🛠️ 安装与部署（使用 Docker）

推荐通过 Docker Compose 实现包括环境变量、向量库及本地 SQL 库配置的一键拉起和持久化：

```bash
# 1. 克隆后配置环境变量
cp .env.example .env
# 编辑 .env，填入 DISCORD_TOKEN（必填）和你想用的模型供应商的 API KEY（如 OPENAI_API_KEY，或 GEMINI_API_KEY）

# 2. 生成运行配置文件
cp config.default.yaml config.yaml
# 根据里面的注释随心定义，这会覆盖默认配置文件且不会提交到 git。

# 3. 启动！
docker compose up -d --build
```
> **数据怎么留存？** 启动后项目的根目录会生成 `data/` 目录挂载进容器：保存有 `bot_storage.db`（存根和控制表）以及 `chromadb/`（向量库）。重装容器数据不会丢失！

---

## ⚙️ 所有功能与可用命令大全

### 1. 通用日常命令
| 动作/命令 | 用途说明 | 功能域 |
|:---|:---|:---|
| **@Bot** <任何文本> | 触发大模型回答，且会**自动翻阅上面的连麦记录和底层知识库**进行增强回答。 | 基础对话 |
| 贴上 **💾 (Disk) Emoji** | 用户将当前看到的一条含金量很高的消息存入 Bot 脑海中。 | 记忆拾取 |
| 右键消息 -> App -> **Save to Brain** | 同上，将指定消息存入 Bot 长时向量知识库。 | 记忆拾取 |
| `/ping` | 用于日常调试测试大模型 API 连通性，秒回打招呼文案。 | 调试诊断 |

### 2. 长时知识库管理 (需要白名单 Role 或管理员权)
> 所有内容将保存在 `ChromaDB` 与 `SQLite 存根` 的二相结构中管理。

| 斜杠命令 | 参数 | 用途说明 |
|:---|:---|:---|
| `/upload` | `file` (附件) | 向 Bot 上传文档（仅支持 `.txt` `.md` `.pdf`），根据配置尺寸（如 500字一片段）在线程池极速切片并摄取为向量。 |
| `/docs` | 无 | 获取当前已摄入的所有的文件资源名列表、分块数量以及上传人等元信息。 |
| `/forget` | `doc_id` | 将一整份报错或废弃的文档的**所有切片片段**及其它存根从 Bot 记忆中一键抹消，以规避幻觉错误。 |
| `/memories` | 无 | 显示最近通过 `💾` Emoji 或 `Save to Brain` 右键应用手动高光保存的零碎记录单（附带 ID）。 |
| `/forget_memory`| `memory_id` | 提供给管理员的后悔药：输入 ID，将因为手滑点错导致存进去的一条无意义的碎片记录从 ChromaDB 记忆彻底擦除。 |

### 3. 可用性及静默管理 (完全只对 Administrator 开发)
> 该系统是即时热插拔且持久保存至本地 DB 的，无需重启 Bot。

| 斜杠命令 | 参数 | 用途说明 |
|:---|:---|:---|
| `/channel_allow` | 无 | 【白名单/黑名单模式皆适】开放 Bot 在**当前运行此命令的频道**的说话权利。 |
| `/channel_deny` | 无 | 【白名单/黑名单模式皆适】让 Bot 在**当前频道**内像死了/退群了一样（即使被@也绝对不回话）。 |
| `/channel_list` | 无 | 在当前服务器（Guild）内，打印所有的频道定制控制清单、响应策略大纲以及全局冷却现状。 |
| `/channel_reset` | 无 | 重置**本频道**特殊的静默或开启规则，全部走 `config.yaml` 默认模式规则。 |
| `/channel_cooldown`| `seconds` (支持小数) | 独占特色：**针对本频道单独赋予一个回复 CD。**<br/> •传入 `-1`：跟大盘（全局配置的 CD）走。<br/> •传入 `0`：只有本频道大家随便@都不拦截无 CD。<br/> •传入 `60`：本频道的玩家用完后，再来@必须憋 60 秒（有效节约 Token 消耗防刷屏）。 |

---

## 🔧 自定义 Prompt 系统 (`prompts.yaml`)
项目自带 `prompts.yaml`，所有的 LLM “人设”或提示词系统均外挂在此。
核心机制使用了类似 React 中的占位渲染，可以在 `system_prompt` 或各子提示语段预设如：`{{guild_name}}`、`{{channel_name}}`、`{{username}}`、`{{bot_name}}` 以及最关键的 `{{rag_context}}`！
如果您想要修改 AI 的性格、让它扮演猫娘或者严格的技术专家，只要重启容器前修改该文件即可。

## 架构说明与依赖栈
- **语言/运行时：** `Python 3.12`
- **框架：** `discord.py`
- **模型路由：** `liteLLM` (只需填 Key，一键抹平 OpenAI/DeepSeek/Gemini/Ollama 等不同模型调用的 API Format 差异。本地还可随意转成 API Server)
- **数据库集：** `aiosqlite` (关系型与存根), `chromadb` (向量语义搜索)
- **文档解析：** `pypdf` + 纯 Python 内置（轻量高可靠方案）
