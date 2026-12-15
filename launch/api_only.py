"""Restrict the notebook entry point without modifying the bundled server."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'control'))
from local_server import LocalVision, server

def require_upload(source):
    if not isinstance(source, str) or not source.startswith('data:'):
        raise ValueError('Please upload the image as a base64 data URL. Server files and remote URLs are disabled for the notebook API.')

class UploadVision(LocalVision):
    @staticmethod
    def load(source):
        require_upload(source)
        return LocalVision.load(source)

# The notebook processes use this module. The local chat has its own entry point.
server.Vision = UploadVision

ROUTES = {
    ('GET', '/v1/models'),
    ('POST', '/v1/chat/completions'),
    ('POST', '/v1/responses'),
    ('POST', '/v1/messages'),
    ('POST', '/v1/messages/count_tokens'),
}
make_original = server.make_handler

def inference_handler(svc):
    if not svc.api_key:
        raise RuntimeError('笔记本入口未配置密钥，已取消启动。')
    class InferenceOnly(make_original(svc)):
        def _no_local_images(self, messages):
            for src in server.images_of(messages):
                require_upload(src)

        def parse_request(self):
            if not super().parse_request():
                return False
            if (self.command, self.path.partition('?')[0]) not in ROUTES:
                self.send_error(404)
                return False
            if not self._authorized():
                self.close_connection = True
                return False
            return True
    return InferenceOnly

if __name__ == '__main__':
    server.make_handler = inference_handler
    sys.exit(server.main())
