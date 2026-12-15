"""Ask Strata to retain the exact leading system message of long text requests.

Strata's resolver checks the rendered token prefix. It never replaces the messages.
No messages, tokens or per-user state are stored in this module.
"""
import json
MIN_CHARS = 16384

def long_instruction(messages, req, tools=None):
    if not isinstance(req, dict) or 'strata_prefix' in req or req.get('cache_prompt') is False:
        return False
    if not isinstance(messages, (list, tuple)) or len(messages) < 2:
        return False
    first = messages[0]
    if not isinstance(first, dict) or first.get('role') not in ('system', 'developer'):
        return False
    text = first.get('content')
    if isinstance(text, str):
        length = len(text)
    elif isinstance(text, list) and all(isinstance(p, dict) and p.get('type') in ('text', 'input_text')
                                      and isinstance(p.get('text'), str) for p in text):
        length = sum(len(p['text']) for p in text)
    else:
        return False
    if length < MIN_CHARS and tools:
        try:
            length += len(json.dumps(tools, ensure_ascii=False, separators=(',', ':')))
        except (TypeError, ValueError, RecursionError):
            return False
    return length >= MIN_CHARS

def service_class(server):
    class PrefixService(server.Service):
        def prepare(self, messages, tools, kwargs, max_new=None, force=None, req=None, cancel=None):
            if long_instruction(messages, req, tools) and not server.images_of(messages):
                req['strata_prefix'] = {'messages': 1}
            return super().prepare(messages, tools, kwargs, max_new, force=force, req=req, cancel=cancel)
    return PrefixService
