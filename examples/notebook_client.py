"""可选的 Python 3 客户端。用同一份材料连续提问，无第三方依赖。"""
import getpass
import base64
from pathlib import Path
import ipaddress
import json
import time
from urllib import request, error

MODEL = 'qwen4-35b-a3b-ud-iq4_xs'

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

http = request.build_opener(request.ProxyHandler({}), NoRedirect())

def image_message(path, question):
    image = Path(path).expanduser()
    if not image.is_file() or image.stat().st_size > 20 * 1024 * 1024:
        raise ValueError('请选择 20 MiB 以内的 PNG 或 JPEG 图片。')
    data = image.read_bytes()
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        kind = 'png'
    elif data.startswith(b'\xff\xd8\xff'):
        kind = 'jpeg'
    else:
        raise ValueError('图片内容应为 PNG 或 JPEG。')
    url = 'data:image/' + kind + ';base64,' + base64.b64encode(data).decode('ascii')
    return [{'type':'image_url', 'image_url':{'url':url}}, {'type':'text', 'text':question}]

def ask(base, key, prefix, question, limit=512, *, image_path=None):
    content = image_message(image_path, prefix + question) if image_path else prefix + question
    payload = {
        'model': MODEL, 'messages': [{'role': 'user', 'content': content}],
        'max_tokens': limit, 'stream': True, 'stream_options': {'include_usage': True},
        'reasoning_effort': 'off', 'temperature': 0,
    }
    if prefix and not image_path:
        # Strata 专用字段。每次都传完整材料，长度按 Unicode 字符数计算。
        payload['strata_prefix'] = {'message': 0, 'chars': len(prefix)}
    req = request.Request(base + '/chat/completions', data=json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    start = time.perf_counter()
    first, cached = None, None
    with http.open(req, timeout=420) as reply:
        for line in reply:
            if not line.startswith(b'data:'):
                continue
            data = line[5:].strip()
            if data == b'[DONE]':
                break
            msg = json.loads(data)
            if msg.get('error'):
                raise ValueError('服务端返回生成错误，请检查输入长度。')
            cached = (msg.get('timings') or {}).get('cache_n', cached)
            for choice in msg.get('choices', []):
                part = (choice.get('delta') or {}).get('content')
                if part:
                    if first is None:
                        first = time.perf_counter() - start
                    print(part, end='', flush=True)
        else:
            raise ValueError('响应中途断开。')
    if first is None:
        raise ValueError('没有收到可见内容。')
    print(f'\n首字 {first:.2f} 秒，复用 {cached if cached is not None else "未知"} token')

def main():
    print('仅用于信任的内网。HTTP 不加密，请核对台式机窗口给出的地址。')
    ip = ipaddress.IPv4Address(input('台式机 IPv4 地址  ').strip())
    if not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('请输入内网 IPv4 地址。')
    base = f'http://{ip}:18080/v1'
    key = getpass.getpass('台式机窗口显示的 API Key  ').strip()
    if not key:
        return
    material = input('可选的固定材料，输入一行或直接回车  ')
    prefix = material + '\n' if material else ''
    print('每次提问独立使用同一份材料。输入 /图片 发送一张 PNG 或 JPEG，空问题结束。')
    while True:
        question = input('\n问题  ').strip()
        if not question:
            return
        if question == '/图片':
            path = input('要发给台式机的图片路径，回车取消  ').strip().strip('"')
            if path:
                question = input('关于这张图的问题，回车取消  ').strip()
                if question:
                    ask(base, key, prefix, question, image_path=path)
        else:
            ask(base, key, prefix, question)

if __name__ == '__main__':
    try:
        main()
    except error.HTTPError as err:
        print(f'请求失败，HTTP {err.code}。请核对密钥、模型名称和输入长度。')
    except (ValueError, OSError) as err:
        print('调用失败。', err)
    except (KeyboardInterrupt, EOFError):
        pass
