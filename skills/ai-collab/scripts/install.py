# -*- coding: utf-8 -*-
"""把 Claude Code、Antigravity 和 ChatGPT 桌面版的协作设置装进一个项目文件夹（只用 Python 标准库）。

  python install.py <文件夹>            安装；装过的就更新程序、补上缺的文件，不覆盖项目自己的内容
  python install.py <文件夹> --check    只列出会做什么，不写任何文件
  python install.py <文件夹> --chatgpt  同时接入 ChatGPT 桌面版；以后更新时会记住，不用再写。--no-chatgpt 只去掉它
  python install.py <文件夹> --off      停用：去掉全部自动记录，把 Claude 的记忆放回原处，已有记录保留
  --skip 子文件夹、--names-only 子文件夹    可重复，代替自动判断的结果，写进 ai_collab/config.json
"""
import argparse
import collections
import contextlib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True                  # 不在技能文件夹里留下缓存
import collab  # noqa: E402

TEMPLATES = HERE.parent / 'templates'
MARK = 'ai_collab/tools/collab.py'
FLAGS = ['-X', 'utf8', '-I', '-S']
# 程序被删掉时安静地跳过。直接运行不存在的文件会返回 2，Claude 当成“拦下这条消息”，用户就一句话也发不出去
RUN = "import os,runpy,sys;sys.argv=sys.argv[1:];os.path.exists(sys.argv[0]) and runpy.run_path(sys.argv[0],run_name='__main__')"
CLAUDE_EVENTS = {'SessionStart': ('start', 60), 'UserPromptSubmit': ('prompt', 30), 'Stop': ('stop', 60),
                 'StopFailure': ('stop', 60), 'Interrupt': ('stop', 30)}
AGY_EVENTS = {'SessionStart': ('start', 60), 'PreInvocation': ('prompt', 30), 'Stop': ('stop', 60)}
GPT_EVENTS = {'SessionStart': ('start', 60), 'UserPromptSubmit': ('prompt', 30), 'Stop': ('stop', 60), 'Interrupt': ('stop', 3)}
AGY_LIMIT = 24_000                              # Antigravity 每个规则文件最多载入的字节数
MAX_FILES, MAX_TEXT = 30_000, 100_000_000       # 每次刷新要看的文件数、要比较内容的文字总量
DATA = re.compile(r'^(raw|data|datasets?|runs|wandb|mlruns|checkpoints?)$|^(raw|data)[_ -]|[_ -](raw|data)$|^原始|数据(集|包|库)?$', re.I)

# 说明里随伙伴变化的几处：前一个是只有 Claude 和 Antigravity，后一个是加上 ChatGPT
WORDS = {
    'count': ('两个', '三个'), 'title': ('双', '多'),
    'partners': ('Claude Code 和 Antigravity', 'Claude Code、Antigravity 和 ChatGPT'),
    'others': ('Antigravity', 'Antigravity 和 ChatGPT'),
    'autoload': ('这份文件两边都会自动载入', '这份文件 Claude Code 和 Antigravity 会自动载入，ChatGPT 开工前要自己读'),
    'gpt_agent': ('', '，ChatGPT 用 `--agent chatgpt`'),
    'gpt_privacy': ('', 'ChatGPT 读到的内容会发给 OpenAI。'),
    'gpt_steps': ('', '''
### 在 ChatGPT 里使用

只有**电脑上的 ChatGPT 桌面版**能读写这个文件夹，网页版和手机版不行。

1. 打开 ChatGPT 桌面版，进入 Codex，点“添加新项目” → “使用现有文件夹”，选 `{folder}`（同样选最外层），在里面新开对话。用 Work 时也要先选这个文件夹。
2. 输入框旁出现“审查钩子”（Review hooks）时点开，选“全部允许”；也可以在设置的“钩子”页里操作。不点也能读说明和聊天记录，但不会自动记录它的改动。
3. 发一句：“先看项目现状，告诉我下一步该做什么。”

之后 CHANGELOG.md 最上面出现 ChatGPT 的记录，就说明接通了。
'''),
}
# ChatGPT 只会自动读 AGENTS.md，不能引用别的文件，所以要在那里写明先读什么
BLOCK = re.compile(r'(?:\r?\n)?<!-- ai-collab 开始.*?<!-- ai-collab 结束 -->(?:\r?\n)?', re.S)
POINTER = '''<!-- ai-collab 开始：由 ai-collab 技能写入，更新时会替换这一段 -->
## 和其他 AI 协作

这个项目由 Claude Code、Antigravity 和 ChatGPT 共同推进。开工前先读全{claude_md} `ai_collab/RULES.md`（协作方法）和 `ai_collab/STATUS.md`（当前进度和占用）。
<!-- ai-collab 结束 -->'''

