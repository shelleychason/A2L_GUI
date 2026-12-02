"""Install compatible upstream wheels side by side. Each GUI session pins its engine."""
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler
from zipfile import ZipFile
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
BUNDLED = '3.4.2'
CACHE = Path(os.environ.get('LOCALAPPDATA', Path.home()))/'A2LStudio'/'engines'
DISABLED = CACHE/'automatic-updates-off'
INDEX = 'https://pypi.org/pypi/a2ltool/json'
MAX_WHEEL = 32 * 1024 * 1024

def version(s):
    if not isinstance(s,str) or not re.fullmatch(r'[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}',s):
        return ()
    return tuple(map(int,s.split('.')))

class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def fetch(url,host,limit):
    if urlsplit(url).scheme!='https' or urlsplit(url).netloc!=host:
        raise ValueError('更新源地址无效')
    with build_opener(DirectOnly()).open(url,timeout=10) as response:
        data=response.read(limit+1)
    if len(data)>limit: raise ValueError('更新文件过大')
    return data

def active(cache=CACHE):
    candidates=[]
    try:
        for folder in cache.glob('release-*'):
            ver=folder.name.split('-')[1]
            if version(ver)>version(BUNDLED) and version(ver)[0]==version(BUNDLED)[0]:
                candidates.append((version(ver),ver,folder))
        for _,ver,folder in sorted(candidates,reverse=True):
            exe=folder/'a2ltool.exe'
            try:
                if (folder/'LICENSE-MIT').is_file() and sha256(exe.read_bytes()).hexdigest()==(folder/'sha256.txt').read_text('ascii'):
                    return ver,exe
            except OSError: continue
    except OSError: pass
    return BUNDLED,ROOT/'a2ltool.exe'

def install(data,expected,ver,cache):
    if not version(ver) or sha256(data).hexdigest()!=expected: raise ValueError('发行包 SHA-256 校验失败')
    prefix=f'a2ltool-{ver}'
    cache.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        stage=Path(tmp)/'ready'; stage.mkdir()
        with ZipFile(BytesIO(data)) as wheel:
            def member(name,limit):
                entry=wheel.getinfo(name)
                if entry.file_size>limit: raise ValueError('发行包成员过大')
                return wheel.read(entry)
            metadata=BytesParser().parsebytes(member(prefix+'.dist-info/METADATA',2000000))
            license_expr=metadata.get('License-Expression') or metadata.get('License','')
            if metadata['Name']!='a2ltool' or metadata['Version']!=ver or license_expr.strip() not in ('MIT OR Apache-2.0','Apache-2.0 OR MIT','MIT'):
                raise ValueError('发行包名称、版本或许可证变化，需要人工复核')
            licdir=prefix+'.dist-info/licenses/'
            for name in ('LICENSE-MIT','LICENSE-APACHE'):
                (stage/name).write_bytes(member(licdir+name,1024*1024))
            for entry in wheel.namelist():
                if entry.startswith(licdir) and re.fullmatch(r'NOTICE(?:[.]txt)?',entry[len(licdir):],re.I):
                    (stage/entry[len(licdir):]).write_bytes(member(entry,1024*1024))
            exe=stage/'a2ltool.exe'
            binary=member(prefix+'.data/scripts/a2ltool.exe',64*1024*1024)
            exe.write_bytes(binary)
        def probe(*args):
            return subprocess.run([str(exe),*args],cwd=tmp,capture_output=True,timeout=20,
                                  check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout
        if probe('--version').decode().strip()!='a2ltool '+ver: raise ValueError('引擎版本验证失败')
        help_text=probe('--help')
        if not all(s in help_text for s in (b'--elffile',b'--merge-preference',b'--update-mode',b'--measurement')):
            raise ValueError('新版本缺少编辑器所需命令')
        sample=Path(tmp)/'probe.a2l'
        probe('--create','--output',str(sample))
        if b'/begin MODULE' not in sample.read_bytes(): raise ValueError('引擎运行检查失败')
        (stage/'sha256.txt').write_text(sha256(binary).hexdigest(),'ascii')
        stage.rename(cache/f'release-{ver}-{uuid4().hex[:12]}')

def check(cache=CACHE):
    meta=json.loads(fetch(INDEX,'pypi.org',4*1024*1024))
    current,_=active(cache)
    # A new major or prerelease does not hide a compatible stable release.
    for ver in sorted(meta['releases'],key=version,reverse=True):
        parsed=version(ver)
        if not parsed or parsed[0]!=version(BUNDLED)[0] or parsed<=version(current): continue
        for item in meta['releases'][ver]:
            if item.get('yanked') or not re.fullmatch(r'a2ltool-'+re.escape(ver)+r'-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-win_amd64\.whl',item['filename']):continue
            data=fetch(item['url'],'files.pythonhosted.org',MAX_WHEEL)
            install(data,item['digests']['sha256'],ver,cache)
            return f'已下载并验证 {ver}，下次启动使用'
    return f'当前可用版本 {current}'
