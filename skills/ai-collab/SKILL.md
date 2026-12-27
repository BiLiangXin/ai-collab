---
name: ai-collab
description: 把当前项目设成由 Claude Code、Google Antigravity 和 ChatGPT 桌面版（Codex）共同推进：共用项目说明和进度，自动记录对方改了什么，并能读到对方的聊天记录。三家里都能用。用户输入 /ai-collab，或说“让 Claude / Antigravity / ChatGPT 也能读这个项目”“和另一个 AI 一起做”“接上 / 更新 / 停用多 AI 协作”时使用。只在用户提出时使用。项目已经装好、只是想看对方改了什么或说了什么时，直接看项目里的 ai_collab/，不需要本技能。
argument-hint: "[项目文件夹] [加上 ChatGPT | 去掉 ChatGPT | 停用]"
---

# 多 AI 协作

在一个项目文件夹里装好 `ai_collab/`（进度、改动日志、各家的聊天记录、Claude 的记忆）和自动记录。全部在本机，不联网。

- **Claude Code 和 Antigravity** 是默认的两家。
- **ChatGPT** 要加 `--chatgpt` 才接。只支持电脑上的 ChatGPT 桌面版：在 Codex 或 Work 里选了这个文件夹的对话。网页版和手机版读不到本地文件夹，这一点要跟用户说清楚。

安装程序负责机械的部分，不会覆盖项目原有的说明和设置。你负责判断的部分：核对预览、写项目说明和进度。

## 先看你是哪一家

这份说明三家通用。下面命令里的 `<技能>` 是这份 SKILL.md 所在的文件夹（在 Claude Code 里是 `${CLAUDE_SKILL_DIR}`），`<文件夹>` 是项目文件夹。都换成实际路径，保留引号。

| 你是 | 怎样运行下面的命令 |
|---|---|
| Claude Code | 用 Bash 工具，安装那一步的超时设为 600000 毫秒 |
| ChatGPT（Codex） | 预览可以直接运行。安装、停用要**申请在沙盒外运行**，因为要写 `.agents/`、`.codex/` 和 Claude 的记忆文件夹；先告诉用户为什么会弹出批准提示 |
| Antigravity | 在终端运行，弹出确认时请用户允许 |

权限不够时，程序会说明原因，并且什么都不改；按提示换一种方式运行，不要手工去补文件。输出是乱码时，读它最后给出的那个 UTF-8 文件。

## 安装或更新

已经装过的项目也走同样的步骤：程序和路径会更新，已有内容保留。移动或改名过文件夹时，同样再装一次。

1. **定文件夹。** 默认用这次对话打开的项目文件夹，用户指定了别的就用那个。如果它看起来只是某个大项目的子文件夹，先问用户装在哪一层，因为以后各家都要打开同一个文件夹。

2. **定接哪几家。** 你自己就是 ChatGPT，或者用户提到 ChatGPT、Codex，就在下面的命令里加 `--chatgpt`。你不是 ChatGPT、第一次安装而用户没提到时，问一句要不要接。更新已经装过的项目时不用问，程序记得上次的选择，也不要自作主张加上。

3. **预览。** 这一步不写文件：

   ```
   python -X utf8 "<技能>/scripts/install.py" "<文件夹>" --check
   ```

   核对“不扫描”和“只记文件名”两项。原始数据、下载的数据包、批量运行结果应该在里面；稿件、代码、说明、汇总表不应该在里面。不合适就在下一步加 `--skip 子文件夹` 或 `--names-only 子文件夹`（可重复；用了哪一项，哪一项就完全以你写的为准）。

4. **安装。** 去掉 `--check` 再运行一次。文件多或对话多的项目，第一次刷新可能要几分钟。输出里的“注意”逐条处理。“平时每次刷新”超过 2 秒时，把文件最多的数据文件夹加进 `ai_collab/config.json` 的 `skip`。

