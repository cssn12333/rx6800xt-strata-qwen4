"""Only the explicit notebook launcher can enable a LAN listener."""
import ctypes as C
from ctypes import wintypes as W
from ipaddress import IPv4Address, IPv4Network
import os, re, secrets, shutil, subprocess, sys
from pathlib import Path
import start

NETWORKS = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))

def interfaces():
    # Use the physical adapters and the current network profile, not a cached IP.
    shell = shutil.which('pwsh.exe') or str(Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
    code = r"""
    $ErrorActionPreference='Stop'
    $indices=@(Get-NetAdapter -Physical | Where-Object Status -eq Up | Select-Object -ExpandProperty ifIndex)
    foreach ($p in Get-NetConnectionProfile) {
      if ($indices -contains $p.InterfaceIndex) {
        foreach ($a in Get-NetIPAddress -InterfaceIndex $p.InterfaceIndex -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue) {
          if (-not $a.SkipAsSource) { '{0} {1}' -f $a.IPAddress, $p.NetworkCategory }
        }
      }
    }
    """
    output = subprocess.check_output([shell,'-NoProfile','-NonInteractive','-Command',code],timeout=30)
    result = {}
    for line in output.splitlines():
        m = re.fullmatch(rb'([0-9.]+) (\w+)',line.strip())
        if m:
            ip = IPv4Address(m[1].decode('ascii'))
            if any(ip in net for net in NETWORKS):
                result[str(ip)] = m[2].decode('ascii')
    return list(result.items())

class Blob(C.Structure):
    _fields_=[('size',W.DWORD),('data',C.c_void_p)]

def protect(data, decrypt=False):
    crypt = C.WinDLL('crypt32',use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=[C.POINTER(Blob),C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,W.DWORD,C.POINTER(Blob)]
    fn.restype=W.BOOL
    buf=C.create_string_buffer(data)
    src=Blob(len(data),C.addressof(buf))
    dst=Blob()
    if not fn(C.byref(src),None,None,None,None,1,C.byref(dst)):
        raise C.WinError(C.get_last_error())
    try:
        return C.string_at(dst.data,dst.size)
    finally:
        C.windll.kernel32.LocalFree(C.c_void_p(dst.data))

def saved_key(path):
    if not path.exists():
        blob=protect(secrets.token_urlsafe(32).encode('ascii'))
        with path.open('xb') as output:
            output.write(blob)
    key=protect(path.read_bytes(),decrypt=True).decode('ascii')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',key):
        raise ValueError('密钥文件无效')
    return key

def main(*, runner=None):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print('请在台式机上双击笔记本 API 启动脚本。')
        return 1
    choices=interfaces()
    if not choices:
        print('未检测到已联网的物理网卡和内网 IPv4 地址，未启动。')
        return 1
    for index,(ip,category) in enumerate(choices,1):
        print(f'{index}. {ip}   Windows 网络类型 {category}')
    choice='1' if len(choices)==1 else input('请选择笔记本所在网络的编号，回车取消  ').strip()
    if choice not in {str(i+1) for i in range(len(choices))}:
        return 0
    ip,category=choices[int(choice)-1]
    print('仅在自己信任的局域网使用。HTTP 不加密，网络中的其他人可能截获密钥和对话。')
    if category.lower()=='public':
        print('Windows 当前标记为公用网络。防火墙可能拦截连接，本脚本不会更改防火墙。')
    if input(f'仅监听 {ip}，确认信任此网络并启动请输入 Y，直接回车取消  ').strip().lower()!='y':
        return 0
    key=saved_key(start.STATE/'notebook-key.dpapi')
    return start.main(host=ip,api_key=key,runner=runner)

if __name__=='__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except (OSError,ValueError,subprocess.SubprocessError) as err:
        print('无法启动笔记本 API。',err)
        sys.exit(1)
