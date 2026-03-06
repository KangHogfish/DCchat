# Discord LLM Bot (DCchat)

English | [中文](./README_zh.md)

![Python 3.12+](https://img.shields.io/badge/Python-3.12+-blue.svg?logo=python&logoColor=white) ![discord.py](https://img.shields.io/badge/discord.py-blue.svg?logo=discord&logoColor=white) ![LiteLLM](https://img.shields.io/badge/LiteLLM-green.svg) ![ChromaDB](https://img.shields.io/badge/ChromaDB-orange.svg) ![SQLite](https://img.shields.io/badge/aiosqlite-lightgrey.svg?logo=sqlite&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-Supported-blue?logo=docker&logoColor=white)

DCchat is a lightweight, highly customizable Discord AI assistant powered by [LiteLLM](https://github.com/BerriAI/litellm). It supports multi-turn conversations, a built-in memory system (RAG), document reading, and robust channel access controls.

Designed for performance and low resource usage, DCchat uses a custom lightweight document chunker and async processing to ensure the bot remains responsive and never disconnects from Discord, even during heavy workloads.

---

## 🚀 Features

### 🧠 Three-Tier Memory System
1. **Short-Term Context**: 
   - When you `@Bot`, it automatically reads recent messages in the channel to understand the current conversation.
   - The number of messages it reads can be adjusted in `config.yaml` (`context.history_limit`).
   
2. **Saved Memories (Snippets)**:
   - React to any valuable message with a specific emoji (💾 by default) or right-click a message and select **App -> Save to Brain**.
   - The bot will permanently remember this message. When someone asks a related question later, the bot will automatically recall and use this information.
   
3. **Document Knowledge Base**:
   - Use slash commands to upload TXT, Markdown, or PDF files. The bot will automatically read, chunk, and remember the contents of these documents.

### 🛡️ Channel Control & Permissions
- **Channel Allow/Deny Lists**: Use `/channel_allow` or `/channel_deny` to decide exactly which channels the bot is allowed to speak in. 
- **Anti-Spam Cooldowns**:
  - Set a global cooldown (e.g., users must wait 10 seconds between questions).
  - Override cooldowns per channel using `/channel_cooldown` (e.g., set a 0-second cooldown in `#help` but a 60-second cooldown in `#general`).
- **Role-Based Access**: Manage which Discord Server Roles can upload documents or save memories directly within Discord using the `/role_add` and `/role_remove` commands, keeping your bot's knowledge base clean and safe from abuse.
- **Server Isolation**: Knowledge bases are strictly isolated per server (Guild). Documents uploaded in Server A cannot be accessed from Server B. 

---

## 🛠️ Installation (Docker)

We highly recommend using Docker Compose for a simple, one-click deployment that includes everything you need.

```bash
# 1. Clone the repository and set up environment variables
cp .env.example .env

# Edit .env to add your DISCORD_TOKEN and API Keys (e.g., OPENAI_API_KEY)

# 2. Set up the bot configuration
cp config.default.yaml config.yaml

# Edit config.yaml to customize the bot's behavior (models, cooldowns, roles).

# 3. Start the bot!
docker compose up -d --build
```
> **Where is my data saved?** 
> After starting, a `data/` folder is created in your project directory. This folder contains your `bot_storage.db` (settings database) and `chromadb/` (vector knowledge base). Your data is safe even if you rebuild the Docker container.

---

## ⚙️ Commands Reference

### 1. General Commands
| Command | Description |
|:---|:---|
| **@Bot** `<your message>` | Ask the bot a question. It will read recent chat history and its knowledge base to reply. |
| React with **💾** | Save a specific message to the bot's permanent memory. |
| Right Click -> App -> **Save to Brain** | Same as above, saves the message to permanent memory. |
| `/ping` | Test if the bot and the AI API are connected and working properly. |

### 2. Knowledge Base Commands (Requires Admin or specific Role)
All knowledge is saved locally and isolated by server.

| Command | Parameters | Description |
|:---|:---|:---|
| `/upload` | `file` | Upload a `.txt`, `.md`, or `.pdf` file to the bot's knowledge base. |
| `/docs` | None | List all documents currently stored in the server's knowledge base. |
| `/forget` | `doc_id` | Completely remove a specific document from the knowledge base. |
| `/memories` | None | View a list of recent messages saved via the 💾 emoji or right-click menu. |
| `/forget_memory`| `memory_id` | Delete a specific saved message from the knowledge base. |
| `/role_add` | `role` | Allow a specific Discord Role to write to the knowledge base. |
| `/role_remove` | `role` | Remove write permissions for a specific role. |
| `/role_list` | None | View all roles that currently have write permissions. |

### 3. Channel Management (Requires Administrator)

| Command | Parameters | Description |
|:---|:---|:---|
| `/channel_allow` | None | Allow the bot to respond in the current channel. |
| `/channel_deny` | None | Prevent the bot from responding in the current channel (will ignore all @ mentions). |
| `/channel_list` | None | Show all channel rules and cooldown configurations for the current server. |
| `/channel_reset` | None | Reset the current channel to the default settings defined in `config.yaml`. |
| `/channel_cooldown`| `seconds` | Set a specific cooldown for the current channel. <br>• `-1`: Use the global default cooldown.<br>• `0`: No cooldown.<br>• `60`: Users must wait 60 seconds between questions. |

---

## 🔧 Customizing the AI Persona (`prompts.yaml`)
You can easily change how the AI behaves by editing the `prompts.yaml` file. 

Edit the `persona` and `rules` sections to make the bot act like a helpful assistant, a technical expert, or even a specific character. The bot automatically injects contextual variables like `{{time}}`, `{{guild}}`, and `{{username}}` into the prompt so the AI always knows where it is and who it is talking to.
