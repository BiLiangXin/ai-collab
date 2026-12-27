# ai-collab

让 **Claude Code**、**Google Antigravity** 和 **ChatGPT 桌面版（Codex）** 在同一个项目文件夹里接力工作。在哪一家输入 `/ai-collab` 都能开启。

*An agent skill that lets Claude Code, Google Antigravity and the ChatGPT desktop app (Codex) work on the same project folder: shared instructions and status, an automatic change log, and each other's chat history. Instructions are in Chinese.*

开启以后：

- 三家共用一份项目说明和进度，换一家接着做，不用从头解释；
- 自动记下谁在什么时候改了哪些文件、为什么改，Word 里的文字、高亮、修订和批注也能逐处看到；
- 每一家都能读到另外几家和你的聊天记录；
- 你自己手动改的文件也会记下来。

全部记录都在你的电脑上，放在项目的 `ai_collab/` 文件夹里。

## 安装

需要 Windows、Python 3.9 以上和 Git，以及三家客户端里的至少两家。

**一次装进三家（推荐）。** 在 PowerShell 里依次运行：

```powershell
git clone https://github.com/BiLiangXin/ai-collab "$env:TEMP\ai-collab"
```

```powershell
python -X utf8 "$env:TEMP\ai-collab\skills\ai-collab\scripts\clients.py"
```

它会找到这台电脑上已有的客户端，把技能分别放进它们的个人技能文件夹，不碰别的技能和设置。

**或者让 AI 来装。** 在任意一家里说：

> 请按 https://github.com/BiLiangXin/ai-collab 的说明，把 ai-collab 技能装进这台电脑上的客户端。

> [!NOTE]
> 给 AI：运行上面两条命令即可。在 ChatGPT（Codex）里，第二条要申请在沙盒外运行，因为技能文件夹在项目以外。权限不够时程序什么都不会改。不要手工复制文件。

| 客户端 | 技能放在 |
|---|---|
| Claude Code | `~/.claude/skills/ai-collab` |
| ChatGPT 桌面版 | `~/.agents/skills/ai-collab` |
| Antigravity | `~/.gemini/config/skills/ai-collab` |

## 使用

1. 在任意一家里打开项目文件夹，输入 `/ai-collab`。在 ChatGPT 里，输入 `/` 后从列表里选它，也可以输入 `$ai-collab`。列表里还没有时，重新打开客户端。
2. 它会先预览，再安装，然后根据已有的资料写好项目说明和进度，请你确认。
3. 在另外几家里打开**同一个文件夹**，各授权一次：
   - Antigravity 点 **Trust**；
   - ChatGPT 桌面版点“审查钩子”（Review hooks） → “全部允许”。
4. 在那一家里发一句：“先看项目现状，告诉我下一步该做什么。”之后 `ai_collab/CHANGELOG.md` 最上面出现它的记录，就说明接通了。

ChatGPT 的网页版和手机版读不到电脑上的文件夹，用不了。

## 隐私

- 程序本身不联网，记录只存在本机。项目是 Git 仓库时，`ai_collab/` 会自动设为不提交。
- AI 读到的内容会发给它的公司：Claude 发给 Anthropic，Antigravity 发给 Google，ChatGPT 发给 OpenAI。接上以后，一家能读到你和另一家的对话。
- 导出对话时会隐去常见格式的密钥、口令和邮箱，但不保证认出所有写法。

## 更新和停用

- **更新技能**：重新运行上面两条命令。先删掉临时文件夹里旧的那份，或换一个文件夹名。
- **更新某个项目**：在那个项目里再输入一次 `/ai-collab`。更新技能本身不会影响正在进行的项目。
- **停用某个项目**：对任意一家说“停用多 AI 协作”。不要直接删除 `ai_collab/`，Claude 在这个项目里的记忆在里面。
- **从客户端里去掉技能**：运行 `clients.py --remove`，已经开启协作的项目不受影响。

## 开发

`skills/ai-collab/` 是技能本身：`SKILL.md` 是给 AI 的步骤，`scripts/install.py` 给项目开启协作，`scripts/collab.py` 是复制到各项目里的记录程序，`scripts/clients.py` 把技能装进客户端。只用 Python 标准库。

改动以后运行三组测试，它们只用临时文件夹，不碰真实项目：

```powershell
python -X utf8 skills/ai-collab/scripts/test_collab.py
```

```powershell
python -X utf8 skills/ai-collab/scripts/test_install.py
```

```powershell
python -X utf8 skills/ai-collab/scripts/test_clients.py
```

只在 Windows 10 上测试过。

## 许可证

[MIT](LICENSE)：可以自由使用和修改，保留署名即可。
