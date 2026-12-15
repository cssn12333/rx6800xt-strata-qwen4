"""Qwen4 on the local Windows HIP engine. All state stays below this directory."""
import argparse, ctypes as C, json, os, socket, subprocess, sys, time, webbrowser
from pathlib import Path
from contextlib import contextmanager
from ctypes import wintypes as W
BASE=Path(__file__).resolve().parent
CTL=BASE/'control'
DATA=BASE/'models'
STATE=BASE/'state'
HOST='127.0.0.1'
STATE.mkdir(exist_ok=True)
sys.path.insert(0,str(CTL))
from strata_control import qwen4_family as Q
import tuning256

def memory():
    status=(C.c_uint64*8)()
    status[0]=C.sizeof(status)
    if not C.windll.kernel32.GlobalMemoryStatusEx(C.byref(status)):
        raise C.WinError()
    return status[2]//1048576,status[4]//1048576

def job_handle():
    # The server and GPU worker exit when this launcher closes, even if its window is closed.
    k=C.WinDLL('kernel32',use_last_error=True)
    k.CreateJobObjectW.restype=W.HANDLE
    k.SetInformationJobObject.argtypes=[W.HANDLE,C.c_int,W.LPVOID,W.DWORD]
    k.AssignProcessToJobObject.argtypes=[W.HANDLE,W.HANDLE]
    k.CloseHandle.argtypes=[W.HANDLE]
    job=k.CreateJobObjectW(None,None)
    info=(C.c_ubyte*144)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, win64
    W.DWORD.from_buffer(info,16).value=0x2000
    if not job or not k.SetInformationJobObject(job,9,C.byref(info),C.sizeof(info)):
        raise C.WinError(C.get_last_error())
    return k,job

def has_console():
    return bool(sys.stdin and sys.stdout and sys.stdin.isatty() and sys.stdout.isatty()
                and C.windll.kernel32.GetConsoleWindow())

@contextmanager
def console_lifetime():
    """Stop even if only the owning cmd.exe exits or its console is torn down."""
    import _winapi, threading
    closing=threading.Event()
    finished=threading.Event()
    parent=_winapi.OpenProcess(_winapi.SYNCHRONIZE,False,os.getppid())
    k=C.WinDLL('kernel32',use_last_error=True)
    handler_type=C.WINFUNCTYPE(W.BOOL,W.DWORD)
    k.SetConsoleCtrlHandler.argtypes=[handler_type,W.BOOL]
    @handler_type
    def on_control(code):
        if code not in (2,5,6):  # Close, logoff, shutdown. Ctrl+C remains a KeyboardInterrupt.
            return False
        closing.set()
        finished.wait(3)
        return True
    registered=False
    try:
        registered=k.SetConsoleCtrlHandler(on_control,True)
        if not registered:
            raise C.WinError(C.get_last_error())
        def closed():
            return (closing.is_set() or not k.GetConsoleWindow() or
                    _winapi.WaitForSingleObject(parent,0)==_winapi.WAIT_OBJECT_0)
        yield closed
    finally:
        finished.set()
        if registered:
            k.SetConsoleCtrlHandler(on_control,False)
        _winapi.CloseHandle(parent)

