"""Local Strata UI defaults and one recovery attempt for a stopped CPU picture reader."""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'control'))
from serve import server

def low_assets():
    """Render the two pinned app.js variants in memory. Leave saved choices intact."""
    web = Path(__file__).resolve().parent / 'control/serve/web'
    js = (web / 'app.js').read_text('utf-8')
    marker = 'const DEFAULTS = {thinking: "high",'
    if js.count(marker) != 1:
        print('网页模板版本不同，沿用其原有的网页设置。', flush=True)
        return {}
    js = js.replace(marker, 'const DEFAULTS = {thinking: "low",')
    js = js.replace('let settings = {...DEFAULTS, thinking: "none", ...store.get(',
                    'let settings = {...DEFAULTS, ...store.get(')
    assets = {'/web/app.js': ('text/javascript', js.encode('utf-8'))}
    for lang, short, thorough in [('zh', '简短 (默认)', '深入'), ('en', 'short (default)', 'thorough')]:
        name = f'locales/{lang}.json'
        labels = json.loads((web / name).read_text('utf-8'))
        labels.update({'drawer.thinkLow': short, 'drawer.thinkHigh': thorough})
        assets['/web/' + name] = ('application/json', json.dumps(labels, ensure_ascii=False).encode('utf-8'))
    return assets

def chat_handler(svc, make_handler=server.make_handler):
    # Only the loopback UI installs this handler. The LAN API never serves a web page.
    parent = make_handler(svc)
    if svc.api_key or svc.effort_default() != 'low':
        return parent
    assets = low_assets()
    class Chat(parent):
        def do_GET(self):
            asset = assets.get(self.path.partition('?')[0])
            if asset is None:
                return super().do_GET()
            mime, body = asset
            self.send_response(200)
            self.send_header('Content-Type', mime + '; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Chat

class LocalVision(server.Vision):
    def encode(self, source, keep=()):
        # The caller holds the request FIFO. The reader lock is reentrant.
        with self.lock:
            try:
                return super().encode(source, keep)
            except (ValueError, BrokenPipeError) as err:
                stopped = str(err) == 'the image could not be read: the vision encoder stopped'
                if not self.cpu_only or not (stopped or isinstance(err, BrokenPipeError)):
                    raise
                if isinstance(source, str) and not source.startswith('data:'):
                    raise
                code = self.proc.poll() if self.proc is not None else None
                print(f'[local] CPU picture reader stopped (status {code}). Retrying the image once.', flush=True)
                self.unload()
                self.restart()
                return super().encode(source, keep)

server.Vision = LocalVision
if os.environ.get('LOCAL_QWEN4_SYSTEM_PREFIX') == '1':
    try:
        from system_prefix import service_class
        server.Service = service_class(server)
    except ImportError:
        print('未找到长系统提示缓存模块，本次使用引擎原有的缓存策略。', flush=True)
if __name__ == '__main__':
    server.make_handler = chat_handler
    sys.exit(server.main())