RULE_CLAUDE = '''这个项目由 {partners} 共同推进。下面三份文件两边共用，没有自动显示出来的先自己读：
`ai_collab/RULES.md`（协作方法）、`ai_collab/STATUS.md`（当前进度和占用）、`AGENTS.md`（项目说明，可能没有）。

@../../ai_collab/RULES.md

@../../ai_collab/STATUS.md

@../../AGENTS.md

本项目的记忆文件夹是 `{memory}`，索引是其中的 `MEMORY.md`，读写都在这里，不要用默认位置。
'''
RULE_AGY = '''---
trigger: always_on
description: Claude Code 和 Antigravity 的协作方法、当前进度和文件占用情况
---

这个项目由 {partners} 共同推进。下面两份文件两边共用，没有自动显示出来的先自己读：
`ai_collab/RULES.md`（协作方法）、`ai_collab/STATUS.md`（当前进度和占用）。

@[协作方法](../../ai_collab/RULES.md)

@[当前状态](../../ai_collab/STATUS.md)
'''
RULE_AGY_CLAUDE_MD = '''---
trigger: always_on
description: 项目说明，与 Claude Code 共用
---

下面是 `{path}` 的内容。超过 24,000 字节时只显示前面一部分，请自己打开文件读完。

@[项目说明](../../{path})
'''


LINES = []


def say(text=''):
    LINES.append(str(text))
    print(text)


# ---------------------------------------------------------------- 检查和判断

def boxed():
    """是不是在 ChatGPT 的沙盒里运行。那里写不了 .agents、.codex 和项目以外的文件夹，用户的个人文件夹也可能是另一个。"""
    return any(k in os.environ for k in ('SBX_NONET_ACTIVE', 'CODEX_SANDBOX', 'CODEX_SANDBOX_NETWORK_DISABLED'))


def locked(folders):
    """在要写的每个文件夹里试建一个临时文件，返回写不进去的。不留痕迹。"""
    bad = []
    for d in folders:
        made = [d, *d.parents][:next(i for i, p in enumerate([d, *d.parents]) if p.exists())]
        try:
            d.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix='.ai-collab-', dir=d)
            os.close(fd)
            os.unlink(name)
        except OSError:
            bad.append(d)
        for p in made:                          # 只删自己刚建的空文件夹
            with contextlib.suppress(OSError):
                p.rmdir()
    return bad


def refuse(root):
    """不该装的位置，返回原因。"""
    home = Path.home()
    if not root.is_dir():
        return '找不到这个文件夹。'
    if root == root.parent or home.is_relative_to(root) or root in (home / n for n in ('Desktop', 'Documents', 'Downloads', '桌面')):
        return '范围太大，请指定具体的项目文件夹。'
    if any(root.is_relative_to(home / n) for n in ('.claude', '.gemini', '.codex', 'AppData')):
        return '这是程序自己的文件夹，不是项目。请先在 Claude 里打开项目文件夹。'
    if '.claude/worktrees/' in root.as_posix():
        return f"这是 Git 的临时工作副本，请装在主文件夹：{root.as_posix().partition('/.claude/worktrees/')[0]}"
    for p in root.parents:
        if (p / MARK).exists():
            return f'上级文件夹 {p} 已经装过，直接打开那个文件夹就行。'
    return ''


def base_python():
    """钩子要用一个不会随项目删掉的 Python，所以从虚拟环境退回到它的基础环境。"""
    p = Path(sys.base_prefix)
    if p.parent.name == 'envs':                 # conda 的子环境
        p = p.parent.parent
    return next(x for x in (p / 'python.exe', p / 'bin' / 'python3', Path(sys.executable)) if x.exists())


