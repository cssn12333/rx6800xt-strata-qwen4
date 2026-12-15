"""Choose the notebook API on the desktop, sharing its port, key and launch lock."""
import argparse
import errno
import json
import msvcrt
import subprocess
import sys
import time
from dataclasses import dataclass

import notebook
import start
from selected_server import signal, signalled, signals

LABELS = {'original': '原版', 'heretic': '破甲版'}
OPTIONS = dict(context=262144, quant='UD-IQ4_XS', port=18080)


@dataclass(frozen=True)
class Running:
    variant: str
    pid: int
    instance: str
    host: str
    port: int
    model: str


def try_lock(file):
    file.seek(0)
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError as exc:
        if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise
        return False


def occupied():
    with (start.STATE / 'launcher.lock').open('a+b') as file:
        return not try_lock(file)


def current():
    if not occupied():
        return None
    try:
        cfg, ready = (json.loads((start.STATE / name).read_text('utf-8-sig'))
                      for name in ('active.json', 'ready.json'))
        item = Running(cfg['local_variant'], ready['pid'], ready['instance_id'],
                       ready['bound_host'], ready['bound_port'], ready['model_id'])
        if (cfg.get('local_managed') is not True or item.variant not in LABELS
                or ready['api_state'] != 'ready' or ready['model_state'] != 'ready'
                or (item.host, item.port, item.model) != (cfg['host'], cfg['port'], cfg['model_name'])):
            raise ValueError()
        with signals(item.pid, item.instance):
            return item
    except (KeyError, TypeError, OSError, ValueError):
        raise RuntimeError('其他服务正在运行或尚未就绪。请检查原窗口，未切换模型。') from None


def stop(item):
    # Only a matching live child can receive this request. Never write the
    # unscoped state/stop file or terminate a process by PID.
    with (start.STATE / 'select.lock').open('a+b') as file:
        if not try_lock(file) or current() != item:
            print('服务状态已变化或正在切换，请稍后重试。')
            return False
        with signals(item.pid, item.instance) as (request, busy):
            signal(request)
            end = time.monotonic() + 45
            while time.monotonic() < end:
                if signalled(busy, 100):
                    print('模型正在回答或有请求排队，已保留当前服务。请等请求结束后重试。')
                    return False
                if not occupied():
                    print(f'{LABELS[item.variant]}已停止。')
                    return True
        print('等待原服务退出超时，未强制结束进程。')
        return False


class Launch:
    def __init__(self, variant, previous):
        self.variant = variant
        self.previous = previous

    def before_lock(self, host):
        # notebook.main has just confirmed the selected trusted network.
        if not start.has_console():
            print('需要保留桌面启动窗口，已取消后台启动。')
            return False
        if self.previous is None:
            return True
        if self.previous.host != host:
            print('所选网卡与当前服务不同。请先停止当前服务，再更换网卡。')
            return False
        # Check paths and conversion records before giving up a working service.
        options = json.loads((start.BASE / 'settings.json').read_text('utf-8-sig'))
        options.update(OPTIONS, ranked=False)
        candidate = start.profile(argparse.Namespace(**options), self.variant)
        if candidate['port'] != self.previous.port:
            print('配置端口与当前服务不同，已取消切换。')
            return False
        return stop(self.previous)

    def __call__(self, key):
        return start.launch(key, variant=self.variant, managed=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('variant', choices=LABELS)
    variant = parser.parse_args().variant
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print('请在台式机上双击对应的 API 启动脚本。')
        return 1
    item = current()
    if item and item.variant == variant:
        print(f'{LABELS[variant]}已在另一个窗口运行。请关闭原来的启动窗口来停止服务。')
        time.sleep(3)
        return 0
    if item:
        print(f'当前运行{LABELS[item.variant]}。确认网络后将尝试切换到{LABELS[variant]}。')
    else:
        print(f'准备启动 Qwen4 {LABELS[variant]}笔记本 API。')
    print('请保留此黑色窗口。关闭窗口将停止 API 并释放内存和显存。')
    sys.argv[1:] = [arg for name, value in OPTIONS.items() for arg in ('--' + name, str(value))]
    return notebook.main(runner=Launch(variant, item))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        sys.exit(0)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print('无法完成操作。', error)
        sys.exit(1)