def profile(a,variant='original'):
    q=a.quant
    if variant not in ('original','heretic'):
        raise ValueError('未知模型版本')
    p=(BASE/'models-heretic-v3' if variant=='heretic' else DATA)/q
    if variant=='heretic':
        expect='40c7bdd2fd62becb73f69e1a2b921892047deff976376091ceba6419f8064e01'
        report=json.loads((p.parent/'prepared.json').read_text('utf-8'))
        if (q!='UD-IQ4_XS' or (p/'done').read_text('ascii').strip()!=expect or
                report['src']!=expect or report['changes_checked']!=44):
            raise ValueError('Heretic v3 文件校验记录不匹配')
        for rel,item in report['files'].items():
            if (p.parent/rel).stat().st_size!=item['size']:
                raise ValueError('Heretic v3 文件大小不符 '+rel)
    pack=p/'pack'
    trunk=p/'trunk40.gguf'
    ple=DATA/Q.gguf_files(q)['shard2'][0]
    prof=(CTL/'data/qwen4_strp_ranks.bin') if a.ranked else p/Q.GGUF_PROFILE_FILE
    mtp=DATA/'mtp-rt'
    exes=list((BASE/'engine').rglob('strata.exe'))
    if len(exes)!=1:raise RuntimeError('未找到唯一的 RDNA2 引擎')
    exe=exes[0]
    for f in [p/'done',trunk,ple,prof,pack/'tokenizer/vocab.json']+([mtp/'dense.bin',mtp/'experts.bin'] if a.spec else []):
        if not f.is_file():raise FileNotFoundError(f)
    if ple.stat().st_size!=Q.gguf_files(q)['shard2'][1]: raise RuntimeError('嵌入表长度不正确')
    args=Q.gguf_engine_args(trunk,ple,pack=pack,profile=prof,ctx=a.context,kv='int8',backend='hip',vram_gb=16,ram_gb=32)
    for key,val in [('--prefill',a.prefill),('--vram-reserve-mib',a.reserve)]:
        args[args.index(key)+1]=str(val)
    args+=['--conversation-cache-min-free-mib','7168','--mmap-experts','--conversation-cache-mib',str(a.conversation_mib)]
    if a.prefix_cache:
        use_spread=a.context in (131072,262144) and getattr(a,'long_cache_spread',False)
        args+=['--prompt-cache','6' if use_spread else '3','--prompt-cache-every','2048','--prompt-cache-tail']
        if use_spread:
            args.append('--prompt-cache-spread')
    else:
        args+=['--prompt-cache','2']
    if a.workers:args+=['--pool-workers',str(a.workers)]
    cfg=dict(exe=str(exe),args=args,cwd=str(CTL),tokenizer=str(pack/'tokenizer'),model_name=Q.model_key(q),arch=Q.ARCH,
             log=str(STATE/'engine.log'),lib_dirs=list(dict.fromkeys(str(x.parent) for x in (BASE/'engine').rglob('*.dll'))),
             host=HOST,port=a.port,parallel=1,drafting='off',backend='hip',env={'STRATA_RAM_KEEP_GIB':'7'},**Q.effort_keys(a.effort))
    if variant=='heretic' and a.context in (131072,262144) and getattr(a,'heretic_route_window',False):
        cfg['env']['STRATA_ROUTE_WIN']='1'
    if a.spec:
        cfg.update({Q.MTP_CONFIG_KEY:str(mtp),Q.MTP_MODE_KEY:'on',Q.MTP_SPEC_CONFIG_KEY:a.spec})
    return tuning256.configure(cfg, a, variant)

def main(*, host='127.0.0.1', api_key=None, runner=None):
    import msvcrt
    global HOST
    HOST=host
    if HOST!='127.0.0.1' and not api_key:
        raise ValueError('局域网模式需要密钥')
    before=getattr(runner,'before_lock',None)
    if before is not None and not before(host):
        return 2
    with (STATE/'launcher.lock').open('a+b') as guard:
        guard.seek(0)
        try:
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('已有一个模型服务正在启动或运行。请先关闭原窗口，再切换模式。')
            return 2
        return (runner or launch)(api_key)

def launch(api_key, *, variant='original', managed=False):
    if managed:
        if not has_console():
            print('此 API 只随桌面命令行窗口运行，已取消后台启动。')
            return 2
        with console_lifetime() as closed:
            return _run(api_key,variant,managed,closed)
    return _run(api_key,variant,managed,lambda: False)