def drop(weight, folder):
    n = weight.get(folder, 0)
    for k in list(weight):
        if k.startswith(folder):
            del weight[k]
        elif folder.startswith(k):
            weight[k] -= n


def heaviest(weight, limit):
    """总量超过上限时挑出最该排除的文件夹：从上往下，哪个子文件夹占一半以上就往里走，走不动了就选它，直到不超上限。"""
    out = []
    while weight[''] > limit:
        here = ''
        while True:
            kids = [k for k in weight if k.startswith(here) and k[len(here):].count('/') == 1]
            top = max(kids, key=weight.get, default='')
            if not top or here and weight[top] * 2 < weight[here]:
                break
            here = top
        if not weight.get(here) or not here:     # 文件都直接放在根目录，没有可以整个排除的文件夹
            break
        drop(weight, here)
        out = [x for x in out if not x.startswith(here)] + [here]      # 后来选中上级的，下级就不用再列
    return out


def survey(root):
    """数一遍文件。返回（文件总数，建议不扫描的文件夹，建议只记文件名的文件夹，各文件夹的文件数）。"""
    files, text = collections.Counter({'': 0}), collections.Counter({'': 0})
    for r, e in collab.walk(str(root), (), {'repos': [], 'blocked': []}):
        size = e.stat().st_size if os.path.splitext(r)[1].lower() in collab.TEXT_EXT else 0
        parts = r.split('/')
        for i in range(len(parts)):
            k = ''.join(x + '/' for x in parts[:i])
            files[k] += 1
            text[k] += size if size <= collab.MAX_TEXT else 0
    left = dict(files)
    skip = heaviest(left, MAX_FILES)
    names = []
    for k in sorted(left):                       # 先按名字认出原始数据，再按总量补
        if k.count('/') in (1, 2) and DATA.search(k.split('/')[-2]) and not k.startswith(tuple(names)):
            names.append(k)
    for k in skip + names:
        drop(text, k)
    return files[''], skip, names + heaviest(text, MAX_TEXT), files


def read_json(path):
    text = path.read_text(encoding='utf-8-sig') if path.exists() else ''
    try:
        d = json.loads(text) if text.strip() else {}
    except ValueError:
        d = None
    if not isinstance(d, dict):
        sys.exit(f'没有改动任何文件：{path} 不是有效的 JSON，请先修好它。')
    return d


def strip(settings):
    """去掉本工具以前写入 Claude 设置的内容，保留其他设置。"""
    hooks = settings.get('hooks') or {}
    for event in list(hooks):
        hooks[event] = [g for g in hooks[event] if MARK not in json.dumps(g, ensure_ascii=False).replace('\\\\', '/')]
        if not hooks[event]:
            del hooks[event]
    if not hooks:
        settings.pop('hooks', None)
    if settings.get('autoMemoryDirectory', '').replace('\\', '/').endswith('/ai_collab/memory_claude'):
        del settings['autoMemoryDirectory']
    return settings


def fill(text, gpt, **more):
    """填好说明模板里的空。"""
    for k, v in WORDS.items():
        text = text.replace('{' + k + '}', v[bool(gpt)])
    for k, v in more.items():
        text = text.replace('{' + k + '}', str(v))
    return text


# ---------------------------------------------------------------- 写文件

