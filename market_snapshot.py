"""Anonymous public listings only. No account endpoints or runtime credentials."""
import gzip
import hashlib
import json
import math
import os
import re
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import ijson
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MARKET = 'https://market.csgo.com/api/full-export/'
LIS = 'https://lis-skins.com/market_export_json/api_csgo_full.json'


def listing(name, price, wear, seed, stickers, lot, chance):
    if not isinstance(name, str) or len(name)>200 or not name.endswith(')'):
        return None
    try:
        price, wear, seed, chance = float(price), float(wear), int(seed), float(chance)
        if not (0 < price < 1e8 and 0 <= wear <= 1 and 0 <= seed <= 1000
                and 0 <= chance <= 100 and re.fullmatch('[0-9]{1,24}',str(lot))):
            return None
    except (ValueError,TypeError,OverflowError):
        return None
    tag = hashlib.sha256(str(lot).encode()).hexdigest()[:20]
    return [name,price,wear,seed,bool(stickers),tag,chance]


def lis():
    with urlopen(Request(LIS,headers={'User-Agent':'Mozilla/5.0 (cs2-skin-tracker)','Accept-Encoding':'gzip'}),timeout=70) as r:
        src = gzip.GzipFile(fileobj=r) if r.headers.get('Content-Encoding')=='gzip' else r
        for item in ijson.items(src,'items.item',use_float=True):
            if not item.get('unlock_at'):
                yield listing(item.get('name'),item.get('price'),item.get('item_float'),
                              item.get('item_paint_seed'),item.get('stickers'),item.get('id'),100)


def preview(cert):
    # Read numeric attributes only. Discard the original inspection payload.
    raw=bytes.fromhex(cert)
    data=iter(v ^ raw[0] for v in raw[1:-4])
    def number():
        result=0
        for shift in range(0,70,7):
            v=next(data)
            result|=(v & 127)<<shift
            if v<128:
                return result
        raise ValueError()
    wear,seed,stickers=None,0,False
    try:
        while True:
            field,wire=divmod(number(),8)
            if wire==0:
                value=number()
                if field==7:
                    wear=struct.unpack('<f',value.to_bytes(4,'little'))[0]
                if field==8:
                    seed=value
            else:
                size=number() if wire==2 else {1:8,5:4}[wire]
                for _ in range(size):
                    next(data)
                stickers |= field==12
    except StopIteration:
        return wear,seed,stickers


def fetch(part):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+[.]json',part):
        raise ValueError('Invalid export filename')
    with urlopen(MARKET+part,timeout=60) as r:
        return json.load(r)


def mc():
    index=fetch('USD.json')
    with ThreadPoolExecutor(4) as pool:
        for rows in pool.map(fetch,index['items']):
            if not rows:
                raise ValueError('Empty part')
            for row in rows:
                r=dict(zip(index['format'],row))
                try:
                    cert=r.get('inspect_certificate')
                    f,seed,st=preview(cert) if cert else (None,None,False)
                    yield listing(r['market_hash_name'],int(r['price'])/1000,
                                  f if f is not None else r.get('float'),
                                  seed if seed is not None else r.get('paintseed'),
                                  st,r['id'],r.get('chance_to_transfer',100) or 0)
                except (KeyError,ValueError,TypeError,OverflowError):
                    continue


def collect(fn):
    groups={}
    for row in fn():
        if row:
            groups.setdefault(row[0],[]).append(row[1:])
    count=sum(map(len,groups.values()))
    if count<1000:
        raise ValueError('Incomplete export')
    print(fn.__name__,count,flush=True)
    return [int(time.time()),groups]


def seal(blob):
    key=AESGCM.generate_key(256)
    nonce=os.urandom(12)
    public=serialization.load_pem_public_key(Path('books-public.pem').read_bytes())
    wrapped=public.encrypt(key,padding.OAEP(padding.MGF1(hashes.SHA256()),hashes.SHA256(),None))
    return wrapped+nonce+AESGCM(key).encrypt(nonce,blob,b'books-v1')


if __name__=='__main__':
    start=int(time.time())
    with ThreadPoolExecutor(2) as pool:
        jobs={fn.__name__:pool.submit(collect,fn) for fn in (lis,mc)}
        result={}
        for name,job in jobs.items():
            try:
                result[name]=job.result()
            except Exception as exc:
                print(name,type(exc).__name__,getattr(exc,'code',0))
    if result:
        blob=gzip.compress(json.dumps(result,separators=(',',':'),allow_nan=False).encode(),1)
        Path(f'book-{start//1800%20:02d}.bin').write_bytes(seal(blob))
    if len(result)!=2:
        raise SystemExit(1)
