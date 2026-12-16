from concurrent.futures import ThreadPoolExecutor
import csv,gzip,io,json,html,re,urllib.request,datetime,os
from pathlib import Path
from collections import Counter
from zoneinfo import ZoneInfo
rio=ZoneInfo('America/Sao_Paulo')
path=Path(__file__).resolve().parents[1]/'mercado.json'

def get(url):
    req=urllib.request.Request(url,headers={'User-Agent':'CopacabanaDashboard/1.0'})
    with urllib.request.urlopen(req,timeout=15) as response:
        return response.read()
def air(db):
    page=get('https://insideairbnb.com/get-the-data/').decode()
    date=max(re.findall(r'data.insideairbnb.com/brazil/rj/rio-de-janeiro/(\d{4}-\d\d-\d\d)/data/calendar.csv.gz',page))
    if db.get('air',{}).get('date','')>=date:return
    base='https://data.insideairbnb.com/brazil/rj/rio-de-janeiro/'+date+'/'
    def read(part):
        return Path(part.split('/')[-1]).read_bytes() if os.getenv('LOCAL_SAMPLE') else get(base+part)
    ids={r['id'].encode() for r in csv.DictReader(io.StringIO(read('visualisations/listings.csv').decode('utf-8-sig'))) if r['neighbourhood']=='Copacabana'}
    total,closed=Counter(),Counter()
    with gzip.GzipFile(fileobj=io.BytesIO(read('data/calendar.csv.gz'))) as f:
        assert next(f).startswith(b'listing_id,date,available,')
        for line in f:
            key,d,a,*_=line.split(b',',3)
            if key in ids and a in (b'f',b't'):
                total[d]+=1
                closed[d]+=a==b'f'
    days={d.decode():[closed[d],n] for d,n in sorted(total.items()) if n>100}
    if len(days)<30:raise ValueError('Calendário incompleto')
    db['air']=dict(date=date,days=days)
def hotels(db):
    root='https://sindhoteisrj.com.br/'
    page=get(root+'?s=ocupacao').decode()
    articles=re.findall(r"<article\b.*?</article>",page,re.S|re.I)
    page=" ".join(articles) or page
    urls=list(dict.fromkeys(re.findall(r'href="(https://sindhoteisrj\.com\.br/noticias/[a-z0-9-]+/?)"',page)))
    if not urls:raise ValueError('Busca indisponível')
    for url in urls[:8]:
        page=get(url)
        raw=page.decode()
        dt=re.search(r'published_time" content="([0-9-]{10})',raw)
        if not dt:continue
        if dt[1]<=db.get('hotel',{}).get('date',''):break
        body=html.unescape(re.sub('<[^>]*>',' ',raw))
        m=re.search(r'(Leme\s*(?:[/–-]|e)\s*Copacabana|Copacabana\s*(?:[/–-]|e)\s*Leme)(?:\s+a\s+|[\s:(–-]*)(\d{1,3}(?:[.,]\d+)?)\s*%',body,re.I)
        if m and float(m[2].replace(',','.'))<=100:
            db['hotel']=dict(date=dt[1],url=url,pct=m[2],title=html.unescape(re.search('<title>(.*?)</title>',raw,re.S)[1]).split(' - HotéisRIO')[0])
            if url.endswith('/hoteis-do-rio-tem-7993-de-ocupacao-a-15-dias-do-reveillon'):
                db['hotel']['title']='Prévia do Réveillon 2026/2027 · Copacabana e Leme'
            break
def update(db):
    def check(task):
        name,run=task
        try:
            run(db)
            checked=datetime.datetime.now(rio)
            db[name]['checked']=checked.date().isoformat()
            db[name]['checkedTime']=checked.strftime('%H:%M')
        except Exception as err:
            print(name,str(err))
            return name
    with ThreadPoolExecutor(max_workers=2) as pool:
        return [name for name in pool.map(check,[('air',air),('hotel',hotels)]) if name]

if __name__=='__main__':
    db=json.loads(path.read_text())
    errors=update(db)
    path.write_text(json.dumps(db,ensure_ascii=False,indent=1)+'\n')
    if errors:raise SystemExit(str(errors))
