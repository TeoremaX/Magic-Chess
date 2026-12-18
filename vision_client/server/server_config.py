"""One remote-server profile for every Magic Chess MQTT/HTTPS request."""
import os,re
from pathlib import Path
from urllib.parse import urlsplit
HERE=Path(__file__).resolve().parent
DEFAULTS={
    'VISION_REMOTE_HOST':'158.158.16.159',
    'VISION_REMOTE_PORT':'8883',
    'VISION_REMOTE_HTTPS_URL':'https://magicchess-joel.duckdns.org',
    'VISION_REMOTE_CA':'certs/ca.crt',
    'VISION_REMOTE_HTTPS_CA':'',
}
def https_origin(value):
    try:
        p=urlsplit(value.strip())
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ('','/'):
            raise ValueError()
        if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',p.hostname) or (p.port is not None and not 1<=p.port<=65535):raise ValueError()
        return 'https://'+p.netloc.lower()
    except (ValueError,TypeError):
        raise ValueError('URL HTTPS no valida: indica https://servidor[:puerto], sin ruta ni credenciales')
def certificate(value,optional=False):
    if not value and optional:return True
    if not value:raise ValueError('Indica el certificado CA')
    p=Path(value)
    if not p.is_absolute():p=HERE/p
    if not p.is_file():raise ValueError('No se encuentra el certificado CA indicado')
    return str(p)
def profile(values=None,check_certs=False):
    d={k:os.getenv(k,v) for k,v in DEFAULTS.items()}
    if values:d.update({k:values[k] for k in DEFAULTS if k in values})
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',d['VISION_REMOTE_HOST']):raise ValueError('Host MQTT no valido')
    try:port=int(d['VISION_REMOTE_PORT'])
    except (TypeError,ValueError):raise ValueError('Puerto MQTT no valido')
    if not 1<=port<=65535:raise ValueError('Puerto MQTT fuera de rango')
    d['VISION_REMOTE_PORT']=str(port);d['VISION_REMOTE_HTTPS_URL']=https_origin(d['VISION_REMOTE_HTTPS_URL'])
    if check_certs:
        certificate(d['VISION_REMOTE_CA']);certificate(d['VISION_REMOTE_HTTPS_CA'],optional=True)
    return d
def base_url():return https_origin(os.getenv('VISION_REMOTE_HTTPS_URL',DEFAULTS['VISION_REMOTE_HTTPS_URL']))
def https_verify():return certificate(os.getenv('VISION_REMOTE_HTTPS_CA',''),optional=True)
