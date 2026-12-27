# -*- coding: utf-8 -*-
"""把这份技能装进这台电脑上的 Claude Code、ChatGPT 桌面版和 Antigravity，或把它们更新成和这份一样（只用 Python 标准库）。

  python clients.py            安装或更新
  python clients.py --check    只看会做什么
  python clients.py --remove   从三家去掉。不影响已经开启协作的项目，它们用的是自己那份程序

只动各家技能文件夹里的 ai-collab，不碰别的技能和设置。
"""
import argparse
import filecmp
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
import install  # noqa: E402

SOURCE = Path(__file__).resolve().parents[1]
NAME = 'ai-collab'
IGNORE = shutil.ignore_patterns('.git', '__pycache__', '*.pyc')


def places(home):
    """各家的个人技能文件夹。没装的客户端不管。ChatGPT 自带的安装器装过的话，就用它装的那个位置，免得出现两份。"""
    gpt = home / '.codex' / 'skills'
    return [(name, folder / NAME) for name, data, folder in (
        ('Claude Code', '.claude', home / '.claude' / 'skills'),
        ('ChatGPT 桌面版', '.codex', gpt if (gpt / NAME).exists() else home / '.agents' / 'skills'),
        ('Antigravity', '.gemini', home / '.gemini' / 'config' / 'skills')) if (home / data).is_dir()]


def same(a, b):
    """两个文件夹的文件和内容完全一样。"""
    def files(d):
        return sorted(p.relative_to(d).as_posix() for p in d.rglob('*') if p.is_file() and not {'.git', '__pycache__'} & set(p.relative_to(d).parts))
    if not b.is_dir() or files(a) != files(b):
        return False
    _, different, unreadable = filecmp.cmpfiles(a, b, files(a), shallow=False)
    return not different and not unreadable


def replace(target, backup):
    """整个文件夹一次换掉，不会出现新旧混在一起。原来的那份移到备份里。"""
    fresh = target.with_name(f'.{NAME}-new')
    shutil.rmtree(fresh, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SOURCE, fresh, ignore=IGNORE)
    if target.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(target, backup)
    fresh.rename(target)


def run():
    ap = argparse.ArgumentParser(description='把 ai-collab 技能装进三家客户端')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--remove', action='store_true')
    a = ap.parse_args()
    if install.boxed() and not a.check:
        sys.exit('没有改动任何文件：现在是在 ChatGPT 的沙盒里运行，写不了技能文件夹。请申请在沙盒外运行这条命令，再试一次。')
    found = places(Path.home())
    if not found:
        sys.exit('这台电脑上没有找到 Claude Code、ChatGPT 桌面版或 Antigravity。')
    if not a.check:
        bad = install.locked([t.parent for _, t in found])
        if bad:
            sys.exit('没有改动任何文件：这些位置写不进去：' + '、'.join(map(str, bad)))
    backup = Path(tempfile.gettempdir()) / f'{NAME}-backup-{datetime.now():%Y%m%d_%H%M%S}'
    for name, target in found:
        if a.remove:
            if not target.exists():
                word = '本来就没有'
            else:
                word = '会去掉' if a.check else '已去掉'
                if not a.check:
                    backup.mkdir(parents=True, exist_ok=True)
                    shutil.move(target, backup / name)
        elif target.resolve() == SOURCE:
            word = '就是现在这一份'
        elif same(SOURCE, target):
            word = '已经是最新'
        else:
            word = ('会更新' if a.check else '已更新') if target.exists() else ('会安装' if a.check else '已安装')
            if not a.check:
                replace(target, backup / name)
        install.say(f'- {name}：{word}  {target}')
    if backup.exists():
        install.say(f'- 换下来的旧版本在：{backup}')
    if not a.check and not a.remove:
        install.say('在各家的消息框里输入 /ai-collab 就能用。列表里还没出现的，重新打开那个客户端。')


if __name__ == '__main__':
    install.main(run)
