# Turns a public Google Calendar .ics feed into Step Out event documents.
# Usage: python3 -I gcal_import.py FEED.ics STATE REGION TZ SKIP_REGEX OUT.json [OVERRIDES.json]
# Imports events from today up to 10 weeks ahead.
import sys,re,json,hashlib,datetime
from zoneinfo import ZoneInfo
ics,state,region,tzname,skip_re,out=sys.argv[1:7]
OV=json.load(open(sys.argv[7])) if len(sys.argv)>7 else {}
TZ=ZoneInfo(tzname)
raw=open(ics,encoding='utf-8').read().replace('\r\n','\n');raw=re.sub(r'\n[ \t]','',raw)
def unesc(v):return v.replace('\\n','\n').replace('\\,',',').replace('\\;',';')
def pdt(params,v):
    if 'VALUE=DATE' in params and len(v)==8:return datetime.datetime.strptime(v,'%Y%m%d').replace(tzinfo=TZ),True
    if v.endswith('Z'):return datetime.datetime.strptime(v,'%Y%m%dT%H%M%SZ').replace(tzinfo=datetime.timezone.utc).astimezone(TZ),False
    m=re.search(r'TZID=([^;:]+)',params);tz=ZoneInfo(m[1]) if m else TZ
    if m and m[1]=='Australia/Sydney' and state in ('WA','QLD','NT'):tz=TZ  # typed as local wall-clock time
    return datetime.datetime.strptime(v,'%Y%m%dT%H%M%S').replace(tzinfo=tz).astimezone(TZ),False
today=datetime.datetime.now(TZ).replace(hour=0,minute=0,second=0,microsecond=0);horizon=today+datetime.timedelta(weeks=10)
DAYS=['mon','tue','wed','thu','fri','sat','sun']
evs=[];over=set()
for blk in raw.split('BEGIN:VEVENT')[1:]:
    blk=blk.split('END:VEVENT')[0];e={'EXDATE':[]}
    for line in blk.strip().split('\n'):
        if ':' not in line:continue
        k,v=line.split(':',1);n=k.split(';')[0]
        if n in('DTSTART','DTEND','RECURRENCE-ID'):e[n]=pdt(k,v)
        elif n=='EXDATE':
            for x in v.split(','):e['EXDATE'].append(pdt(k,x)[0].date())
        else:e[n]=unesc(v)
    if 'DTSTART' in e:evs.append(e)
for e in evs:
    if 'RECURRENCE-ID' in e:over.add((e.get('UID'),e['RECURRENCE-ID'][0].date()))
def occ(e):
    s,allday=e['DTSTART'];r=e.get('RRULE','')
    if not r:return [s] if s>=today else []
    m=re.search(r'UNTIL=(\d{8})(T(\d{6})Z?)?',r)
    until=pdt('',m[1]+(m[2] or ''))[0] if m and m[2] else (datetime.datetime.strptime(m[1],'%Y%m%d').replace(tzinfo=TZ) if m else None)
    cnt=int(re.search(r'COUNT=(\d+)',r)[1]) if 'COUNT=' in r else None
    iv=int((re.search(r'INTERVAL=(\d+)',r) or [0,1])[1]);res=[]
    if 'FREQ=WEEKLY' in r:
        d=s;i=0
        while d<=horizon and (until is None or d<=until) and (cnt is None or i<cnt):
            if d>=today and d.date() not in e['EXDATE'] and (e.get('UID'),d.date()) not in over:res.append(d)
            d=d+datetime.timedelta(weeks=iv);i+=1
    elif 'FREQ=MONTHLY' in r and re.search(r'BYDAY=(\d)([A-Z]{2})',r):
        m2=re.search(r'BYDAY=(\d)([A-Z]{2})',r);nth=int(m2[1]);wd=['MO','TU','WE','TH','FR','SA','SU'].index(m2[2])
        y,mo=today.year,today.month
        for _ in range(4):
            first=datetime.datetime(y,mo,1,s.hour,s.minute,tzinfo=TZ);off=(wd-first.weekday())%7
            d=first+datetime.timedelta(days=off+7*(nth-1))
            if today<=d<=horizon and (until is None or d<=until) and d.date() not in e['EXDATE']:res.append(d)
            mo+=1
            if mo>12:mo=1;y+=1
    return res
def clean_desc(desc):
    t=re.sub(r'<br\s*/?>','\n',desc);t=re.sub(r'<[^>]+>','',t).replace('&amp;','&').replace('\u00a0',' ')
    lines=[x.strip(' -*•') for x in t.split('\n')]
    lines=[x for x in lines if len(x)>25 and 'http' not in x and not re.search(r'(?i)calendar|listed|listing',x)]
    return (lines[0][:220] if lines else '')
