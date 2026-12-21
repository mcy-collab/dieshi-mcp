"""Optional offline contract test. Argument must be a TRUSTED Hermes source checkout.
Execute selected source functions, with in-memory dispatch and synthetic data.
Does not initialize a plugin manager, install plugins, read settings or call a model.
"""
import ast
import dataclasses
import logging
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dieshi_trial import register
from dieshi_trial.store import initialize

if not __debug__:
    raise RuntimeError('Assertions required')
root = Path(sys.argv[1])
env = dict(dataclass=dataclasses.dataclass, logger=logging.getLogger('contract'),
           _thread_tool_whitelist=NS(), __name__=__name__)


def load(path, names):
    src = root/path
    tree = ast.parse(src.read_text(), str(src))
    take = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            name = getattr(node.targets[0], 'id', None)
        elif isinstance(node, ast.AnnAssign):
            name = getattr(node.target, 'id', None)
        else:
            name = getattr(node, 'name', None)
        if name in names:
            take.append(node)
    assert len(take) == len(names), path
    import __future__
    exec(compile(ast.Module(body=take, type_ignores=[]), str(src), 'exec',
                 flags=__future__.annotations.compiler_flag), env)


load('hermes_cli/plugins.py', ['VALID_HOOKS','_PreToolCallDirective','_get_pre_tool_call_directive_details'])
load('agent/turn_context.py', ['_collect_pre_llm_call_context','compose_multimodal_context_part',
                              'compose_user_api_content','substitute_api_content'])
load('agent/usage_pricing.py', ['CanonicalUsage','_usage_field','_first_nonzero','_CHAT_USAGE_SHAPE',
    '_ANTHROPIC_USAGE_SHAPE','_CODEX_USAGE_SHAPE','_CACHE_WRITE_TIER_PATHS','cache_write_tiers','normalize_usage'])
load('agent/turn_response_intake.py', ['_fire_post_api_request_hook'])
# This module is a standalone stdlib-only middleware implementation.
import runpy
mw = runpy.run_path(str(root/'hermes_cli/middleware.py'))
hooks = {}
def add(name, fn):
    assert name in env['VALID_HOOKS'] | mw['VALID_MIDDLEWARE'] and name not in hooks
    hooks[name] = fn

def dispatch(name, **kw):
    return [hooks[name](**kw)]

mock = NS(invoke_hook=dispatch, has_hook=hooks.__contains__, has_middleware=hooks.__contains__,
          invoke_middleware=dispatch)
modules = {'hermes_cli.lifecycle':mock, 'hermes_cli.plugins':mock, 'tools.hook_output_spill':None,
           'agent.conversation_loop':NS(_moa_reference_metrics_for_hook=lambda a:None)}
with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules,modules):
    db = initialize(Path(tmp)/'demo',owner='offline-pilot')
    k = db.add('可以问问要不要亲亲。','语气',kind='owner',topic='tone')['id']
    db.manage('approve',k,1)
    cfg = dict(HOME=str(db.home), SESSION='s', PLATFORM='cli', WARM='1', RECEIPTS='1', METRICS='1')
    bridge = register(NS(register_hook=add,register_middleware=add),
                      config={'DIESHI_TRIAL_'+k:v for k,v in cfg.items()})
    agent = NS(session_id='s',platform='cli',model='sample',provider='demo',api_mode='chat',
        base_url='', _api_response_payload_for_hook=lambda *a, **k:{},
        _usage_summary_for_api_request_hook=lambda r:dict(dataclasses.asdict(r),prompt_tokens=r.prompt_tokens))
    def pre(text, tid):
        assert env['_collect_pre_llm_call_context'](agent,effective_task_id='t',turn_id=tid,
            original_user_message=text,messages=[],conversation_history=[]) == ''
    # Show why returning a pre_llm_call context is not enough for privacy.
    side = env['compose_user_api_content']('text','','old')
    row = dict(role='user',content='text',api_content=side)
    env['substitute_api_content'](row)
    assert row['content'].endswith('old')
    print('PASS sidecar replay control')
    pre('开始','a')
    for n in range(5):
        d = env['_get_pre_tool_call_directive_details']('patch',{},task_id='t',turn_id='a',
            session_id='s',tool_call_id=str(n))
        assert d.action is None and d.modified_args is None
    pre('陪我聊聊吧','b')
    data = dict(messages=[dict(role='user',content='陪我聊聊吧')])
    def wire(tid):
        return mw['apply_llm_request_middleware'](data,session_id='s',platform='cli',
            task_id='t',turn_id=tid).payload
    assert '亲亲' in str(wire('b')) and '亲亲' not in str(data)
    print('PASS pre_llm_call -> pre_tool_call x5 -> llm_request, no history mutation')
    for i, (provider, raw) in enumerate([
        ('anthropic',dict(input_tokens=400,cache_read_input_tokens=90,cache_creation_input_tokens=10,output_tokens=7)),
        ('demo',dict(prompt_tokens=500,prompt_tokens_details={'cached_tokens':90},completion_tokens=7))]):
        usage = env['normalize_usage'](raw,provider=provider)
        env['_fire_post_api_request_hook'](agent,usage,NS(content=''),None,api_messages=[],api_call_count=i,
            api_duration=1,api_start_time=0,api_request_id=str(i),effective_task_id='t',turn_id='b')
    with db.tx() as c:
        assert tuple(c.execute('SELECT count(*),sum(inputs),sum(cached) FROM usage').fetchone()) == (2,1000,180)
    print('PASS post_api_request, two synthetic usage formats, 180/1000')
    hooks['post_llm_call'](session_id='s',task_id='t',turn_id='b')
    assert wire('b') == data
    pre('陪我聊聊吧','c')
    assert wire('c') == data
    print('PASS finish + next turn without old card')