def _run(api_key,variant,managed,closed):
    defaults=json.loads((BASE/'settings.json').read_text('utf-8-sig'))
    ap=argparse.ArgumentParser()
    ap.add_argument('--quant',choices=['UD-IQ4_XS','UD-IQ3_XXS'])
    for flag in ('spec','prefill','context','reserve','port','workers'):ap.add_argument('--'+flag,type=int)
    ap.add_argument('--effort',choices=['off','low','high','xhigh'])
    ap.add_argument('--ranked',action='store_true')
    ap.add_argument('--prefix-cache',action=argparse.BooleanOptionalAction,default=False)
    ap.add_argument('--long-cache-spread',action=argparse.BooleanOptionalAction,default=False)
    ap.add_argument('--conversation-mib',type=int,choices=[384,512,1024],default=384)
    ap.add_argument('--no-browser',action='store_true')
    ap.set_defaults(**defaults)
    a=ap.parse_args()
    if any(x=='--reserve' or x.startswith('--reserve=') for x in sys.argv[1:]):
        a.reserve_256k=a.reserve
    url=f'http://{HOST}:{a.port}/'
    cfg=profile(a) if variant=='original' else profile(a,variant)
    if managed:
        if not api_key:
            raise ValueError('API 模式需要密钥')
        cfg.update(local_variant=variant,local_managed=True)
    print('当前版本  '+('Heretic v3 破甲版' if variant=='heretic' else 'Unsloth 原版'),flush=True)
    print('启动配置的推理等级  ' + a.effort, flush=True)
    tuning256.describe(cfg)
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:s.bind((HOST,a.port))
        except OSError:
            print(f'端口 {a.port} 已占用。请先检查已有服务。')
            return 2
    av,com=memory()
    if min(av,com)<12*1024:
        print('正在等待 Windows 释放内存，最多等待 10 秒。',flush=True)
        for _ in range(20):
            if closed():
                return 0
            time.sleep(0.5)
            av,com=memory()
            if min(av,com)>=12*1024:
                break
    print(f'可用物理内存 {av} MiB，提交余量 {com} MiB')
    if min(av,com)<12*1024:
        print('内存余量低于 12 GiB。请先释放内存再启动。')
        return 3
    print(f'{a.quant} | HIP | 上下文 {a.context} | MTP {a.spec or "关闭"} | {url}')
    print('模型加载中。关闭此窗口或按 Ctrl+C 可停止服务并释放显存。')
    path=STATE/'active.json'
    path.write_text(json.dumps(cfg,indent=2,ensure_ascii=False),'utf-8')
    ready=STATE/'ready.json'
    stop=STATE/'stop'
    for f in (ready,stop): f.unlink(missing_ok=True)
    env=dict(os.environ,STRATA_HOME=str(STATE),STRATA_DATA_DIR=str(STATE),STRATA_STATE_DIR=str(STATE),STRATA_RUNTIME_DIR=str(STATE),PYTHONUTF8='1')
    env['LOCAL_QWEN4_SYSTEM_PREFIX']='1' if cfg.get('local_system_prefix') else '0'
    cmd=[str(CTL/'python/python.exe'),'-u',str(CTL/'serve/server.py'),'--engine','strata','--config',str(path),'--host',HOST,'--port',str(a.port),'--parallel','1','--offline','--ready-file',str(ready)]
    if api_key:
        env['STRATA_API_KEY']=api_key
        cmd[2]=str(BASE/'api_only.py')
        if managed:
            cmd[2]=str(BASE/'selected_server.py')
        cmd+=['--strict-model','--max-queue','2']
    elif cfg.get('vision') or cfg.get('local_system_prefix') or a.effort == 'low':
        cmd[2]=str(BASE/'local_server.py')
    if closed():
        return 0
    k,job=job_handle()
    start=time.monotonic()
    proc=None
    try:
        proc=subprocess.Popen(cmd,cwd=CTL,env=env)
        if not k.AssignProcessToJobObject(job,proc._handle):
            proc.terminate()
            raise C.WinError(C.get_last_error())
        opened=False
        low=0
        with (STATE/'memory.csv').open('w',encoding='ascii') as log:
            print('seconds,available_MiB,commit_free_MiB',file=log)
            while proc.poll() is None:
                if closed():
                    return 0
                av,com=memory()
                print(round(time.monotonic()-start,2),av,com,sep=',',file=log,flush=True)
                low=low+1 if av<2048 or com<2048 else 0
                if low>=4 or com<1024:
                    print('内存余量过低，已触发保护，停止本次服务。',flush=True)
                    return 4
                if stop.is_file():
                    stop.unlink(missing_ok=True)
                    return 0
                if not opened and ready.exists():
                    print(f'服务就绪，用时 {time.monotonic()-start:.1f} 秒。{url}',flush=True)
                    opened=True
                    if api_key or a.no_browser:
                        print(f'OpenAI 兼容地址  {url}v1\n模型  {cfg["model_name"]}',flush=True)
                        if api_key and sys.stdout.isatty():
                            print('笔记本模式只开放推理 API，不提供网页。请勿向他人展示下方密钥。')
                            print('API Key  '+api_key,flush=True)
                            if managed:
                                print('API 正在运行。点本窗口右上角 × 或按 Ctrl+C 停止服务。',flush=True)
                    else:webbrowser.open(url+"?lang=zh")
                time.sleep(.5)
        return proc.returncode
    except KeyboardInterrupt:
        return 0
    finally:
        k.CloseHandle(job)
        if proc is not None:
            proc.wait(timeout=10)
        ready.unlink(missing_ok=True)
if __name__=='__main__':
    sys.exit(main())