class Job:
    def __init__(self, root, check):
        self.root, self.check, self.hub = root, check, root / 'ai_collab'
        self.stamp = f'{dt.datetime.now():%Y%m%d_%H%M%S}'
        self.done, self.notes = collections.defaultdict(list), []

    def ready(self, *folders):
        """动手之前先确认每个地方都写得进去，免得只装到一半。"""
        bad = [] if self.check else locked([self.hub, self.root / '.claude' / 'rules', self.root / '.agents' / 'rules', *folders])
        if bad:
            sys.exit('没有改动任何文件：这些位置写不进去：' + '、'.join(self.show(x) for x in bad)
                     + '。在 ChatGPT 里要申请在沙盒外运行这条命令；在 Antigravity 里要请用户允许这条命令。')

    def show(self, path):
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)

    def backup(self, path):
        to = self.hub / 'state' / 'backup' / self.stamp / (self.show(path) if path.is_relative_to(self.root) else path.name)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, to)

    def write(self, path, text):
        """内容相同就不动；要改已有的文件，先留一份原件。"""
        old = path.read_text(encoding='utf-8-sig') if path.exists() else None
        if old == text:
            return
        self.done['新建' if old is None else '更新'].append(self.show(path))
        if not self.check:
            if old is not None:
                self.backup(path)
            collab.write(path, text)

    def write_json(self, path, d):
        """设置没变就不重写，免得改掉用户自己的排版；清空了就删掉文件。"""
        if not d:
            self.remove(path)
        elif not path.exists() or read_json(path) != d:
            self.write(path, json.dumps(d, ensure_ascii=False, indent=2) + '\n')

    def create(self, path, template, gpt):
        """只在没有时建立，交给 AI 填写。"""
        if path.exists():
            self.done['保留'].append(self.show(path))
        else:
            self.write(path, fill((TEMPLATES / template).read_text(encoding='utf-8'), gpt, name=self.root.name, date=dt.date.today()))

    def pointer(self, path, block):
        """在项目自己的说明末尾加上（或换掉、去掉）一段指路的话，其余内容一个字节都不动。"""
        old = path.read_bytes().decode('utf-8') if path.exists() else ''
        nl = '\r\n' if '\r\n' in old else '\n'
        rest = BLOCK.sub('', old)
        new = rest + (nl if rest else '') + block.replace('\n', nl) + nl if block else rest
        if new == old:
            return
        if not new:
            return self.remove(path)
        self.done['更新' if old else '新建'].append(self.show(path) + ('（末尾加了一段指路的话）' if block and old else ''))
        if not self.check:
            if old:
                self.backup(path)
            collab.write(path, '')
            path.write_bytes(new.encode('utf-8'))

    def copy(self, src, to):
        self.done['新建' if not to.exists() else '更新'].append(self.show(to))
        if not self.check:
            if to.exists():
                self.backup(to)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, to)

    def remove(self, path):
        if path.exists():
            self.done['删除'].append(self.show(path))
            if not self.check:
                self.backup(path)
                path.unlink()


# ---------------------------------------------------------------- 记忆

def old_memory():
    return collab.CLAUDE / collab.claude_folder() / 'memory'


def is_pointer(line):
    return 'ai_collab' in line and 'memory_claude' in line


def memory_in(job):
    """把 Claude 默认位置里属于本项目的记忆复制进来。默认位置可能和别的项目共用，所以按写下它的会话来分。"""
    old, new = old_memory(), job.hub / 'memory_claude'
    if not job.check:
        new.mkdir(parents=True, exist_ok=True)
    others = sorted({c for c in map(collab.cwd_of, old.parent.glob('*.jsonl')) if c and not collab.inside(c)})
    if others:
        job.notes.append(f"Claude 原来把本项目和这些文件夹的记忆混放在一起，装好后就分开了：{'、'.join(others)}")
    foreign, unsure, copied = [], [], []
    for f in sorted(x for x in old.rglob('*') if x.is_file() and x.name != 'MEMORY.md'):
        r = f.relative_to(old).as_posix()
        origin = re.search(r'originSessionId:\s*([\w-]{8,})', f.read_text(encoding='utf-8', errors='replace'))
        source = next(collab.CLAUDE.glob(f'*/{origin.group(1)}.jsonl'), None) if origin else None
        cwd = collab.cwd_of(source) if source else ''
        if cwd and not collab.inside(cwd):
            foreign.append(r)
            continue
        if others and not cwd:
            unsure.append(r)
        if not (new / r).exists() or f.stat().st_mtime > (new / r).stat().st_mtime + 2:
            job.copy(f, new / r)
            copied.append(r)
    if foreign:
        job.notes.append(f"这些记忆是别的项目写的，留在原处：{'、'.join(foreign)}")
    if unsure:
        job.notes.append(f"看不出这些记忆是哪个项目写的，已经带进来，请核对：{'、'.join(unsure)}")

    index, target = old / 'MEMORY.md', new / 'MEMORY.md'
    lines = index.read_text(encoding='utf-8-sig').splitlines() if index.exists() else []
    theirs = [x for x in lines if any(f'({r})' in x for r in foreign)]
    mine = [x for x in lines if x not in theirs and not is_pointer(x)]
    have = target.read_text(encoding='utf-8-sig').splitlines() if target.exists() else []
    if have:                                     # 重装：只补新带进来的，同一个文件只留一行
        mine = [x for x in mine if any(f'({r})' in x for r in copied)]
        have = [x for x in have if not any(f'({r})' in x and any(f'({r})' in y for y in mine) for r in copied)]
    have += mine
    if have:
        job.write(target, '\n'.join(have).strip('\n') + '\n')
    if lines:
        here = f'- `{job.root}` 的记忆从 {dt.date.today()} 起改存在 `{new}`，读写都在那里；这个文件夹里留下的是旧副本。其他项目不要读那边的内容。'
        job.write(index, '\n'.join([next((x for x in lines if is_pointer(x) and str(new) in x), here), *theirs]) + '\n')
    risky = [f.name for f in (new if new.exists() else old).glob('*.md')
             if collab.redact(f.read_text(encoding='utf-8', errors='replace')) != f.read_text(encoding='utf-8', errors='replace')]
    if risky:
        job.notes.append(f"这些记忆里可能有密钥、口令或邮箱，Antigravity 会读到，请检查：{'、'.join(risky)}")


