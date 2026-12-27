# -*- coding: utf-8 -*-
"""install.py 的回归测试，改过 install.py 或模板后运行。

在临时目录搭几种假项目和假的用户目录，逐一安装、重装、停用，不碰真实项目和真实记忆。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVENTS = ['SessionStart', 'UserPromptSubmit', 'Stop', 'StopFailure', 'Interrupt']


def git(where, *args):
    r = subprocess.run(['git', '-C', str(where), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], capture_output=True, encoding='utf-8')
    assert r.returncode == 0, r.stderr
    return r.stdout


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='collab_')).resolve()
        self.home = self.tmp / 'home'
        (self.home / '.claude' / 'projects').mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))

    more = {}

    # ---- 工具
    def env(self):
        env = {**os.environ, 'USERPROFILE': str(self.home), 'HOME': str(self.home)}
        for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'SBX_NONET_ACTIVE'):
            env.pop(k, None)
        return {**env, **self.more}

    def run_(self, root, *args, code=0):
        r = subprocess.run([sys.executable, '-X', 'utf8', str(HERE / 'install.py'), str(root), *args], capture_output=True, env=self.env(), timeout=300)
        out = (r.stdout + r.stderr).decode('utf-8', 'replace')
        self.assertEqual(r.returncode, code, out)
        return out

    def project(self, name, files=None):
        root = self.tmp / name
        root.mkdir(parents=True)
        for f, text in {'稿件/正文.md': '第一段\n', **(files or {})}.items():
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_text(text, encoding='utf-8')
        return root

    def claude_dir(self, root):
        return self.home / '.claude' / 'projects' / re.sub(r'[^A-Za-z0-9]', '-', str(root))

    def session(self, root, sid, cwd=None, text='你好'):
        d = self.claude_dir(root)
        d.mkdir(parents=True, exist_ok=True)
        r = {'type': 'user', 'uuid': f'{sid}-u', 'timestamp': '2026-12-25T01:00:00Z', 'cwd': str(cwd or root), 'message': {'content': text}}
        (d / f'{sid}.jsonl').write_text(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')

    def memory(self, root, **files):
        d = self.claude_dir(root) / 'memory'
        d.mkdir(parents=True, exist_ok=True)
        for k, v in files.items():
            (d / f'{k}.md').write_text(v, encoding='utf-8')
        return d

    def read(self, path):
        return path.read_text(encoding='utf-8')

    def json(self, path):
        return json.loads(self.read(path))

    def tree(self, *roots):
        return {str(p): p.read_bytes() for r in roots for p in sorted(r.rglob('*')) if p.is_file()}

    def fire(self, root):
        """按两边配置文件里写的命令原样运行一遍，看记录有没有写进日志。"""
        for event, last in (('UserPromptSubmit', ''), ('Stop', '改好了')):
            hook = self.json(root / '.claude/settings.local.json')['hooks'][event][0]['hooks'][0]
            args = [x.replace('${CLAUDE_PROJECT_DIR}', str(root)) for x in hook['args']]
            stdin = {'session_id': 'live', 'prompt': '改正文', 'last_assistant_message': last}
            if last:
                (root / '稿件/正文.md').write_text('第一段改过\n', encoding='utf-8')
            r = subprocess.run([hook['command'], *args], input=json.dumps(stdin).encode(), capture_output=True, env=self.env(), cwd=self.tmp, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
            json.loads(r.stdout)
        hook = self.json(root / '.agents/hooks.json')['ai-collab']['SessionStart'][0]['command']
        r = subprocess.run(f'cmd /c {hook}', input=b'{"conversationId":"g1"}', capture_output=True, env=self.env(), cwd=root / '.agents', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
        self.assertIn('改好了', json.loads(r.stdout)['injectSteps'][0]['systemMessage']['systemMessage'])
        self.assertFalse((root / 'ai_collab/state/errors.log').exists())

    def fire_gpt(self, root, event, **stdin):
        """ChatGPT 桌面版在 Windows 上就是这样启动钩子的：PowerShell，当前目录是对话所在的文件夹。"""
        hook = self.json(root / '.codex/hooks.json')['hooks'][event][-1]['hooks'][0]
        shell = shutil.which('pwsh') or 'powershell'
        d = {'session_id': '01a1d897-d1e2-7770-8a88-b695dc80aa82', 'cwd': str(root), 'hook_event_name': event, **stdin}
        r = subprocess.run([shell, '-NoProfile', '-Command', hook['command']], input=json.dumps(d).encode(), capture_output=True, env=self.env(), cwd=root, timeout=60)
        self.assertEqual((r.returncode, r.stderr), (0, b''), r.stderr.decode('utf-8', 'replace'))
        return json.loads(r.stdout) if r.stdout.strip() else None

    # ---- 测试
    def test_chatgpt(self):
        """接入 ChatGPT：钩子能用；说明里写明先读什么；更新时记得，去掉时恢复原样。"""
        mine = {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'my.exe'}]}]}}
        root = self.project("it's 项目 $1 (1)", {'CLAUDE.md': '# 说明\n' + '规则。' * 100, '.codex/hooks.json': json.dumps(mine)})
        old = self.home / '.codex/sessions/2026/12/25'
        old.mkdir(parents=True)
        rows = [{'type': 'session_meta', 'payload': {'cwd': str(root), 'source': 'vscode'}},
                {'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {'type': 'UserMessage', 'content': [{'type': 'text', 'text': '以前在 ChatGPT 里说的话'}]}}}]
        text = ''.join(json.dumps({'timestamp': '2026-12-25T05:00:00Z', **r}, ensure_ascii=False) + '\n' for r in rows).encode()
        name = old / 'rollout-2026-12-25T13-46-35-01a1d897-d1e2-7770-8a88-b695dc80aa82.jsonl'
        try:
            import zstandard
            Path(f'{name}.zst').write_bytes(zstandard.compress(text))
        except ImportError:
            name.write_bytes(text)

        before = self.tree(root, self.home)
        self.assertIn('没有写任何文件', self.run_(root, '--chatgpt', '--check'))
        self.assertEqual(self.tree(root, self.home), before)
        self.run_(root)                                                            # 先按两家装，再加上 ChatGPT
        plain = self.tree(root)
        self.assertFalse((root / 'AGENTS.md').exists())
        self.assertNotIn('ChatGPT', self.read(root / 'ai_collab/README.md') + self.read(root / 'ai_collab/RULES.md') + self.read(root / 'ai_collab/config.json'))
        self.assertIn('Review hooks', self.run_(root, '--chatgpt'))
        self.assertIn('以前在 ChatGPT 里说的话', '\n'.join(self.read(p) for p in (root / 'ai_collab/chats/chatgpt').glob('*.md')))
        hooks = self.json(root / '.codex/hooks.json')['hooks']
        self.assertEqual((sorted(hooks), hooks['Stop'][0]), (['Interrupt', 'SessionStart', 'Stop', 'UserPromptSubmit'], mine['hooks']['Stop'][0]))
        self.assertLessEqual(hooks['Interrupt'][0]['hooks'][0]['timeout'], 3)      # 官方上限
        self.assertIn('`CLAUDE.md`（项目说明）', self.read(root / 'AGENTS.md'))
        self.assertIn(str(root), self.read(root / 'ai_collab/README.md'))
        self.assertNotIn('{', self.read(root / 'ai_collab/README.md') + self.read(root / 'ai_collab/RULES.md') + self.read(root / 'AGENTS.md'))

        self.fire_gpt(root, 'UserPromptSubmit', prompt='改正文')
        (root / '稿件/正文.md').write_text('ChatGPT 改过\n', encoding='utf-8')
        self.assertEqual(self.fire_gpt(root, 'Stop', last_assistant_message='改完了'), {})
        last = json.loads(self.read(root / 'ai_collab/state/changes.jsonl').splitlines()[-1])
        self.assertEqual((last['agent'], last['ask'], last['result'], [f['path'] for f in last['files']]), ('chatgpt', '改正文', '改完了', ['稿件/正文.md']))
        self.fire(root)
        self.assertIn('改好了', self.fire_gpt(root, 'SessionStart', source='startup')['hookSpecificOutput']['additionalContext'])

        now = self.tree(root / '.codex', root / '.claude', root / '.agents')
        self.assertNotIn('Review hooks', self.run_(root))                          # 普通更新：记得接过 ChatGPT，钩子没变就不用重新授权
        self.assertEqual(self.tree(root / '.codex', root / '.claude', root / '.agents'), now)
        shutil.move(root / 'ai_collab', self.tmp / '挪走')                          # 程序不见了也不能拦住用户的消息
        self.assertIsNone(self.fire_gpt(root, 'UserPromptSubmit', prompt='还能说话吗'))
        shutil.move(self.tmp / '挪走', root / 'ai_collab')
        self.run_(root, '--no-chatgpt')
        after = self.tree(root)
        for f in ('.codex/hooks.json', 'ai_collab/config.json', 'ai_collab/README.md', 'ai_collab/RULES.md', '.claude/rules/ai-collab.md', '.agents/rules/ai-collab.md'):
            self.assertEqual(json.loads(after[str(root / f)]) if f.endswith('json') else after[str(root / f)],
                             json.loads(plain[str(root / f)]) if f.endswith('json') else plain[str(root / f)], f)
        self.assertFalse((root / 'AGENTS.md').exists())

    def test_chatgpt_pointer(self):
        """项目原有的 AGENTS.md 没提到协作时，只在末尾加一段，换行和编码标记都不动；已经提到的不加；停用后一个字节不差。"""
        for i, raw in enumerate((b'\xef\xbb\xbf# \xe8\xaf\xb4\xe6\x98\x8e\r\nabc\r\n', '# 说明\n没有换行结尾'.encode(), b'')):
            root = self.project(f'旧说明{i}')
            (root / 'AGENTS.md').write_bytes(raw)
            self.run_(root, '--chatgpt')
            got = (root / 'AGENTS.md').read_bytes()
            self.assertTrue(got.startswith(raw) and got.count(b'ai_collab/RULES.md') == 1)
            self.assertEqual(b'\r\n' in raw, b'\r\n' in got)
            self.assertEqual(got.replace(b'\r\n', b'').count(b'\n') == 0, b'\r\n' in raw)
            self.run_(root)
            self.assertEqual((root / 'AGENTS.md').read_bytes(), got)
            self.run_(root, '--off')
            self.assertEqual((root / 'AGENTS.md').read_bytes() if raw else (root / 'AGENTS.md').exists(), raw or False)
            self.assertFalse((root / '.codex/hooks.json').exists())
        root = self.project('已经写过', {'AGENTS.md': '进度见 `ai_collab/STATUS.md`\n'})
        self.run_(root, '--chatgpt')
        self.assertEqual(self.read(root / 'AGENTS.md'), '进度见 `ai_collab/STATUS.md`\n')
        root = self.project('全新')
        self.run_(root, '--chatgpt')
        self.assertIn('Claude Code、Antigravity 和 ChatGPT 共用这份说明', self.read(root / 'AGENTS.md'))
        self.assertNotIn('<!-- ai-collab', self.read(root / 'AGENTS.md'))

    def test_new_project(self):
        """空白项目，路径带空格、撇号和括号：装好后两边的命令都能运行；重装不重复、不覆盖填好的内容。"""
        root = self.project("it's 项目 (1)", {'.claude/skills/画图/SKILL.md': 'x'})
        before = self.tree(root, self.home)
        self.assertIn('没有写任何文件', self.run_(root, '--check'))
        self.assertEqual(self.tree(root, self.home), before)
        out = self.run_(root)
        self.assertIn('接下来由 AI 填写：AGENTS.md、ai_collab/STATUS.md', out)
        self.assertIn("it's 项目 (1)：AI 共同说明", self.read(root / 'AGENTS.md'))
        self.assertNotIn('{', self.read(root / 'ai_collab/README.md') + self.read(root / '.claude/rules/ai-collab.md'))
        self.assertEqual(self.json(root / '.agents/skills.json'), {'entries': [{'path': '.claude/skills'}]})
        self.assertFalse((root / 'CLAUDE.md').exists())
        self.fire(root)

        (root / 'AGENTS.md').write_text('填好的说明，进度见 ai_collab/STATUS.md\n', encoding='utf-8')
        (root / 'ai_collab/STATUS.md').write_text('填好的进度\n', encoding='utf-8')
        (root / 'ai_collab/tools/collab.py').write_text('坏了', encoding='utf-8')
        settings = self.tree(root / '.claude', root / '.agents')
        out = self.run_(root)
        self.assertNotIn('接下来由 AI 填写', out)
        self.assertIn('- 更新：ai_collab/tools/collab.py\n', out.replace('\r', ''))      # 只更新了真正变了的文件
        self.assertEqual(self.tree(root / '.claude', root / '.agents'), settings)
        self.assertEqual(self.read(root / 'AGENTS.md'), '填好的说明，进度见 ai_collab/STATUS.md\n')
        self.assertEqual(self.read(root / 'ai_collab/STATUS.md'), '填好的进度\n')
        self.assertEqual(self.read(root / 'ai_collab/tools/collab.py'), self.read(HERE / 'collab.py'))

        # 有人直接删掉 ai_collab：钩子要安静地什么都不做。返回 2 会让 Claude 拦下用户的每一条消息
        shutil.rmtree(root / 'ai_collab')
        for event in EVENTS:
            hook = self.json(root / '.claude/settings.local.json')['hooks'][event][0]['hooks'][0]
            r = subprocess.run([hook['command'], *(x.replace('${CLAUDE_PROJECT_DIR}', str(root)) for x in hook['args'])], input=b'{}', capture_output=True)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b'', b''), event)
        self.assertFalse((root / 'ai_collab').exists())

    def test_existing_files_kept(self):
        """项目原有的说明、设置、钩子和技能一个字不改；停用后恢复原样。"""
        mine = {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'my.exe'}]}]}, 'permissions': {'allow': ['Bash(ls:*)']}}
        root = self.project('旧项目', {
            'CLAUDE.md': '# 原来的说明\n' + '规则很多。' * 6000, '.claude/settings.local.json': json.dumps(mine), '.claude/settings.json': '{"model": "x"}',
            '.agents/hooks.json': '{"别的": {"Stop": []}}', '.agents/skills.json': '{"entries": [{"path": "别处"}]}'})
        self.session(root, 's1')
        mem = self.memory(root, a='---\noriginSessionId: s1-not-a-real-one\n---\n甲', MEMORY='- [甲](a.md) — 说明\n')
        before = self.tree(root)
        out = self.run_(root)
        self.assertIn('Antigravity 只会自动载入前 24,000 字节', out)
        for f in ('CLAUDE.md', '.claude/settings.json'):
            self.assertEqual((root / f).read_bytes(), before[str(root / f)])
        self.assertFalse((root / 'AGENTS.md').exists())
        self.assertIn('../../CLAUDE.md', self.read(root / '.agents/rules/claude-md.md'))
        got = self.json(root / '.claude/settings.local.json')
        self.assertEqual((got['permissions'], got['hooks']['Stop'][0]), (mine['permissions'], mine['hooks']['Stop'][0]))
        self.assertEqual(sorted(got['hooks']), sorted(EVENTS))
        self.assertEqual(got['autoMemoryDirectory'], str(root / 'ai_collab' / 'memory_claude'))
        self.assertIn('别的', self.json(root / '.agents/hooks.json'))
        self.assertEqual(self.read(root / 'ai_collab/memory_claude/MEMORY.md'), '- [甲](a.md) — 说明\n')
        self.assertIn('memory_claude', self.read(mem / 'MEMORY.md'))

        # 停用：设置回到原样，在项目里新增和改过的记忆回到默认位置
        new = root / 'ai_collab/memory_claude'
        (new / 'b.md').write_text('乙', encoding='utf-8')
        (new / 'a.md').write_text('甲改过', encoding='utf-8')
        (new / 'MEMORY.md').write_text('- [甲](a.md) — 说明\n- [乙](b.md) — 新的\n', encoding='utf-8')
        self.run_(root, '--off')
        after = {k: v for k, v in self.tree(root).items() if 'ai_collab' not in k.replace(str(root), '')}
        self.assertEqual(set(after), set(before))
        for k in before:
            if k.endswith('.json'):
                self.assertEqual(json.loads(after[k]), json.loads(before[k]), k)
            else:
                self.assertEqual(after[k], before[k], k)
        self.assertEqual({p.name: self.read(p) for p in mem.iterdir()},
                         {'a.md': '甲改过', 'b.md': '乙', 'MEMORY.md': '- [甲](a.md) — 说明\n- [乙](b.md) — 新的\n'})
        self.assertTrue((root / 'ai_collab/CHANGELOG.md').exists())

    def test_shared_memory(self):
        """名字长度相同的两个文件夹共用一份记忆：只带走自己的，对方的留在原处；重装时补上旧对话后来写的。"""
        a, b = self.project('甲乙丙'), self.project('丁戊己')
        self.assertEqual(self.claude_dir(a), self.claude_dir(b))
        self.session(a, 'aaaaaaaa-1')
        self.session(b, 'bbbbbbbb-1')
        old = self.memory(a, 甲='originSessionId: aaaaaaaa-1', 乙='originSessionId: bbbbbbbb-1', 丙='没写来源，联系 someone@uni.test',
                          MEMORY='- [甲](甲.md)\n- [乙](乙.md)\n- [丙](丙.md)\n')
        out = self.run_(a)
        for word in (str(b), '留在原处：乙.md', '请核对：丙.md', '请检查：丙.md'):
            self.assertIn(word, out)
        new = a / 'ai_collab/memory_claude'
        self.assertEqual(sorted(p.name for p in new.iterdir()), ['MEMORY.md', '丙.md', '甲.md'])
        self.assertEqual(self.read(new / 'MEMORY.md'), '- [甲](甲.md)\n- [丙](丙.md)\n')
        self.assertEqual(self.read(old / 'MEMORY.md').splitlines()[1:], ['- [乙](乙.md)'])

        (old / '丁.md').write_text('originSessionId: aaaaaaaa-1', encoding='utf-8')
        with open(old / 'MEMORY.md', 'a', encoding='utf-8') as f:
            f.write('- [丁](丁.md)\n')
        (new / '甲.md').write_text('在新位置改过', encoding='utf-8')
        self.run_(a)
        self.assertEqual(self.read(new / 'MEMORY.md'), '- [甲](甲.md)\n- [丙](丙.md)\n- [丁](丁.md)\n')
        self.assertEqual(self.read(new / '甲.md'), '在新位置改过')
        self.assertEqual(self.read(old / 'MEMORY.md').splitlines()[1:], ['- [乙](乙.md)'])
        self.run_(a, '--off')
        self.assertEqual(self.read(old / 'MEMORY.md').splitlines(), ['- [甲](甲.md)', '- [丙](丙.md)', '- [丁](丁.md)', '- [乙](乙.md)'])

    def test_git_repo(self):
        """项目是 Git 仓库的子文件夹：聊天记录和本机设置不会被提交；工作副本里不让装。"""
        top = self.project('仓库')
        root = top / '论文'
        shutil.move(top / '稿件', root / '稿件')
        git(top, 'init', '-q', '-b', 'main')
        git(top, 'add', '-A')
        git(top, 'commit', '-q', '-m', '起点')
        self.run_(root)
        self.run_(root)
        self.assertEqual(git(top, '-c', 'core.quotePath=false', 'status', '--short', '-uall').split(), ['??', '论文/AGENTS.md'])
        self.assertEqual(self.read(top / '.git/info/exclude').count('ai_collab/'), 1)
        self.assertFalse((top / '.gitignore').exists())
        broken = self.project('坏仓库', {'.git': 'gitdir: 不存在', 'CLAUDE.md': '@说明.md\n'})
        self.assertIn('没能设为不提交聊天记录', self.run_(broken))
        self.assertTrue((broken / 'AGENTS.md').exists())
        self.assertFalse((broken / '.agents/rules/claude-md.md').exists())
        (root / '.claude/worktrees/x').mkdir(parents=True)
        self.assertIn('主文件夹', self.run_(root / '.claude/worktrees/x', code=1))

    def test_wrong_place(self):
        """范围太大、不是项目、上级已装、设置文件损坏：都不装，也不留下任何文件。"""
        root = self.project('项目', {'子文件夹/a.txt': 'x'})
        self.assertIn('范围太大', self.run_(self.home, code=1))
        self.assertIn('范围太大', self.run_(Path(self.tmp.anchor), code=1))
        self.assertIn('找不到', self.run_(root / '没有', code=1))
        self.assertIn('不是项目', self.run_(self.home / '.claude', code=1))
        self.assertIn('没有装过', self.run_(root, '--off', code=1))
        self.assertIn('找不到子文件夹', self.run_(root, '--skip', '没有', code=1))
        (root / '.claude').mkdir()
        (root / '.claude/settings.json').write_text('{坏的', encoding='utf-8')
        before = self.tree(root)
        self.assertIn('不是有效的 JSON', self.run_(root, code=1))
        self.assertEqual(self.tree(root), before)
        (root / '.claude/settings.json').unlink()
        self.run_(root)
        self.assertIn('已经装过', self.run_(root / '子文件夹', code=1))

    def test_no_half_install(self):
        """写不进去就什么都不动：在 ChatGPT 的沙盒里、某个文件夹被挡住时都一样；停用也是。预览照常能看。"""
        for block in ('.agents', '.claude', '.codex'):
            root = self.project(f'挡住{block}', {block: '这里是个文件，所以建不了文件夹'})
            before = self.tree(root, self.home)
            out = self.run_(root, '--chatgpt', code=1)
            self.assertIn('没有改动任何文件', out)
            self.assertIn(block, out)
            self.assertEqual((self.tree(root, self.home), sorted(p.name for p in root.iterdir())), (before, sorted([block, '稿件'])))
        root = self.project('沙盒')
        self.more = {'SBX_NONET_ACTIVE': '1'}
        self.assertIn('申请在沙盒外运行', self.run_(root, code=1))
        self.assertIn('申请在沙盒外运行', self.run_(root, '--check'))
        self.assertEqual([p.name for p in root.iterdir()], ['稿件'])
        self.more = {}
        self.run_(root)
        before = self.tree(root, self.home)
        self.more = {'SBX_NONET_ACTIVE': '1'}
        self.assertIn('没有改动任何文件', self.run_(root, '--off', code=1))
        self.assertEqual(self.tree(root, self.home), before)

    def test_big_folders(self):
        """文件太多时自动排除占地方的数据文件夹，留下稿件和代码；用户指定的优先。"""
        sys.path.insert(0, str(HERE))
        sys.dont_write_bytecode = True
        import install
        weight = {'': 330, 'data/': 300, 'data/瓦片/': 290, 'data/瓦片/一/': 150, 'data/瓦片/二/': 140, 'data/表/': 10, '稿件/': 20, '代码/': 10}
        self.assertEqual(install.heaviest(dict(weight), 50), ['data/瓦片/一/', 'data/瓦片/二/'])
        self.assertEqual(install.heaviest(dict(weight), 330), [])
        self.assertEqual(install.heaviest({'': 330, 'data/': 300, 'data/一/': 160, 'data/二/': 60, 'data/三/': 60, 'data/四/': 20, '稿件/': 30}, 50), ['data/'])
        self.assertEqual(install.heaviest({'': 90, '小/': 5}, 50), ['小/'])
        root = self.project('大项目', {'data/raw/a.csv': 'x', '补充数据/b.csv': 'x', '结果/c.csv': 'x', '代码/数据/d.csv': 'x', '数据分析/e.py': 'x'})
        self.run_(root)
        conf = self.json(root / 'ai_collab/config.json')
        self.assertEqual((conf['skip'], conf['names_only']), ([], ['data', '代码/数据', '补充数据']))
        self.run_(root, '--names-only', '结果\\')
        self.assertEqual(self.json(root / 'ai_collab/config.json')['names_only'], ['结果'])
        self.run_(root, '--skip', 'data/raw')
        self.assertEqual(self.json(root / 'ai_collab/config.json')['skip'], ['data/raw'])
        self.run_(root)
        self.assertEqual(self.json(root / 'ai_collab/config.json')['names_only'], ['结果'])

    def test_own_rules_and_old_layout(self):
        """第一个项目是手工装的：说明里已写了协作方法，设置在 settings.json。更新时不加重复说明，把设置挪到新位置。"""
        old = {'autoMemoryDirectory': 'X:\\旧\\ai_collab\\memory_claude',
               'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'py', 'args': ['${CLAUDE_PROJECT_DIR}/ai_collab/tools/collab.py', 'hook']}]}]}}
        root = self.project('论文', {'CLAUDE.md': '@AGENTS.md\n\n@ai_collab/STATUS.md\n', 'AGENTS.md': '进度见 `ai_collab/STATUS.md`\n', 'ai_collab/STATUS.md': '进度\n',
                                   'ai_collab/README.md': '自己写的\n', '.claude/settings.json': json.dumps(old)})
        before = self.tree(root)
        out = self.run_(root)
        self.assertIn('没有动任何说明文件', out)
        for f in ('CLAUDE.md', 'AGENTS.md', 'ai_collab/STATUS.md', 'ai_collab/README.md'):
            self.assertEqual((root / f).read_bytes(), before[str(root / f)], f)
        for f in ('.claude/settings.json', '.claude/rules', '.agents/rules', 'ai_collab/RULES.md'):
            self.assertFalse((root / f).exists(), f)
        got = self.json(root / '.claude/settings.local.json')
        self.assertEqual({k: len(v) for k, v in got['hooks'].items()}, dict.fromkeys(EVENTS, 1))
        self.assertEqual(got['autoMemoryDirectory'], str(root / 'ai_collab' / 'memory_claude'))
        self.fire(root)


if __name__ == '__main__':
    unittest.main(verbosity=2)
