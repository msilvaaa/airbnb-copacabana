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
def easter(year):
    a=year%19
    b,c=divmod(year,100)
    h=(19*a+b-b//4-(b-(b+8)//25+1)//3+15)%30
    k=(32+2*(b%4)+2*(c//4)-h-c%4)%7
    month,day=divmod(h+k-7*((a+11*h+22*k)//451)+114,31)
    return datetime.date(year,month,day+1)

def holiday(title,published):
    import unicodedata
    text=unicodedata.normalize('NFKD',title.lower()).encode('ascii','ignore').decode()
    if re.search(r'\b(encerrou|fechou|registrou|balanco|passado|teve)\b',text):return
    year=published.year
    rules=[
        ('reveillon|ano novo','Réveillon',12,31),
        ('natal','Natal',12,25),('sao sebastiao','São Sebastião',1,20),
        ('tiradentes|21 de abril','Tiradentes',4,21),('sao jorge|23 de abril','São Jorge',4,23),
        ('trabalhador|dia do trabalho|1 de maio','Dia do Trabalho',5,1),
        ('independencia|7 de setembro','Independência',9,7),
        ('aparecida|12 de outubro','Nossa Senhora Aparecida',10,12),
        ('finados|2 de novembro','Finados',11,2),
        ('proclamacao|15 de novembro','Proclamação da República',11,15),
        ('consciencia negra|20 de novembro','Consciência Negra',11,20)]
    events=[]
    for pattern,label,month,day in rules:
        if re.search(r'\b(?:'+pattern+r')\b',text):
            events.append((label,datetime.date(year+int(month==1 and published.month==12),month,day)))
    for pattern,label,offset in [('carnaval','Carnaval',-47),('pascoa|semana santa|sexta.feira santa','Semana Santa',-2),('corpus christi','Corpus Christi',60)]:
        if re.search(pattern,text):
            events.append((label,easter(year+int(published.month==12 and offset==-47))+datetime.timedelta(days=offset)))
    if len(events)!=1:return
    label,date=events[0]
    if not 0<(date-published).days<=120:return
    allowed={date.year}
    if label=='Réveillon':allowed.add(date.year+1)
    if any(int(y) not in allowed for y in re.findall(r'\b20\d\d\b',text)):return
    return label,date

def hotels(db):
    today=datetime.datetime.now(rio).date()
    page=get('https://sindhoteisrj.com.br/?s=ocupacao').decode()
    articles=re.findall(r'<article\b.*?</article>',page,re.S|re.I)
    if not articles:raise ValueError('Busca indisponível')
    old=db.get('hotel',{})
    options=[old] if old.get('eventDate','')>today.isoformat() else []
    for article in articles:
        link=re.search(r'href="(https://sindhoteisrj\.com\.br/noticias/[a-z0-9-]+/?)"',article)
        stamp=re.search(r'datetime="([\d-]{10})',article)
        if not link or not stamp:continue
        published=datetime.date.fromisoformat(stamp[1])
        if not 0<=(today-published).days<120:continue
        url=link[1]
        heading=re.search(r'<h[1-6]\b[^>]*>(.*?)</h[1-6]>',article,re.S)
        title=html.unescape(re.sub('<[^>]+>',' ',heading[1])) if heading else url.split('/')[-1].replace('-',' ')
        event=holiday(title,published)
        if not event or event[1]<=today:continue
        label,date=event
        raw=get(url).decode()
        content=re.search(r'<article\b.*?</article>',raw,re.S)
        body=html.unescape(re.sub('<[^>]*>',' ',content[0] if content else raw))
        m=re.search(r'(Leme\s*(?:[/–-]|e)\s*Copacabana|Copacabana\s*(?:[/–-]|e)\s*Leme)(?:\s+a\s+|[\s:(–-]*)(\d{1,3}(?:[.,]\d+)?)\s*%',body,re.I)
        if m and float(m[2].replace(',','.'))<=100:
            period=f'{date.year}/{date.year+1}' if label=='Réveillon' else date.strftime('%d/%m/%Y')
            options.append(dict(date=stamp[1],eventDate=date.isoformat(),url=url,pct=m[2],title=f'Prévia de {label} · {period} · Copacabana e Leme'))
    db['hotel']=min(reversed(options),key=lambda h:(h['eventDate'],-int(h['date'].replace('-','')))) if options else dict(date='',eventDate='',url='',pct='',title='Aguardando pesquisa para um feriado futuro.')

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