def memory_out(job):
    """停用时放回默认位置，保留那里属于别的项目的条目。"""
    old, new = old_memory(), job.hub / 'memory_claude'
    for f in sorted(x for x in new.rglob('*') if x.is_file() and x.name != 'MEMORY.md'):
        to = old / f.relative_to(new)
        if not to.exists() or to.read_bytes() != f.read_bytes():
            job.copy(f, to)
    lines = (new / 'MEMORY.md').read_text(encoding='utf-8-sig').splitlines() if (new / 'MEMORY.md').exists() else []
    index = old / 'MEMORY.md'
    rest = index.read_text(encoding='utf-8-sig').splitlines() if index.exists() else []
    lines += [x for x in rest if not is_pointer(x) and x not in lines]
    if lines:
        job.write(index, '\n'.join(lines) + '\n')


# ---------------------------------------------------------------- 安装和停用

def install(job, a):
    root, hub, py = job.root, job.hub, base_python()
    shared, local = root / '.claude' / 'settings.json', root / '.claude' / 'settings.local.json'
    hooks, skills, conf = root / '.agents' / 'hooks.json', root / '.agents' / 'skills.json', hub / 'config.json'
    codex = root / '.codex' / 'hooks.json'
    data = {p: read_json(p) for p in (shared, local, hooks, skills, conf, codex)}      # 有坏文件就在动手之前停下
    script = hub / 'tools' / 'collab.py'
    if a.chatgpt is not None:
        data[conf]['chatgpt'] = a.chatgpt
    gpt = data[conf].get('chatgpt')
    if data[conf].get('chatgpt') is False:       # 没接的不用写
        del data[conf]['chatgpt']
    job.ready(*[root / '.codex'] * bool(gpt or codex.exists()), *[old_memory()] * old_memory().exists(), *[root / '.git' / 'info'] * (root / '.git').is_dir())

    total, skip, names, files = survey(root)
    for key, given, auto in (('skip', a.skip, skip), ('names_only', a.names_only, names)):
        if given or key not in data[conf]:       # 命令里写的优先，其次是以前的设置，最后才是自动判断
            data[conf][key] = [x.replace('\\', '/').strip('/ ') for x in given or auto]
            for x in data[conf][key]:
                if not (root / x).is_dir():
                    sys.exit(f'没有安装：找不到子文件夹 {x}')
    job.write_json(conf, {'说明': 'skip：完全不扫描的文件夹；names_only：只记文件名、不比较内容的文件夹。改完立即生效。', **data[conf]})
    say(f'共 {total} 个文件。文件最多的文件夹：' + ('、'.join(f'{k}（{n}）' for k, n in files.most_common(9)[1:]) or '无'))
    say('不扫描：' + ('、'.join(data[conf]['skip']) or '无') + '；只记文件名：' + ('、'.join(data[conf]['names_only']) or '无'))

    job.write(script, (HERE / 'collab.py').read_text(encoding='utf-8'))
    if not job.check:                            # 先确认这个 Python 能运行记录程序，再接上两边的钩子
        r = subprocess.run([str(py), *FLAGS, str(script), '--help'], capture_output=True)
        if r.returncode:
            sys.exit(f"没有接上两边：{py} 不能运行记录程序。\n{r.stderr.decode('utf-8', 'replace')[-1500:]}")

    # 说明文件。项目已经自己写了协作说明的，不再加一份
    claude_md = next((x for x in ('CLAUDE.md', '.claude/CLAUDE.md') if (root / x).exists()), '')
    texts = [(root / x).read_text(encoding='utf-8', errors='replace') for x in ('AGENTS.md', claude_md) if x and (root / x).exists()]
    body = re.sub(r'^@\S+$', '', (root / claude_md).read_text(encoding='utf-8', errors='replace'), flags=re.M).strip() if claude_md else ''
    if any('ai_collab/STATUS.md' in t for t in texts) and not (hub / 'RULES.md').exists():
        job.notes.append('项目自己的说明里已经写了协作方法，所以没有动任何说明文件，只更新了程序和两边的设置。')
    else:
        if len(body) <= 200 and not (root / 'AGENTS.md').exists():        # 只有几行引用的 CLAUDE.md 不算项目说明
            job.create(root / 'AGENTS.md', 'AGENTS.md', gpt)
        for name in ('STATUS.md', 'NOTES.md'):
            job.create(hub / name, name, gpt)
        for name in ('RULES.md', 'README.md'):
            job.write(hub / name, fill((TEMPLATES / name).read_text(encoding='utf-8'), gpt, folder=root))
        job.write(root / '.claude' / 'rules' / 'ai-collab.md', fill(RULE_CLAUDE, gpt, memory=hub / 'memory_claude'))
        job.write(root / '.agents' / 'rules' / 'ai-collab.md', fill(RULE_AGY, gpt))
        if len(body) > 200:
            job.write(root / '.agents' / 'rules' / 'claude-md.md', RULE_AGY_CLAUDE_MD.format(path=claude_md))
        for x in ('AGENTS.md', claude_md):
            if x and (root / x).exists() and (root / x).stat().st_size > AGY_LIMIT:
                job.notes.append(f'{x} 有 {(root / x).stat().st_size:,} 字节，Antigravity 只会自动载入前 {AGY_LIMIT:,} 字节；'
                                 '已在协作方法里要求它自己读完全文，精简到这个大小以内更稳妥。')

    # Claude 的设置写进只属于这台电脑的 settings.local.json，因为里面有本机的路径
    for p in (shared, local):
        strip(data[p])
    if 'autoMemoryDirectory' in data[local] or 'autoMemoryDirectory' in data[shared]:
        job.notes.append('Claude 的记忆位置已由你另外指定，没有改动；Antigravity 可能读不到那里。')
    else:
        memory_in(job)
        data[local] = {'autoMemoryDirectory': str(hub / 'memory_claude'), **data[local]}
    for event, (arg, seconds) in CLAUDE_EVENTS.items():
        data[local].setdefault('hooks', {}).setdefault(event, []).append(
            {'hooks': [{'type': 'command', 'command': py.as_posix(), 'timeout': seconds,
                        'args': [*FLAGS, '-c', RUN, '${CLAUDE_PROJECT_DIR}/' + MARK, 'hook', 'claude', arg]}]})
    job.write_json(local, data[local])
    if shared.exists():
        job.write_json(shared, data[shared])

    # Antigravity 的钩子用 cmd 运行，当前目录是 .agents
    exe = f'"{py}"' if ' ' in str(py) else str(py)
    line = ' '.join([exe, *FLAGS, os.path.join('..', 'ai_collab', 'tools', 'collab.py'), 'hook antigravity'])
    data[hooks]['ai-collab'] = {ev: [{'type': 'command', 'command': f'{line} {arg}', 'timeout': s}] for ev, (arg, s) in AGY_EVENTS.items()}
    job.write_json(hooks, data[hooks])
    entries = data[skills].setdefault('entries', [])
    for d in sorted([*root.glob('.claude/skills'), *root.glob('*/.claude/skills')]):
        r = d.relative_to(root).as_posix()
        if any(d.glob('*/SKILL.md')) and all(x.get('path') != r for x in entries):
            entries.append({'path': r})
    if entries:
        job.write_json(skills, data[skills])

    # ChatGPT 桌面版的钩子用 PowerShell 运行，当前目录是对话所在的文件夹，所以写绝对路径
    before = json.dumps(data[codex])
    strip(data[codex])
    agents = root / 'AGENTS.md'
    if gpt:
        exe = f'& "{py}"' if ' ' in str(py) else str(py)
        target = str(script).replace('`', '``').replace('$', '`$')
        for event, (arg, seconds) in GPT_EVENTS.items():
            h = {'type': 'command', 'command': ' '.join([exe, *FLAGS, '-c', f'"{RUN}"', f'"{target}"', 'hook chatgpt', arg]), 'timeout': seconds}
            if arg != 'stop':
                h['additionalContextLimit'] = 0         # 默认只给模型看约 2,500 个词，近况会被截掉中间一段
            data[codex].setdefault('hooks', {}).setdefault(event, []).append({'hooks': [h]})
        if json.dumps(data[codex]) != before:
            job.notes.append('在 ChatGPT 桌面版里打开这个文件夹后，要点一次“审查钩子”（Review hooks）→“全部允许”，它的改动才会自动记录。')
        if not collab.CODEX.exists():
            job.notes.append('这台电脑上没有找到 ChatGPT 桌面版的数据，先安装并登录一次。')
    if data[codex] or codex.exists():
        job.write_json(codex, data[codex])
    text = BLOCK.sub('', agents.read_text(encoding='utf-8', errors='replace')) if agents.exists() else ''
    if gpt and 'ai_collab/' not in text and not (job.check and 'AGENTS.md' in job.done['新建']):
        job.pointer(agents, POINTER.replace('{claude_md}', f' `{claude_md}`（项目说明）、' if len(body) > 200 else ''))
    elif agents.exists():
        job.pointer(agents, '')

    # 聊天记录和本机设置不进 Git。只改本机的 exclude，不动 .gitignore
    git = [subprocess.run(['git', '-C', str(root), 'rev-parse', *q], capture_output=True, encoding='utf-8')
           for q in (['--show-prefix'], ['--git-path', 'info/exclude'])] if shutil.which('git') else []
    if git and not any(r.returncode for r in git):
        prefix, exclude = git[0].stdout.strip(), root / git[1].stdout.strip()
        text = exclude.read_text(encoding='utf-8') if exclude.exists() else ''
        want = ['/' + prefix + x for x in ('ai_collab/', '.agents/', '.claude/rules/ai-collab.md', '.claude/settings.local.json', *['.codex/hooks.json'] * bool(gpt))]
        lines = [x for x in want if x not in text.splitlines()]
        if lines:
            job.write(exclude, text.rstrip('\n') + '\n# ai-collab：聊天记录和本机设置不提交\n' + '\n'.join(lines) + '\n')
    elif any((p / '.git').exists() for p in (root, *root.parents)):
        job.notes.append('这里是 Git 仓库，但没能设为不提交聊天记录。提交之前先把 /ai_collab/ 和 /.agents/ 加进 .gitignore。')

    nested = sorted({c for d in collab.CLAUDE.glob(collab.claude_folder() + '-*') for p in d.glob('*.jsonl')
                     for c in [collab.cwd_of(p)] if c and collab.inside(c) and '.claude' not in Path(c).parts})
    if nested:
        job.notes.append(f"以前有些 Claude 对话是在子文件夹里开的：{'、'.join(nested)}。对话会一起导出；以后请统一打开 {root}。"
                         '那边的记忆没有带进来，需要的话复制到 ai_collab/memory_claude/ 并补进索引。')


