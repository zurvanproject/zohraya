"""One local private-dialogue turn. Print to operator and return only a sealed reply."""
import base64, hashlib, http.client, json, os, pwd, ssl, subprocess, sys, tempfile, time
from pathlib import Path

RECIPIENT = b"""-----BEGIN CERTIFICATE-----
MIIEDzCCAnegAwIBAgIUL2/drkB3w57bpNEjWaXGdT5wk5MwDQYJKoZIhvcNAQEL
BQAwFzEVMBMGA1UEAwwMc2luZ2xlLXJlcGx5MB4XDTI2MTIyMjEyNDU0MFoXDTI2
MTIyNDEyNDU0MFowFzEVMBMGA1UEAwwMc2luZ2xlLXJlcGx5MIIBojANBgkqhkiG
9w0BAQEFAAOCAY8AMIIBigKCAYEAzlVAudM7mTNiPUAEO+vFxL+Nc2JHz/JUemoo
l7n0CDeT8eR/gh+cH5Kx0RtPCx5AMmHdDJjyHz/6Ukr1/ROJJpm5JFk1nFGmcJQn
5el/bWDYKvo5srpelquh76KcNt2vgzsGL0mLl9+P5yMVdeQe/CbT3RCIJ/ni35jn
IGN264ihxToT5N2jxKEiIEEhH3ZFxJOsmTroMiosiWH4NpF1jzWky8oDd/5/hbMD
mca9SgZU36BhZ9Do52Q3IFBXaWZ/xOt02+pavUPFtd03YTIH6OYBO6AFmaQMVcnU
j1DC7n+rdjne/eXmQM+9r/Czoydl+i6/GcJsIBREl061jMdn9dcQK29aiV80cCKp
s3zTwtEnms0RanggMWzv0K1RdQJ+YZgi2tMb1k4PvNBYdQ9imIkaJTdfr/iXWV/1
dcgQt/tY27Qw7i1mZlpCUDbmTJdzuTTcOZA8E+AKl4qVB/65qA+3VutuV6ab90m6
bC3YhsrGQvTWrsk4wbhXbKPyHivPAgMBAAGjUzBRMB0GA1UdDgQWBBSCnqWEaURX
ZzaYakdu/egCn8kAGzAfBgNVHSMEGDAWgBSCnqWEaURXZzaYakdu/egCn8kAGzAP
BgNVHRMBAf8EBTADAQH/MA0GCSqGSIb3DQEBCwUAA4IBgQCsyum+m6UunZcZlFv/
YnGgpXEHCHKqGemfay+141bEn5/SIygTBVEOPnHpkRFMk3Sp7vt6HwJ4nOhZzGMF
msZMvGdmoroTUklYbxX83MsmDLQ5e+vk0LEp+p+5vdvX9UR/6XhUIgu5fMjiY5ZG
K+Iq7wPnC2rXff3pSS2K3uLQoQ4Mpsb0K7POS208S/NKgG8YcvzYjYhvEBGR2uwE
ZemiztTL9dI765bEUud0oeO6jE72TzKbGUVBJz5Ztv74Z2e5JFOgcbmP2ekHJJf1
1asun4C/Gp5ZikI9f1d/+vX64rb/uOx1uh8+3N107MAcH8zJXNFIGKQco2FlhPRR
7KFEDmRQv5rpaIuoa59fakk0Vu4B5oD2LJBonQPhNwMWdqRA9b8dJPwa9/ZO7gHY
woJwakYOQkvDRUgGMakbMihtoIzfB2rVsc9FExFos6AfGMaxFPac9r9UtP40Hsij
88upBwQ5Lc4Jpl6kdFArdkYbtI1TaHznXUXLsQEYa24BbI8=
-----END CERTIFICATE-----
"""
TAG = hashlib.sha256(RECIPIENT).hexdigest()[:24]
HOME = Path('/var/lib/nasuraya')
ENDPOINT = '/repos/zurvanproject/zohraya/issues/212/comments'

