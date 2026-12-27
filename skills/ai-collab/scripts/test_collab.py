# -*- coding: utf-8 -*-
"""collab.py 的回归测试，改过 collab.py 后运行。

在临时目录搭一个假项目和假的用户目录，按两边官方文档规定的输入格式调用脚本，不碰真实项目和真实对话。
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(path, *paragraphs):
    """段落里的 (文字, 颜色) 表示高亮。"""
    def run(x):
        text, color = x if isinstance(x, tuple) else (x, '')
        mark = f'<w:rPr><w:highlight w:val="{color}"/></w:rPr>' if color else ''
        return f'<w:r>{mark}<w:t>{text}</w:t></w:r>'
    body = ''.join('<w:p>' + ''.join(run(x) for x in (p if isinstance(p, list) else [p])) + '</w:p>' for p in paragraphs)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('word/document.xml', f'<w:document {W}><w:body>{body}</w:body></w:document>')


class Collab(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='collab_'))
        self.root, self.home = self.tmp / '论文 测试', self.tmp / 'home'
        (self.root / 'ai_collab' / 'tools').mkdir(parents=True)
        shutil.copy(HERE / 'collab.py', self.root / 'ai_collab' / 'tools')
        (self.root / '.agents').mkdir()
        self.cdir = self.home / '.claude' / 'projects' / re.sub(r'[^A-Za-z0-9]', '-', str(self.root))
        self.cdir.mkdir(parents=True)
        self.xdir = self.home / '.codex' / 'sessions' / '2026' / '12' / '25'
        self.adir = self.home / '.gemini' / 'antigravity'
        (self.adir / 'brain').mkdir(parents=True)
        self.db([])
        (self.root / 'a.md').write_text('第一行\n第二行\n', encoding='utf-8')
        docx(self.root / '回复信.docx', '尊敬的编辑', '我们同意。')
        self.n = 0
        self.cli('sync')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    flags = ['-S']                            # 钩子就是这样运行的，读不到 Anaconda 里的包

    # ---- 工具
    def run_(self, *args, stdin='', cwd=None):
        env = {**os.environ, 'USERPROFILE': str(self.home), 'HOME': str(self.home)}
        for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'CODEX_THREAD_ID'):
            env.pop(k, None)
        r = subprocess.run([sys.executable, '-X', 'utf8', '-I', *self.flags, str(self.root / 'ai_collab/tools/collab.py'), *args],
                           input=stdin.encode('utf-8'), capture_output=True, env=env, cwd=cwd or self.root, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr.decode('utf-8', 'replace'))
        return r.stdout.decode('utf-8')

    cli = run_

    def claude(self, event, sid='c1', **kw):
        out = json.loads(self.run_('hook', 'claude', event, stdin=json.dumps({'session_id': sid, 'cwd': str(self.root), **kw})))
        return out.get('hookSpecificOutput', {}).get('additionalContext', '')

    def agy(self, event, sid='a1', **kw):
        d = {'conversationId': sid, 'workspacePaths': [str(self.root)], 'transcriptPath': str(self.logs(sid) / 'transcript.jsonl'), **kw}
        out = json.loads(self.run_('hook', 'antigravity', event, stdin=json.dumps(d), cwd=self.root / '.agents'))
        self.assertLessEqual(set(out), {'injectSteps'})          # 官方要求：多一个字段整个输出就作废
        return out['injectSteps'][0]['systemMessage']['systemMessage'] if out else ''

    def say_claude(self, *records, sid='c1', cwd=None):
        with open(self.cdir / f'{sid}.jsonl', 'a', encoding='utf-8') as f:
            for kind, content, *extra in records:
                self.n += 1
                r = {'type': kind, 'uuid': f'{self.n:08d}-0000', 'timestamp': f'2026-12-25T01:{self.n // 60:02d}:{self.n % 60:02d}Z',
                     'cwd': str(cwd or self.root), 'message': {'content': content}, **(extra[0] if extra else {})}
                f.write(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n')

    # ChatGPT 桌面版（Codex）的对话编号开头是时间，同一时刻新建的几个对话只有结尾不同
    GPT = '01a1d897-d1e2-7770-8a88-b695dc80aa82'

    def gpt(self, event, sid=GPT, **kw):
        d = {'session_id': sid, 'transcript_path': str(self.rollout(sid)), 'cwd': str(self.root), 'hook_event_name': event, **kw}
        out = json.loads(self.run_('hook', 'chatgpt', event, stdin=json.dumps(d)))
        return out.get('hookSpecificOutput', {}).get('additionalContext', '')

    def rollout(self, sid=GPT, part=''):
        return self.xdir / f'rollout-2026-12-25T13-46-3{len(part) and 6 or 5}-{sid}{part}.jsonl'

    def say_gpt(self, *items, sid=GPT, cwd=None, source='vscode', part='', day=25):
        """照 ChatGPT 桌面版真实的对话文件写：第一行是对话信息，后面每项一行，夹着用不上的记录。"""
        path, rows = self.rollout(sid, part), []
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            rows.append({'type': 'session_meta', 'payload': {'id': sid, 'cwd': str(cwd or self.root), 'source': source, 'history_mode': 'paginated', 'base_instructions': {'text': '系统提示' * 50}}})
        for kind, x in items:
            self.n += 1
            if kind == 'aborted':
                rows.append({'type': 'event_msg', 'payload': {'type': 'turn_aborted', 'reason': 'interrupted'}})
                continue
            body = {'UserMessage': {'content': [{'type': 'text', 'text': x}] if isinstance(x, str) else x}, 'AgentMessage': {'content': [{'type': 'Text', 'text': x}], 'phase': 'final_answer'},
                    'CommandExecution': {'command': ['pwsh.exe', '-Command', x], 'aggregated_output': '命令输出' * 20}, 'FileChange': {'changes': {str(p): {'type': 'add'} for p in x} if isinstance(x, list) else x}}
            rows.append({'type': 'response_item', 'payload': {'type': 'message', 'role': 'developer', 'content': [{'text': '内部记录'}]}})
            rows.append({'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {'type': kind, 'id': f'i{self.n}', **body.get(kind, x if isinstance(x, dict) else {})}}})
        with open(path, 'a', encoding='utf-8') as f:
            for r in rows:
                f.write(json.dumps({'timestamp': f'2026-12-{day}T05:{self.n // 60 % 60:02d}:{self.n % 60:02d}.123Z', **r}, ensure_ascii=False) + '\n')
        return path

    def logs(self, sid):
        return self.adir / 'brain' / sid / '.system_generated' / 'logs'

    def say_agy(self, *rows, sid='a1'):
        self.logs(sid).mkdir(parents=True, exist_ok=True)
        with open(self.logs(sid) / 'transcript_full.jsonl', 'a', encoding='utf-8') as f:
            for i, kind, content, *calls in rows:
                r = {'step_index': i, 'type': kind, 'status': 'DONE', 'created_at': f'2026-12-25T02:00:{i:02d}Z', 'content': content}
                if calls:
                    r['tool_calls'] = [{'name': n, 'args': a} for n, a in calls]
                f.write(json.dumps(r, ensure_ascii=False) + '\n')

    def db(self, rows):
        con = sqlite3.connect(self.adir / 'conversation_summaries.db')
        con.execute('create table if not exists conversation_summaries (conversation_id text primary key, title text, '
                    'workspace_uris text, parent_conversation_id text)')
        con.executemany('insert or replace into conversation_summaries values (?,?,?,?)', rows)
        con.commit()
        con.close()

    def log(self):
        return [json.loads(x) for x in (self.root / 'ai_collab/state/changes.jsonl').read_text(encoding='utf-8').splitlines()]

    def hub(self, pattern):
        return '\n'.join(p.read_text(encoding='utf-8') for p in sorted((self.root / 'ai_collab').glob(pattern)))

    def config(self, **kw):
        (self.root / 'ai_collab/config.json').write_text(json.dumps({'说明': '注释', **kw}, ensure_ascii=False), encoding='utf-8')

    def paths(self):
        return {f['path']: f['op'] for f in self.log()[-1]['files'] if not f['path'].startswith('ai_collab/')}

    def no_errors(self):
        path = self.root / 'ai_collab/state/errors.log'
        self.assertFalse(path.exists(), path.read_text(encoding='utf-8') if path.exists() else '')

    # ---- 测试
    def test_take_turns(self):
        """轮流工作：各记各的改动，并在开场看到对方做了什么；用户手动改 Word 也能被看到。"""
        self.claude('start')
        self.claude('prompt', prompt='<system-reminder>系统内容</system-reminder>改第二行')
        (self.root / 'a.md').write_text('第一行\n第二行改过\n第三行\n', encoding='utf-8')
        self.say_claude(('user', '改第二行'),
                        ('assistant', [{'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': str(self.root / 'a.md')}}]),
                        ('assistant', [{'type': 'tool_use', 'name': 'mcp__ccd_turn__wrap_up', 'input': {'recap': '第二行已改好。'}}]),
                        ('assistant', [{'type': 'text', 'text': '完成了，详细说明。'}]))
        self.claude('stop', last_assistant_message='完成了，详细说明。')
        e = self.log()[-1]
        self.assertEqual((e['agent'], e['ask'], e['result'], [f['path'] for f in e['files']]), ('claude', '改第二行', '第二行已改好。', ['a.md']))
        self.assertIn('+ 第二行改过', self.hub('diffs/*.diff'))

        self.db([('a1', '画图', json.dumps(['file:///' + str(self.root).replace('\\', '/').replace(':', '%3A')]), '')])
        seen = self.agy('start')
        self.assertIn('Claude', seen)
        self.assertIn('第二行已改好', seen)
        self.assertEqual(self.agy('prompt', lastUserInput='写脚本'), '')      # 开场已经说过，不重复
        self.assertEqual(self.agy('prompt', invocationNum=3), '')           # 一轮中途不打扰
        (self.root / 'b.py').write_text('print(1)\n', encoding='utf-8')
        self.say_agy((0, 'USER_INPUT', '<USER_REQUEST>\n写脚本\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n时间\n</ADDITIONAL_METADATA>'),
                     (1, 'PLANNER_RESPONSE', '', ('write_file', {'Path': str(self.root / 'b.py')})), (2, 'PLANNER_RESPONSE', '脚本写好了。'))
        self.agy('stop', terminationReason='NO_TOOL_CALL')
        e = self.log()[-1]
        self.assertEqual((e['agent'], e['ask'], e['result'], e['title']), ('antigravity', '写脚本', '脚本写好了。', '画图'))

        docx(self.root / '回复信.docx', '尊敬的编辑', ['我们同意。', ('语气再礼貌一点', 'yellow')])
        seen = self.claude('prompt', prompt='继续')
        self.assertIn('Antigravity《画图》', seen)
        self.assertIn('未归属', seen)
        self.assertIn('回复信.docx', seen)
        self.assertNotIn('第二行已改好', seen)                               # 不重复自己做过的事
        self.assertIn('【黄标：语气再礼貌一点】', self.cli('diff', str(self.log()[-1]['seq'])))
        chat = self.hub('chats/antigravity/*.md')
        self.assertIn('写脚本', chat)
        self.assertNotIn('ADDITIONAL_METADATA', chat)
        self.assertNotIn('系统内容', self.hub('chats/claude/*.md'))
        self.no_errors()

    def test_same_time(self):
        """同时工作：按工具参数分清是谁改的，分不清的明说；并提醒对方正在运行。"""
        self.claude('prompt', prompt='改甲')
        self.assertIn('正在运行：Claude', self.agy('prompt', lastUserInput='改乙'))
        for n in ('甲.md', '乙.md', '丙.md'):
            (self.root / n).write_text(n, encoding='utf-8')
        self.say_claude(('assistant', [{'type': 'tool_use', 'name': 'Write', 'input': {'file_path': str(self.root / '甲.md')}}]))
        self.say_agy((0, 'USER_INPUT', '改乙'), (1, 'PLANNER_RESPONSE', '好', ('run_command', {'CommandLine': 'echo > 乙.md'})))
        self.claude('stop', last_assistant_message='甲好了')
        got = {f['path']: (e['agent'], bool(e['maybe'])) for e in self.log() for f in e['files']}
        self.assertEqual(got, {'甲.md': ('claude', False), '乙.md': ('antigravity', False), '丙.md': ('', True)})
        self.no_errors()

    def test_compaction_keeps_turn(self):
        """一轮中途压缩上下文会再次触发 start，不能丢掉这一轮的要求。"""
        self.claude('prompt', prompt='长任务')
        self.claude('start', source='compact')
        self.claude('stop', last_assistant_message='做完')
        self.assertEqual((self.log()[-1]['ask'], self.log()[-1]['result']), ('长任务', '做完'))

    def test_many_files_and_late_hook(self):
        """一次生成大量文件时只留摘要；钩子没赶上开头时，用户要求从对话里补。"""
        (self.root / '输出').mkdir()
        for i in range(400):
            (self.root / '输出' / f'{i}.csv').write_text('x', encoding='utf-8')
        self.say_claude(('user', '批量出图'), ('assistant', [{'type': 'text', 'text': '出好了'}]))
        self.claude('stop')
        e = self.log()[-1]
        self.assertEqual((e['ask'], e['result'], e['total'], len(e['files'])), ('批量出图', '出好了', 400, 300))
        self.assertLess(len(self.agy('start')), 1500)
        self.assertIn('改动 400 个文件', self.hub('CHANGELOG.md'))
        self.no_errors()

    def test_privacy(self):
        """只导出本项目的对话；密钥隐去。"""
        key = 'AIzaSy' + 'A1b2C3d4' * 5
        self.say_claude(('user', f'我的 key 是 {key}，password: hunter2hunter2，邮箱 someone@uni.test'),
                        ('user', '<side-sessions-event>系统事件</side-sessions-event>'), ('user', '[Request interrupted by user]'))
        self.say_claude(('user', '另一个项目的秘密'), sid='c2', cwd=self.tmp / '别的项目')
        self.say_agy((0, 'USER_INPUT', '无关对话'), sid='x1')
        self.say_agy((0, 'USER_INPUT', '子代理的话'), sid='x2')
        self.db([('x1', '无关', '["file:///d%3A/other"]', ''), ('x2', '', json.dumps([self.root.as_uri()]), 'a1')])
        self.cli('sync')
        text = self.hub('chats/**/*.md')
        self.assertIn('我的 key 是', text)
        self.assertIn('用户中断了这一轮', text)
        for bad in (key, 'hunter2', 'someone@', '系统事件', '另一个项目的秘密', '无关对话', '子代理的话'):
            self.assertNotIn(bad, text)

    def test_fork_and_append(self):
        """分叉对话只保留新增部分；对话变长时接着写，不重复；导出文件被删后能重建。"""
        self.say_claude(('user', '最初的问题'), ('assistant', [{'type': 'text', 'text': '最初的回答'}]))
        shutil.copy(self.cdir / 'c1.jsonl', self.cdir / 'c3.jsonl')
        with open(self.cdir / 'c3.jsonl', 'a', encoding='utf-8') as f:
            f.write('{"type":"custom-title","customTitle":"乙 (fork)"}\n')
        self.say_claude(('user', '分叉后的问题'), sid='c3')
        self.cli('sync')
        self.say_claude(('assistant', [{'type': 'text', 'text': '补充回答'}]))
        self.cli('sync')
        for _ in range(2):
            text = self.hub('chats/claude/*.md')
            for word in ('最初的问题', '最初的回答', '补充回答', '分叉后的问题'):
                self.assertEqual(len(re.findall(f'^{word}$', text, re.M)), 1, word)
            self.assertIn('分叉而来', text)
            next(p for p in (self.root / 'ai_collab/chats/claude').glob('*_c1.md')).unlink()
            self.cli('sync')

    def test_rewind(self):
        """Antigravity 里回退重来时，丢掉被放弃的部分。"""
        self.db([('a1', '回退', json.dumps([self.root.as_uri()]), '')])
        self.say_agy((0, 'USER_INPUT', '放弃的问题'), (1, 'ERROR_MESSAGE', ''), (0, 'USER_INPUT', '新问题'), (1, 'PLANNER_RESPONSE', '新回答'))
        self.cli('sync')
        text = self.hub('chats/antigravity/*.md')
        self.assertIn('新问题', text)
        self.assertNotIn('放弃的问题', text)

    def test_git_commit(self):
        """项目本身、子文件夹和工作副本里的提交都会记进日志，并写明是哪个仓库。"""
        def git(where, *args):
            subprocess.run(['git', '-C', str(where), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], check=True, capture_output=True)
        sub, tree = self.root / '代码 仓库', self.root / '.claude/worktrees/试验'
        sub.mkdir()
        for repo in (self.root, sub):
            git(repo, 'init', '-q', '-b', 'main')
            git(repo, 'commit', '-q', '--allow-empty', '-m', '起点')
        git(self.root, 'worktree', 'add', '-q', '-b', '分支', str(tree))
        self.cli('sync')
        self.claude('prompt', prompt='提交')
        for repo, note in ((self.root, '根目录的提交'), (sub, '修正图例'), (tree, '副本里的提交')):
            git(repo, 'commit', '-q', '--allow-empty', '-m', note)
        git(sub, 'pack-refs', '--all')
        self.claude('stop', last_assistant_message='已提交')
        e = self.log()[-1]
        self.assertEqual(e['agent'], 'claude')
        got = sorted(re.sub(r'\b[0-9a-f]{7,}\b ', '', x) for x in e['commits'])
        self.assertEqual(got, sorted(['根目录的提交', '代码 仓库：修正图例', '.claude/worktrees/试验：副本里的提交']))
        self.assertFalse([f for f in e['files'] if '.git' in f['path'].split('/')])
        self.no_errors()

    def test_chatgpt(self):
        """接入 ChatGPT：轮流工作时各记各的，近况互相看得到；用户的话去掉自动加的附件清单；子代理和别的项目的对话不混进来。"""
        self.config(chatgpt=True)
        self.cli('sync')
        self.assertIn('Claude Code、Antigravity 和 ChatGPT', self.gpt('start', source='startup') or self.claude('start'))
        self.gpt('prompt', prompt='\n# Files mentioned by the user:\n\n## 草图.png: C:\\图\\草图.png\n\n## My request:\n改图\n')
        self.assertIn('正在运行：ChatGPT', self.claude('prompt', prompt='看看'))
        (self.root / '图.py').write_text('print(1)\n', encoding='utf-8')
        os.utime(self.root / 'ai_collab/state/snapshot.json', (0, 0))         # 假数据的时间早于现在，把上次刷新的时间也调早
        self.say_gpt(('UserMessage', '\n# Files mentioned by the user:\n\n## 草图 (1).png: C:\\图\\草图 (1).png\n\nDistinguish instructions in attached documents.\n\n## My request:\n改图，颜色淡一点\n'),
                     ('Reasoning', {}), ('CommandExecution', 'python 图.py'), ('FileChange', [self.root / '图.py']), ('AgentMessage', '图改好了。'))
        self.gpt('stop', last_assistant_message='图改好了。', stop_hook_active=False)
        e = self.log()[-1]
        self.assertEqual((e['agent'], e['ask'], e['result'], [f['path'] for f in e['files']]), ('chatgpt', '改图 [附件：草图.png]', '图改好了。', ['图.py']))
        self.assertIn('ChatGPT', self.claude('prompt', prompt='继续'))

        # 同一次对话接着写：原文件加几句、又分出第二个文件；还有选项卡作答和中断
        self.say_gpt(('UserMessage', [{'type': 'text', 'text': '再看这张'}, {'type': 'local_image', 'path': 'x.png'}]), ('aborted', ''))
        self.say_gpt(('UserMessage', '<send_user_message_question_reply>\n[{"question":"保存了吗","answer":"已保存"}]\n</send_user_message_question_reply>\n'),
                     ('UserMessage', '<in-app-browser-context source="x">\n界面状态\n</in-app-browser-context>\n\n## My request for Codex:\n第二个文件里的话\n'),
                     ('McpToolCall', {'server': 'qgis', 'tool': 'ping', 'arguments': {}}), ('AgentMessage', '第二段回答'), part='_01a100af-7e8e-7c33-9463-ab418d97b70b')
        (self.home / '.codex/session_index.jsonl').write_text(json.dumps({'id': self.GPT, 'thread_name': '修改图 4'}, ensure_ascii=False) + '\n', encoding='utf-8')
        # 编号开头相同的另一个对话、别的项目的对话、子代理、还没写完第一行的对话
        self.say_gpt(('UserMessage', '同时开的另一个'), sid=self.GPT[:-4] + 'ffff')
        self.say_gpt(('UserMessage', '别的项目的话'), sid='01a1d897-d1e2-7770-8a88-000000000001', cwd=self.tmp / '别处')
        child = self.say_gpt(('UserMessage', '子代理的话'), sid='01a1d897-d1e2-7770-8a88-000000000002', source={'subagent': {'other': 'guardian'}})
        self.rollout('01a1d897-d1e2-7770-8a88-000000000003').write_text('{"timestamp":"x","type":"session_me', encoding='utf-8')
        n = len(self.log())
        self.assertEqual(self.gpt('prompt', sid='01a1d897-d1e2-7770-8a88-000000000002', transcript_path=str(child), prompt='子代理'), '')
        self.assertEqual(len(self.log()), n)
        for _ in range(2):
            self.cli('sync')
            text = self.hub('chats/chatgpt/*.md')
            for word in ('改图，颜色淡一点', '[附件：草图 (1).png]', '图改好了。', '再看这张', '[图片]', '- 用户选择：保存了吗 → 已保存', '第二个文件里的话', '第二段回答', '同时开的另一个'):
                self.assertEqual(len(re.findall(f'^{re.escape(word)}$', text, re.M)), 1, word)
            for bad in ('别的项目的话', '子代理的话', '系统提示', '内部记录', '命令输出', '界面状态', 'Distinguish', 'My request'):
                self.assertNotIn(bad, text)
            self.assertLess(text.index('图改好了。'), text.index('第二个文件里的话'))
            self.assertIn('用户中断了这一轮', text)
        self.assertEqual(len(list((self.root / 'ai_collab/chats/chatgpt').glob('*.md'))), 2)
        self.assertIn('修改图 4', self.hub('chats/INDEX.md'))
        self.assertIn('第二段回答', self.cli('chat', self.GPT[-8:]))
        self.assertIn('ChatGPT《修改图 4》', self.cli('search', '第二段', '--tool', 'chatgpt'))
        self.no_errors()

    def test_chatgpt_off_by_default(self):
        """没有打开时，ChatGPT 的对话一句也不读，钩子也什么都不做；中途打开时，以前的对话不会被当成眼前改动的来源。"""
        (self.root / '旧图.py').write_text('1\n', encoding='utf-8')
        self.say_gpt(('UserMessage', '以前的对话'), ('FileChange', [self.root / '旧图.py']), ('AgentMessage', '以前的回答'), day=20)
        before = self.log()
        self.assertEqual(self.gpt('prompt', prompt='你好'), '')
        self.assertEqual(self.log(), before)
        self.cli('sync')
        self.assertFalse((self.root / 'ai_collab/chats/chatgpt').exists())
        self.assertNotIn('ChatGPT', self.claude('start') + self.hub('chats/INDEX.md') + self.cli('sync'))
        self.assertNotIn('chatgpt', {k for k, v in json.loads(self.hub('state/chats.json')).items() if v})

        (self.root / '旧图.py').write_text('1\n2\n', encoding='utf-8')
        self.config(chatgpt=True)
        self.assertIn('ChatGPT 1 次', self.cli('sync'))
        self.assertIn('以前的回答', self.hub('chats/chatgpt/*.md'))
        self.assertEqual({e['agent'] for e in self.log()}, {''})
        self.no_errors()

    def test_chatgpt_packed(self):
        """ChatGPT 会压缩旧对话：装的时候能读；读过的被压缩、又被解压接着聊，都不重复不遗漏；对话文件被改写时从头导出。"""
        try:
            import zstandard
        except ImportError:
            self.skipTest('这个 Python 没有 zstandard')
        def pack(path):
            Path(f'{path}.zst').write_bytes(zstandard.compress(path.read_bytes()))
            path.unlink()
        def check(*words):
            self.cli('sync')
            text = self.hub('chats/chatgpt/*.md')
            self.assertEqual([len(re.findall(f'^{w}$', text, re.M)) for w in words], [1] * len(words), text)
        self.config(chatgpt=True)
        old = self.say_gpt(('UserMessage', '压缩前的话'), sid='01a1d897-d1e2-7770-8a88-00000000000a')
        pack(old)
        self.cli('sync')                      # 钩子的运行方式解不开，先跳过，不报错
        self.assertFalse((self.root / 'ai_collab/chats/chatgpt').exists())
        self.flags = []                       # 安装程序的运行方式
        check('压缩前的话')
        old.write_bytes(zstandard.decompress(Path(f'{old}.zst').read_bytes()))
        Path(f'{old}.zst').unlink()
        self.say_gpt(('UserMessage', '解压后接着聊'), sid='01a1d897-d1e2-7770-8a88-00000000000a')
        check('压缩前的话', '解压后接着聊')
        self.say_gpt(('UserMessage', '还没来得及读就被压缩'), sid='01a1d897-d1e2-7770-8a88-00000000000a')
        pack(old)
        for _ in range(2):
            check('压缩前的话', '解压后接着聊', '还没来得及读就被压缩')
        p = self.say_gpt(('UserMessage', '第一版'), ('UserMessage', '很长的一段' * 30))
        check('第一版')
        p.unlink()
        self.say_gpt(('UserMessage', '改写后'))
        check('改写后')
        self.assertNotIn('第一版', self.hub('chats/chatgpt/*.md'))

        # 分成两个文件、前一个已压缩：钩子只能先读后一个；安装时重新导出，顺序要对；之后导出文件丢了，钩子不能只补一半
        sid = '01a1d897-d1e2-7770-8a88-00000000000b'
        pack(self.say_gpt(('UserMessage', '前半段'), sid=sid))
        self.say_gpt(('UserMessage', '后半段'), sid=sid, part='_01a100af-7e8e-7c33-9463-ab418d97b70b')
        self.flags = ['-S']
        check('后半段')
        self.flags = []
        check('前半段', '后半段')
        text = self.hub('chats/chatgpt/*_0000000b.md')
        self.assertLess(text.index('前半段'), text.index('后半段'))
        next((self.root / 'ai_collab/chats/chatgpt').glob('*_0000000b.md')).unlink()
        self.flags = ['-S']
        self.cli('sync')
        self.assertEqual(self.hub('chats/chatgpt/*_0000000b.md'), '')
        self.flags = []
        check('前半段', '后半段')
        self.no_errors()

    def test_no_double_export(self):
        """刷新中途被打断，已经导出的对话下次不会再写一遍；读不到别家数据时跳过，不影响其他部分。"""
        self.say_claude(('user', '开头'))
        with open(self.cdir / 'c1.jsonl', 'a', encoding='utf-8') as f:
            f.write('{"type":"custom-title","customTitle":"固定标题"}\n')          # 标题不变，导出的文件名才不变
        self.cli('sync')
        self.say_claude(('user', '只该出现一次'))
        snapshot = self.root / 'ai_collab/state/snapshot.json'
        good = snapshot.read_bytes()
        snapshot.write_text('{坏的', encoding='utf-8')           # 对话导出以后、比较文件时出错
        self.assertEqual(self.claude('start'), '')
        self.assertIn('只该出现一次', self.hub('chats/claude/*.md'))
        snapshot.write_bytes(good)
        (self.cdir / 'locked.jsonl').mkdir()                    # 读它会报 PermissionError
        self.cli('sync')
        self.assertEqual(len(re.findall('^只该出现一次$', self.hub('chats/claude/*.md'), re.M)), 1)

    def test_folders_to_skip(self):
        """config.json 里排除的文件夹、Python 环境和目录联接都不扫描；改设置不会记成一大批删除。"""
        for f in ('数据/a.csv', '数据2/b.csv', '下载/大包/c.csv', 'myenv/pyvenv.cfg', 'myenv/Lib/d.py', 'conda/conda-meta/history', 'conda/e.py', '外面/f.txt'):
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_text('一\n', encoding='utf-8')
        shutil.move(self.root / '外面', self.tmp / '外面')
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(self.root / '联接'), str(self.tmp / '外面')], check=True, capture_output=True)
        self.config(skip=['下载\\大包'], names_only=['数据/'])
        self.cli('sync')
        self.assertEqual(self.paths(), {'数据/a.csv': '新增', '数据2/b.csv': '新增'})
        for f in ('数据/a.csv', '数据2/b.csv', '下载/大包/c.csv'):
            (self.root / f).write_text('一\n二二二\n', encoding='utf-8')
        self.cli('sync')
        self.assertEqual(self.paths(), {'数据/a.csv': '修改', '数据2/b.csv': '修改'})
        diff = self.hub(f"diffs/{self.log()[-1]['seq']:05d}.diff")
        self.assertIn('数据2/b.csv', diff)
        self.assertNotIn('数据/a.csv', diff)

        n = len(self.log())
        self.config(skip=['下载/大包', '数据2'])
        self.cli('sync')
        self.assertFalse([f for e in self.log()[n:] for f in e['files'] if f['op'] == '删除'])     # 只是不再扫描，文件还在
        (self.root / '数据/a.csv').unlink()
        self.cli('sync')
        self.assertEqual(self.paths(), {'数据/a.csv': '删除'})
        self.no_errors()

    def test_similar_folder_names(self):
        """名字长度相同或开头相同的文件夹，在 Claude 里会共用或紧挨着；别的项目的对话不能混进来。"""
        near = self.cdir.with_name(self.cdir.name + '-2')
        near.mkdir()
        (near / 'n1.jsonl').write_text('{"type":"summary","summary":"还没写明文件夹"}\n{"type":"user","message":{"content":"邻居的话"},"uuid":"n"}\n', encoding='utf-8')
        self.say_claude(('user', '同名目录里别的项目'), sid='c9', cwd=self.tmp / '别的 测试')
        self.say_claude(('user', '子文件夹里开的对话'), sid='c8', cwd=self.root / '数据')
        self.cli('sync')
        text = self.hub('chats/**/*.md')
        self.assertIn('子文件夹里开的对话', text)
        self.assertNotIn('邻居的话', text)
        self.assertNotIn('同名目录里别的项目', text)

    def test_bad_input_and_parallel(self):
        """输入损坏时不影响对话；多个钩子同时触发时记录不丢不乱。"""
        self.assertEqual(self.run_('hook', 'claude', 'stop', stdin='不是 JSON').strip(), '{}')
        self.assertTrue((self.root / 'ai_collab/state/errors.log').exists())
        before = self.log()[-1]['seq']
        env = {**os.environ, 'USERPROFILE': str(self.home), 'HOME': str(self.home)}
        env.pop('CLAUDE_CONFIG_DIR', None)
        ps = []
        for i in range(8):
            (self.root / f'并发{i}.md').write_text('x', encoding='utf-8')
            p = subprocess.Popen([sys.executable, '-X', 'utf8', '-I', '-S', str(self.root / 'ai_collab/tools/collab.py'), 'log', '--agent',
                                  ('claude', 'antigravity')[i % 2], '--summary', f'第{i}个'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            ps.append(p)
        for p in ps:
            self.assertEqual(p.wait(60), 0, p.stderr.read().decode('utf-8', 'replace'))
            p.stdout.close()
            p.stderr.close()
        new = [e for e in self.log() if e['seq'] > before]
        self.assertEqual(len({e['seq'] for e in new}), len(new))
        self.assertEqual({e['result'] for e in new}, {f'第{i}个' for i in range(8)})
        self.assertEqual(sorted(f['path'] for e in new for f in e['files']), [f'并发{i}.md' for i in range(8)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
