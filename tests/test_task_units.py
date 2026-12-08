# -*- coding: utf-8 -*-
"""命名任务空间的状态文件、注册表与默认会话隔离（不需要浏览器）。"""
from argparse import Namespace

from happybrowser import cli
from happybrowser.hbscript import parse_script


def args_for(ap, argv):
    return ap.parse_args(argv)


def test_explicit_task_does_not_change_sticky_default(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, 'STATE_DIR', tmp_path)
    ap = cli._build_parser()

    default = cli._new_ctx(args_for(ap, ['task', 'show']))
    default.state['marker'] = 'default'
    cli._save_ctx(default)

    alpha = cli._new_ctx(args_for(ap, ['--task', 'alpha', 'task', 'show']))
    assert alpha.task == 'alpha'
    alpha.state['marker'] = 'A'
    alpha.state['pages'] = {'p1': 'target-a'}
    cli._save_ctx(alpha)

    # --task 是一次性选择，不悄悄改变后续无 --task 命令的默认空间。
    again = cli._new_ctx(args_for(ap, ['task', 'show']))
    assert again.task is None and again.state['marker'] == 'default'
    assert cli._load_state(9222, 'alpha')['marker'] == 'A'


def test_task_use_switch_default_and_state_isolation(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, 'STATE_DIR', tmp_path)
    ap = cli._build_parser()
    ctx = cli._new_ctx(args_for(ap, ['task', 'use', 'alpha']))
    cli.cmd_task(ctx, ctx_args('use', 'alpha'))
    assert ctx.task == 'alpha'
    ctx.state['value'] = 1
    cli._save_ctx(ctx)

    cli.cmd_task(ctx, ctx_args('use', 'beta'))
    assert ctx.task == 'beta' and ctx.state.get('value') is None
    ctx.state['value'] = 2
    cli._save_ctx(ctx)

    cli.cmd_task(ctx, ctx_args('use', 'alpha'))
    assert ctx.state['value'] == 1
    plain = cli._new_ctx(args_for(ap, ['task', 'show']))
    assert plain.task == 'alpha'       # task use 是 sticky 选择

    cli.cmd_task(ctx, ctx_args('default'))
    assert ctx.task is None
    assert cli._new_ctx(args_for(ap, ['task', 'show'])).task is None
    assert cli._load_state(9222, 'beta')['value'] == 2
    capsys.readouterr()


def ctx_args(action, name=None):
    return Namespace(action=action, name=name)


def test_task_registry_and_safe_hashed_files(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, 'STATE_DIR', tmp_path)
    ap = cli._build_parser()
    name = '登录 / 项目甲'
    ctx = cli._new_ctx(args_for(ap, ['--task', name, 'task', 'show']))
    ctx.state['status'] = 'handoff'
    cli._save_ctx(ctx)

    path = cli._state_file(9222, name)
    assert path.is_file() and '登录' not in path.name and '/' not in path.name
    registry = cli._load_registry(9222)
    assert registry['tasks'][name]['status'] == 'handoff'
    assert registry['tasks'][name]['pages'] == 0


def test_hbscript_action_keywords_are_not_variables():
    script = parse_script('task use "A"\nwait selector "#x"\nwait load complete\n')
    assert cli._render_line(script.commands[0], {}) == ['task', 'use', 'A']
    assert cli._render_line(script.commands[1], {}) == ['wait', 'selector', '#x']
    assert cli._render_line(script.commands[2], {}) == ['wait', 'load', 'complete']
    # 非关键字位置仍遵循裸标识符=变量。
    variable = parse_script('task use who\n').commands[0]
    assert cli._render_line(variable, {'who': 'B'}) == ['task', 'use', 'B']


def test_task_parser_and_global_option_position():
    ap = cli._build_parser()
    assert ap.parse_args(['--task', 'A', 'open', 'x']).task == 'A'
    assert ap.parse_args(['open', 'x', '--task', 'A']).task == 'A'
    assert ap.parse_args(['task', 'use', 'A']).fn is cli.cmd_task
    assert ap.parse_args(['finish', '--keep', 'p1', '--keep', 'p2']).keep == ['p1', 'p2']
    assert ap.parse_args(['click', '#x', '--wait-popup']).wait_popup is True
