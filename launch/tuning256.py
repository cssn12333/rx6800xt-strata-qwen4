"""Only the 256K IQ4 launchers use these options. No changes to system environment."""
from pathlib import Path
import hashlib
import json
import os

BASE = Path(__file__).resolve().parent
SETTINGS = BASE / 'settings.json'
STOCK_SHA = '6ce93fa11ee0ec37d52143506eb56b9962c559fe9c844857e6ce860558ea425b'
TRIAL_SHA = 'a0858502044373079becac6cc94c72e5ddfa5aa9cdde28a7ba71e3bcb7b2a2b3'
PROJECTOR = BASE / 'models/mmproj-BF16.gguf'
PATCH = BASE / 'engine-rx6800xt/strata.exe'
SIZES = (32768, 65536, 98304, 131072, 262144)

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def configure(cfg, options):
    flags = cfg['args']
    if options.context != 262144 or options.quant != 'UD-IQ4_XS':
        return cfg
    resident = getattr(options, 'kv_resident_256k', 32768)
    if resident not in SIZES:
        raise ValueError('256K 的显存常驻 KV 应为 32768、65536、98304、131072 或 262144')
    if resident == 262144:
        # Omitting streaming removes the pinned RAM mirror of the full INT8 cache.
        if '--kv-resident' in flags:
            idx = flags.index('--kv-resident')
            del flags[idx:idx+2]
    elif '--kv-resident' in flags:
        flags[flags.index('--kv-resident')+1] = str(resident)
    else:
        flags.extend(['--kv-resident',str(resident)])
    reserve = getattr(options, 'reserve_256k', options.reserve)
    if type(reserve) is not int or reserve < 0:
        raise ValueError('显存预留应为非负的 MiB 整数。')
    flags[flags.index('--vram-reserve-mib') + 1] = str(reserve)
    if reserve == 0:
        # Per-child opt-out only. Windows and the launcher's host RAM guard stay unchanged.
        cfg['env']['STRATA_WDDM_BUDGET'] = '0'
    original = Path(cfg['exe'])
    if getattr(options, 'vision_256k', False):
        reader = original.parent / 'strata-vision.exe'
        if reader.is_file() and PROJECTOR.is_file() and PROJECTOR.stat().st_size == 902822144:
            flags.append('--vision')
            cfg['vision'] = {
                'exe': str(reader), 'mmproj': str(PROJECTOR),
                'model': flags[flags.index('--native')+1],
                'gpu': False, 'threads': 12, 'min_tokens': 448, 'max_tokens': 768,
                'elastic': True, 'elastic_idle_s': 60,
            }
        else:
            print('视觉文件缺失或大小异常，本次只启用文字。', flush=True)
    if getattr(options, 'rx6800xt_patch', False):
        if PATCH.is_file() and sha(PATCH) == TRIAL_SHA and sha(original) == STOCK_SHA:
            # Windows uses the stock engine's DLL paths. Only this child opts into RDNA23.
            cfg['exe'] = str(PATCH)
            cfg['env'].update(STRATA_RDNA23='1', STRATA_RDNA23_EXACT='0')
            # The measured slot count applies only to this exact GPU / KV / draft profile.
            if (resident == 262144
                    and reserve == 0 and options.spec == 3 and options.prefill == 4096
                    and flags[flags.index('--kv')+1] == 'int8'):
                profile = getattr(options, 'decode_256k', 'auto')
                if profile == 'k8v4':
                    flags[flags.index('--kv')+1] = 'k8v4'
                    flags[flags.index('--expert-cache')+1] = '5868'
                elif profile == 'int8':
                    flags[flags.index('--expert-cache')+1] = '5500'
        else:
            print('实验副本或原版引擎与验证版本不符，已回退到原版。', flush=True)
    return cfg

def describe(cfg):
    args = cfg['args']
    if '--max-context' not in args or args[args.index('--max-context')+1] != '262144':
        return
    n = int(args[args.index('--kv-resident')+1]) if '--kv-resident' in args else 262144
    mode = '6800 XT 普通补丁' if Path(cfg['exe']) == PATCH else '原版引擎'
    vision = 'CPU 按需读图' if cfg.get('vision') else '纯文本'
    reserve = args[args.index('--vram-reserve-mib')+1]
    slots = args[args.index('--expert-cache')+1]
    fmt = args[args.index('--kv')+1].upper()
    print(f'{mode} | 显存常驻 KV {n//1024}K {fmt} | 显存预留 {reserve} MiB | 专家槽位 {slots} | {vision}', flush=True)
    if cfg['env'].get('STRATA_WDDM_BUDGET') == '0':
        print('已关闭 Strata 显存预算限制。若显存紧张或卡顿，请在 256K 推理设置中调高预留。', flush=True)

def edit():
    original = SETTINGS.read_bytes()
    values = json.loads(original.decode('utf-8-sig'))
    print('桌面 Qwen4 的两个 API 和本地对话共用 256K 设置。只修改下次启动配置。')
    print('直接回车保留对应项，输入 Q 取消。不会修改密钥、端口和模型文件。')
    def choose(label, key, choices, default):
        current = values.get(key, default)
        print(f'\n{label}')
        for i, (name, val) in enumerate(choices, 1):
            print(f'  {i}  {name}'+('  （当前）' if current == val else ''))
        while True:
            text = input('选择  ').strip().lower()
            if not text:
                return
            if text == 'q':
                raise KeyboardInterrupt
            if text in [str(i+1) for i in range(len(choices))]:
                values[key]=choices[int(text)-1][1]
                return
    choose('引擎', 'rx6800xt_patch', [('原版引擎',False),('RX 6800 XT 普通补丁（实验）',True)], False)
    choose('图片输入', 'vision_256k', [('关闭',False),('CPU 按需读图',True)], False)
    choose('显存常驻 KV，窗口始终保持 256K', 'kv_resident_256k', [('256K 全显存' if s==262144 else f'{s//1024}K',s) for s in SIZES], 32768)
    choose('256K 显存预留，选 0 同时关闭引擎的预算限制', 'reserve_256k', [(f'{s} MiB',s) for s in (768,1024,1536,0,128,384)], 1536)
    if values.get('rx6800xt_patch') and values.get('kv_resident_256k')==262144 and values.get('reserve_256k')==0:
        choose('KV 精度与专家缓存（普通补丁、全显存、0 预留、Spec 3）', 'decode_256k', [('INT8，自动槽位','auto'),('INT8，5500 槽','int8'),('K8V4，5868 槽（V 为 4 位）','k8v4')],'auto')
    else:
        print('当前组合使用 INT8 KV，由引擎自动确定 GPU 专家缓存槽位。')
    if values==json.loads(original.decode('utf-8-sig')):
        print('设置未变。')
        return
    if input('输入 Y 保存以上选择，其他输入取消  ').strip().lower() != 'y':
        print('已取消。')
        return
    if SETTINGS.read_bytes()!=original:
        raise RuntimeError('配置已被其他程序修改，请重新打开。')
    temp=SETTINGS.with_name('settings.'+str(os.getpid())+'.tmp')
    with temp.open('x',encoding='utf-8') as fp:
        print(json.dumps(values, ensure_ascii=False, indent=2), file=fp)
    temp.replace(SETTINGS)
    print('已保存。下次从桌面启动时生效。')

if __name__=='__main__':
    try:
        edit()
    except (EOFError,KeyboardInterrupt):
        print('已取消。')