def off(job):
    root = job.root
    data = {p: read_json(p) for p in (root / '.claude/settings.json', root / '.claude/settings.local.json', root / '.agents/hooks.json', root / '.codex/hooks.json')}
    job.ready(old_memory(), *[root / '.codex'] * (root / '.codex').exists())
    memory_out(job)
    for p, d in data.items():
        if p.exists():
            d.pop('ai-collab', None)
            job.write_json(p, strip(d))
    for x in ('.claude/rules/ai-collab.md', '.agents/rules/ai-collab.md', '.agents/rules/claude-md.md'):
        job.remove(root / x)
    if (root / 'AGENTS.md').exists():
        job.pointer(root / 'AGENTS.md', '')


def main(run):
    """有的客户端读到的中文会乱码，所以除了打印，还把结果存一份 UTF-8 文件。"""
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding='utf-8', errors='replace')
    code = 0
    try:
        run()
    except SystemExit as e:
        code = e.code
        if isinstance(code, str):
            say(code)
            code = 1
    if LINES and os.name == 'nt' and not sys.stdout.isatty():
        import ctypes
        if ctypes.windll.kernel32.GetConsoleOutputCP() not in (0, 65001):
            report = Path(tempfile.gettempdir()) / 'ai-collab-report.md'
            report.write_text('\n'.join(LINES) + '\n', encoding='utf-8')
            print(f'If the text above is garbled, read the UTF-8 copy: {report}')
    sys.exit(code)