5. **写项目说明和进度。** 输出最后一行列出了要填的文件；没有列出就检查 `ai_collab/STATUS.md` 是否过时。
   - 依据：项目里的 README 和已有说明、`ai_collab/memory_claude/`、`ai_collab/chats/INDEX.md` 里最近几次对话的摘要、最近修改的文件。
   - 只写查得到依据的事实。拿不准的写进 `STATUS.md` 的“等用户决定”，不要猜。
   - 另外几家没看过你和用户的对话。用户反复强调过的要求、已经决定的事、哪些文件不能动，都要写进 `AGENTS.md`；没有这个文件时，写进原有的 `CLAUDE.md`。
   - `AGENTS.md` 和 `CLAUDE.md` 如果是项目原来就有的，改动前先告诉用户要改什么。
   - 中途加上 ChatGPT 时，把项目说明里写着“Claude Code 和 Antigravity 共用”一类的话改成三家；`AGENTS.md` 里 `<!-- ai-collab … -->` 那一段由程序维护，不要改。
   - `AGENTS.md` 不超过 24,000 字节，`STATUS.md` 不超过 60 行。不写密钥、口令和邮箱。

6. **检查。** 在项目文件夹里运行 `python ai_collab/tools/collab.py brief`，应该能看到记录；确认没有 `ai_collab/state/errors.log`；项目是 Git 仓库时，确认 `git status --short` 里没有 `ai_collab/`。

7. **告诉用户**，用平实的话，只说这几件：
   - 项目说明和进度里写了什么，哪几处要他确认；
   - 每一家第一次要做的事，包括现在这一家。都要打开**同一个文件夹**，新开一个对话：
     - Claude Code：不用授权。新的记忆位置从新对话开始生效；
     - Antigravity：新建项目时选这个文件夹，出现 Trust 提示时点 **Trust**；
     - ChatGPT 桌面版（接了才说）：在 Codex 里点“添加新项目” → “使用现有文件夹”；输入框旁出现**“审查钩子”**（Review hooks）时点开，选“全部允许”，也可以在设置的“钩子”页里操作；
   - 在另外两家里发一句“先看项目现状，告诉我下一步该做什么”。之后 `ai_collab/CHANGELOG.md` 最上面出现那一家的记录，就说明接通了；
   - 各家读到的聊天记录和记忆会发给它的公司：Claude 发给 Anthropic，Antigravity 发给 Google，ChatGPT 发给 OpenAI。对话里有不想给出去的内容就先别接。

只对 Claude Code：第一次安装后，这次对话剩下的时间里，记忆写到 `ai_collab/memory_claude/`，不要写到系统提示里的旧位置。

## 去掉 ChatGPT，或全部停用

```
python -X utf8 "<技能>/scripts/install.py" "<文件夹>" --no-chatgpt
python -X utf8 "<技能>/scripts/install.py" "<文件夹>" --off
```

前一条只去掉 ChatGPT，另外两家照常，已经导出的 ChatGPT 对话保留。后一条全部停用：自动记录会去掉，Claude 的记忆放回默认位置，`ai_collab/` 里的记录和项目说明都保留。用户想连记录一起删，等停用完成再移到回收站；先删会丢掉 Claude 的记忆。

## 没有自动记录时

- 先看 `ai_collab/state/errors.log`。
- Antigravity 没有记录，多半是没点 Trust，或者打开的是子文件夹。
- ChatGPT 没有记录，多半是没点“审查钩子”（Review hooks），或者打开的是子文件夹。换了 Python 位置或移动过文件夹、重新安装以后，要再点一次。它的对话即使没有自动记录，也会在别家下次刷新时补进来。
- Claude 没有记录，多半是对话在安装之前就开着，新开一个再看。
- 在 Git 工作副本（`.claude/worktrees/`）或子文件夹里开的 Claude 对话不会实时记录，等下次在主文件夹开对话时一起补上。
- Python 换了位置或文件夹改过名，重新安装一次。

## 更新或修改这个技能

技能的原件在 GitHub：https://github.com/BiLiangXin/ai-collab 。三家客户端里的都是它的副本，各项目里的 `ai_collab/tools/collab.py` 又是技能里 `scripts/collab.py` 的副本。所以更新技能不会影响正在进行的项目，要在那个项目里再运行一次 `/ai-collab` 才会换成新版。

更新：把仓库下载到一个临时文件夹，再运行其中的 `clients.py`，它会把三家客户端里的技能一起换成新版：

```
git clone https://github.com/BiLiangXin/ai-collab "<临时文件夹>"
python -X utf8 "<临时文件夹>/skills/ai-collab/scripts/clients.py"
```

修改：在下载下来的那份上改，不要直接改客户端里的副本。改完运行 `scripts/` 里的三个 `test_*.py`，都通过、并且用户同意后再推送，然后运行 `clients.py`。