def seal(payload):
    with tempfile.TemporaryDirectory() as td:
        cert = Path(td)/'public.pem'
        cert.write_bytes(RECIPIENT)
        data = subprocess.run(['/usr/bin/openssl','cms','-encrypt','-binary',
            '-aes-256-gcm','-outform','DER','-recip',str(cert),'-keyopt',
            'rsa_padding_mode:oaep','-keyopt','rsa_oaep_md:sha256'],
            input=json.dumps(payload,ensure_ascii=False).encode(),capture_output=True,
            timeout=10,check=True).stdout
    if not 400 < len(data) < 8192:
        raise ValueError('bad envelope')
    return 'NASU-DIALOGUE-SEALED/1 '+TAG+'\n'+base64.b64encode(data).decode('ascii')

def post(body):
    token_file=HOME/'github-token'
    if token_file.is_symlink() or not token_file.is_file():
        raise ValueError('token unavailable')
    token=token_file.read_text().strip()
    if not token or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError('invalid token')
    conn=http.client.HTTPSConnection('api.github.com',timeout=25,context=ssl.create_default_context())
    try:
        conn.request('POST',ENDPOINT,json.dumps({'body':body}).encode(),
            {'Authorization':'Bearer '+token,'Content-Type':'application/json',
             'User-Agent':'Nasuraya-Single-Reply','Accept':'application/vnd.github+json'})
        res=conn.getresponse()
        if res.status!=201:
            raise RuntimeError('post not confirmed')
        ack=json.loads(res.read(65536))
        if ack['body']!=body or ack['user']['login']!='zurvanproject':
            raise ValueError('unexpected receipt')
        print('RECEIVED',int(ack['id']),flush=True)
    finally:
        conn.close()

def ask(root, message, folder):
    sys.path.insert(0,str(root))
    from tools import nasu_private_dialogue as d
    if d.MODEL!='qwen3:4b-instruct' or d.CHAT_URL!='http://127.0.0.1:11434/api/chat':
        raise ValueError('unexpected model or address')
    class DirectOnly(d.urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    local=d.urllib.request.build_opener(d.urllib.request.ProxyHandler({}), DirectOnly())
    class Local:
        def open(self, req, timeout):
            if req.full_url!=d.CHAT_URL:
                raise ValueError('nonlocal request')
            return local.open(req,timeout=300)
    # This process only. No changes to the installed model, module or services.
    old=d.urllib.request.build_opener
    db=d.open_dialogue(folder/'dialogue.sqlite3')
    try:
        d.urllib.request.build_opener=lambda *args: Local()
        return d.turn(db,message)
    finally:
        d.urllib.request.build_opener=old
        db.close()

def main():
    os.umask(0o077)
    if pwd.getpwuid(os.geteuid()).pw_name!='nasuraya' or len(sys.argv)!=2 or not 1<=len(sys.argv[1])<=500:
        raise SystemExit('Use the nasuraya account and one question.')
    folder=Path.home()/'.local/state/nasuraya/private-dialogue'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    root=next((x for x in (HOME/'zohraya',Path('/opt/zohraya'))
               if (x/'tools/nasu_private_dialogue.py').is_file()),None)
    if not root:
        raise SystemExit('Private dialogue checkout missing.')
    marker=folder/('single-'+TAG)
    try:
        marker.mkdir(mode=0o700)
    except FileExistsError:
        raise SystemExit('Already attempted. No repeat.')
    print('Local dialogue requested. Please wait.',flush=True)
    try:
        reply=ask(root,sys.argv[1],folder)
        print(reply,flush=True)
        result={'id':TAG,'status':'ok','model':'qwen3:4b-instruct','reply':reply}
    except Exception as exc:
        print('Local dialogue failed:',type(exc).__name__,flush=True)
        result={'id':TAG,'status':'failed','error':type(exc).__name__}
    try:
        sealed=seal(result)
        (marker/'sealed.txt').write_text(sealed)
        post(sealed)
    except Exception as exc:
        print('Private delivery unconfirmed:',type(exc).__name__,'. No retry.',flush=True)
        raise SystemExit(1)

if __name__=='__main__':
    main()