def first_url(e):
    cands=[e.get('URL','')]+re.findall(r'https://[^\s<>"\')\]]+',e.get('DESCRIPTION',''))
    for u in cands:
        u=u.rstrip('.,;').replace('&amp;','&')
        if u.startswith('https://') and not re.search(r'whatsapp|drive\.google|calendar\.google|wa\.me',u) and len(u)<200:return u
    return ''
def styles(t):
    t=t.lower();s=[]
    for k,v in [('bachat','Bachata'),('salsa','Salsa'),('mambo','Salsa'),('timba','Salsa'),('kizomba','Kizomba'),('zouk','Zouk')]:
        if k in t and v not in s:s.append(v)
    return (s or ['Bachata'])[:2]
def city(loc):
    m=re.search(r'([A-Z][A-Za-z\' .]+?),?\s+(?:VIC|SA|QLD|ACT|NT|NSW|WA|TAS)\b\s*\d{0,4}',loc)
    if m:return m[1].split(',')[-1].strip()
    return region
docs={};seen={}
for e in evs:
    if 'RECURRENCE-ID' in e and not e.get('RRULE'):pass
    t=re.sub(r'\s+',' ',e.get('SUMMARY','')).strip()
    if not t or re.search(r'(?i)cancel',t) or e.get('STATUS')=='CANCELLED':continue
    if skip_re and re.search(skip_re,t,re.I):continue
    r=e.get('RRULE','');iv=int((re.search(r'INTERVAL=(\d+)',r) or [0,1])[1])
    O=occ(e)
    if not O:continue
    s=e['DTSTART'][0];en=e.get('DTEND',(None,))[0];allday=e['DTSTART'][1]
    dur=(en-s) if en else None;multi=dur and dur.total_seconds()>20*3600
    loc=re.sub(r'\s+',' ',e.get('LOCATION','')).replace(', Australia','').strip(' ,📍')
    typ='festival' if (multi or re.search(r'(?i)festival|congress|weekender',t)) else 'workshop' if re.search(r'(?i)workshop|bootcamp',t) else 'social'
    base={'imported':True,'title':t[:90],'type':typ,'styles':styles(t+' '+e.get('DESCRIPTION','')[:300]),'state':state,'region':region,'city':city(loc)[:50],
          'venue':loc[:80],'start':'' if allday else s.strftime('%H:%M'),'end':'' if (allday or not en or multi) else en.strftime('%H:%M'),
          'price':'','level':'All levels','org':'','url':first_url(e),'desc':clean_desc(e.get('DESCRIPTION','')),'created':'2026-12-18T05:00:00Z'}
    if 'FREQ=WEEKLY' in r and iv==1 and not multi:
        key=(t.lower(),O[0].weekday())
        if key in seen and seen[key][1]>=s:continue
        id='imp-gc-'+hashlib.md5((e.get('UID','')+s.isoformat()).encode()).hexdigest()[:12]
        if key in seen:docs.pop(seen[key][0],None)
        seen[key]=(id,s)
        d=dict(base,date=O[0].date().isoformat(),endDate='',ongoing=True,weekly=True)
        d['desc']=(d['desc']+' Weekly on '+O[0].strftime('%A')+'s.').strip()
        docs[id]=d
    else:
        for o in O:
            id='imp-gc-'+hashlib.md5((e.get('UID','')+o.isoformat()).encode()).hexdigest()[:12]
            d=dict(base,date=o.date().isoformat(),endDate=((o+dur).date().isoformat() if multi else ''),start=base['start'] if allday else o.strftime('%H:%M'))
            if iv==2:d['desc']=(d['desc']+' Fortnightly.').strip()
            docs[id]=d
for k,d in docs.items():
    d['title']=re.sub(r'^[^\w(]+','',d['title']).strip()
    for pat,f in OV.items():
        if re.search(pat,d['title'],re.I):
            for a,b in f.items():
                d[a]=b.replace('{day}',datetime.date.fromisoformat(d['date']).strftime('%A')) if isinstance(b,str) else b
json.dump(docs,open(out,'w'),ensure_ascii=False,indent=0)
for k,d in sorted(docs.items(),key=lambda x:x[1]['date']):print(d['date'],d['start'],d.get('weekly',''),'|',d['title'][:45],'|',d['city'],'|',d['venue'][:40],'|',d['styles'],'|',d['url'][:50],'|',d['desc'][:70])