def run():
    ap = argparse.ArgumentParser(description='安装、更新或停用多 AI 协作')
    ap.add_argument('folder')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--off', action='store_true')
    ap.add_argument('--chatgpt', action=argparse.BooleanOptionalAction)
    ap.add_argument('--skip', action='append')
    ap.add_argument('--names-only', action='append')
    a = ap.parse_args()
    root = Path(a.folder).resolve()
    reason = refuse(root)
    if not reason and a.off and not (root / MARK).exists():
        reason = '这个文件夹没有装过。'
    if reason:
        sys.exit(('没有停用：' if a.off else '没有安装：') + reason)
    if boxed() and not a.check:
        sys.exit('没有改动任何文件：现在是在 ChatGPT 的沙盒里运行，写不了项目以外的文件。请申请在沙盒外运行这条命令，再试一次。')
    collab.ROOT, collab.HUB, collab.STATE = root, root / 'ai_collab', root / 'ai_collab' / 'state'

    job = Job(root, a.check)
    off(job) if a.off else install(job, a)
    say(('\n预览，没有写任何文件：' if a.check else '\n已停用：' if a.off else '\n已装好：') + str(root))
    for kind in ('新建', '更新', '删除', '保留'):
        if job.done[kind]:
            say(f'- {kind}：' + '、'.join(job.done[kind]))
    for x in job.notes:
        say('- 注意：' + x)
    if a.check:
        if boxed():
            say('- 注意：现在是在 ChatGPT 的沙盒里，预览可能不完整。真正安装时要申请在沙盒外运行。')
        return
    if a.off:
        return say('- ai_collab/ 里的记录都还在。确定不要了，再把它移到回收站。')
    for label, flags in (('第一次刷新', FLAGS[:-1]), ('平时每次刷新', FLAGS)):        # 第一次要用到 Anaconda 里的解压包，读 ChatGPT 压缩过的旧对话
        t = time.time()
        r = subprocess.run([str(base_python()), *flags, str(root / MARK), 'sync'], cwd=root, capture_output=True, encoding='utf-8', errors='replace')
        if r.returncode:
            sys.exit(f'- 出错：文件已写好，但刷新记录失败。\n{r.stderr[-1500:]}')
        say(f'- {label}用时 {time.time() - t:.1f} 秒。{r.stdout.strip().partition(chr(10))[0]}')
    todo = [job.show(p) for p in (root / 'AGENTS.md', root / 'ai_collab/STATUS.md') if p.exists() and '（待填' in p.read_text(encoding='utf-8')]
    if todo:
        say('- 接下来由 AI 填写：' + '、'.join(todo))


if __name__ == '__main__':
    main(run)
