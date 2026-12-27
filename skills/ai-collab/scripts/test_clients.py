# -*- coding: utf-8 -*-
"""clients.py 的回归测试。用临时的假用户目录，不碰真实的客户端。"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Clients(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='collab_')).resolve()
        self.home, self.more = self.tmp / 'home', {}
        for d in ('.claude/skills/别的技能', '.codex/skills/别的技能', '.gemini/config', '.agents/skills/别的技能'):
            (self.home / d).mkdir(parents=True)
            (self.home / d / 'SKILL.md').write_text('别动我', encoding='utf-8')
        self.repo = self.tmp / 'clone' / 'skills' / 'ai-collab'               # 像从 GitHub 下载下来的一份
        shutil.copytree(HERE.parent, self.repo, ignore=shutil.ignore_patterns('__pycache__'))
        (self.repo / '.git').mkdir()
        self.at = {k: self.home / v / 'ai-collab' for k, v in {'Claude Code': '.claude/skills', 'ChatGPT 桌面版': '.agents/skills', 'Antigravity': '.gemini/config/skills'}.items()}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_(self, *args, skill=None, code=0, script='clients.py'):
        env = {**os.environ, 'USERPROFILE': str(self.home), 'HOME': str(self.home), 'TEMP': str(self.tmp), 'TMP': str(self.tmp)}
        for k in ('CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'SBX_NONET_ACTIVE'):
            env.pop(k, None)
        r = subprocess.run([sys.executable, '-X', 'utf8', str((skill or self.repo) / 'scripts' / script), *args], capture_output=True, env={**env, **self.more}, timeout=120)
        out = (r.stdout + r.stderr).decode('utf-8', 'replace')
        self.assertEqual(r.returncode, code, out)
        return {k: next((x.split('：')[1].split()[0] for x in out.splitlines() if x.startswith(f'- {k}：')), '') for k in self.at}, out

    def files(self, d):
        return {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob('*') if p.is_file()}

    def test_install_update_remove(self):
        """一次装进三家；重复运行不改动；只更新旧的那家并留备份；去掉时不碰别的技能。"""
        before = self.files(self.home)
        self.assertEqual(self.run_('--check')[0], dict.fromkeys(self.at, '会安装'))
        self.assertEqual(self.files(self.home), before)
        self.assertEqual(self.run_()[0], dict.fromkeys(self.at, '已安装'))
        for d in self.at.values():
            self.assertEqual(self.files(d), self.files(self.repo))
            self.assertFalse((d / '.git').exists())
        self.assertEqual(self.run_()[0], dict.fromkeys(self.at, '已经是最新'))

        (self.at['Antigravity'] / 'SKILL.md').write_text('旧版', encoding='utf-8')
        words, out = self.run_(skill=self.at['Claude Code'])                   # 从装好的一份运行，也能同步给别家
        self.assertEqual(words, {'Claude Code': '就是现在这一份', 'ChatGPT 桌面版': '已经是最新', 'Antigravity': '已更新'})
        self.assertEqual(self.files(self.at['Antigravity']), self.files(self.repo))
        self.assertEqual([p.read_text(encoding='utf-8') for p in self.tmp.glob('ai-collab-backup-*/Antigravity/SKILL.md')], ['旧版'])
        self.assertFalse(list(self.home.rglob('.ai-collab-new')) + list(self.home.rglob('__pycache__')))

        self.assertEqual(self.run_('--remove')[0], dict.fromkeys(self.at, '已去掉'))
        self.assertEqual(self.files(self.home), before)

    def test_each_copy_works(self):
        """装在任何一家里的那份，都能给项目开启协作。"""
        self.run_()
        for i, d in enumerate(self.at.values()):
            root = self.tmp / f'项目{i}'
            root.mkdir()
            self.assertIn('已装好', self.run_(str(root), '--chatgpt', skill=d, script='install.py')[1])
            self.assertTrue((root / 'ai_collab/CHANGELOG.md').exists())

    def test_other_layouts(self):
        """没装的客户端不管；ChatGPT 自带安装器装过的就更新那一份；一家都没有或在沙盒里时说明原因。"""
        shutil.rmtree(self.home / '.gemini')
        own = self.home / '.codex/skills/ai-collab'
        own.mkdir()
        (own / 'SKILL.md').write_text('旧版', encoding='utf-8')
        self.assertEqual(self.run_()[0], {'Claude Code': '已安装', 'ChatGPT 桌面版': '已更新', 'Antigravity': ''})
        self.assertEqual(self.files(own), self.files(self.repo))
        self.assertFalse(self.at['ChatGPT 桌面版'].exists() or (self.home / '.gemini').exists())
        self.more = {'SBX_NONET_ACTIVE': '1'}
        self.assertIn('沙盒', self.run_(code=1)[1])
        self.more = {}
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.assertIn('没有找到', self.run_(code=1)[1])


if __name__ == '__main__':
    unittest.main(verbosity=2)
