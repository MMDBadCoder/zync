#!/usr/bin/env bash
set +x
set -eu
# Zync read-only diagnostics. Edit between the single quotes.
URL=''       # Example: https://mail.example.org (no /zimbra path)
USERNAME=''  # Example: you@example.org
PASSWORD=''  # Optional. Leave blank for a hidden prompt (recommended).
# Keep this script private. Share only the generated zync-*.log file.
# Requires Bash, Python 3.9+ and curl.
export ZIMBRA_URL="${URL:-${ZIMBRA_URL:-}}"
export ZIMBRA_USERNAME="${USERNAME:-${ZIMBRA_USERNAME:-}}"
export ZIMBRA_PASSWORD="${PASSWORD:-${ZIMBRA_PASSWORD:-}}"
umask 077
exec python3 - <<'PY'
import os, sys, re, json, subprocess, getpass, tempfile
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urljoin, quote
from xml.etree import ElementTree as ET
from collections import Counter

def setting(name, label):
    value = os.environ.pop('ZIMBRA_'+name, '')
    if value:
        return value
    with open('/dev/tty') as tty:
        if name == 'PASSWORD':
            return getpass.getpass(label)
        print(label, end='', flush=True)
        return tty.readline().strip()

def origin(url):
    p = urlsplit(url)
    if p.scheme != 'https' or not p.hostname or p.username is not None or p.query or p.fragment or re.search(r'[\s\\\x00-\x1f]',url):
        raise ValueError
    return p.hostname, p.port or 443

def main():
    base = setting('URL','Zimbra HTTPS origin (https://mail.example.org): ').rstrip('/')
    host = origin(base)
    if urlsplit(base).path:
        sys.exit('Enter only the HTTPS origin, without a webmail path.')
    user = setting('USERNAME','Zimbra email: ')
    password = setting('PASSWORD','Password or app password: ')
    if not user or ':' in user or user in ('.','..') or not password or re.search(r'[\x00-\x1f]', user+password):
        sys.exit('Invalid credentials format.')
    auth = (user+':'+password).replace('\\','\\\\').replace('"','\\"')
    home = base+'/dav/'+quote(user,safe='@')+'/'
    report = {'version':1,'requests':[], 'window_days':{'past':7,'future':30}}
    D = '{DAV:}'
    C = '{urn:ietf:params:xml:ns:caldav}'
    ns = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"'
    def request(label, method, url, body='', depth=1):
        row = {'step':label}
        report['requests'].append(row)
        print('Checking',label,flush=True)
        args = ['curl','-q','--config','-','--basic','--silent','--globoff','--proto','=https',
                '--connect-timeout','10','--max-time','45','--max-filesize','16777216',
                '-X',method,'-w','\n%{http_code}','--url',url]
        if body:
            args += ['-H','Depth: '+str(depth),'-H','Content-Type: application/xml; charset=utf-8','--data-binary',body]
        else:
            args += ['-i']
        result = subprocess.run(args,input=('user = "'+auth+'"\n').encode(),capture_output=True)
        if result.returncode:
            row['curl_error']=result.returncode
            return None
        data, _, status = result.stdout.rpartition(b'\n')
        row['http']=int(status)
        if status in (b'401',b'407',b'429'):
            raise StopIteration
        if not body:
            headers = b','.join(re.findall(rb'(?im)^(?:allow|dav):([^\r\n]*)',data)).lower()
            row['advertised']=[x for x in ['calendar-access','propfind','report','sync-collection'] if x.encode() in headers]
            return
        if b'<!DOCTYPE' in data.upper():
            row['format']='doctype'
            return
        try:
            root=ET.fromstring(data)
        except ET.ParseError:
            row['format']='unparsed'
            return
        if root.tag != D+'multistatus':
            row['format']='other'
            return
        responses=root.findall(D+'response')
        row['responses']=len(responses)
        row['propstat']=dict(Counter(m.group(1) for node in root.iter(D+'status')
            if (m:=re.match(r'HTTP/\S+ ([1-5]\d\d)\b',node.text or ''))))
        return responses

    def props(response):
        for part in response.findall(D+'propstat'):
            if ' 200' in part.findtext(D+'status',''):
                yield from part.findall(D+'prop/*')

    def summarize(items):
        fields=set('UID DTSTART DTEND DURATION SUMMARY DESCRIPTION LOCATION STATUS CLASS TRANSP ORGANIZER ATTENDEE URL RRULE RDATE EXDATE RECURRENCE-ID SEQUENCE LAST-MODIFIED DTSTAMP CATEGORIES ATTACH COLOR'.split())
        counts=Counter()
        for item in items:
            for prop in props(item):
                if prop.tag==D+'getetag' and prop.text:
                    counts['etag']+=1
                if prop.tag!=C+'calendar-data':
                    continue
                counts['calendar_data']+=1
                inside=False
                for line in re.sub(r'\r?\n[ \t]','',prop.text or '').splitlines():
                    key,_,value=line.partition(':')
                    name=key.split(';')[0].upper()
                    if name=='BEGIN':
                        inside=value.upper()=='VEVENT'
                        if value.upper() in ('VEVENT','VALARM','VTIMEZONE'):
                            counts[value.upper()]+=1
                    elif name=='END':
                        inside=False
                    elif inside and name in fields:
                        counts[name]+=1
                        if name in ('DTSTART','DTEND','RECURRENCE-ID'):
                            kind=('date' if re.fullmatch(r'\d{8}',value) else 'tzid' if ';TZID=' in key.upper()
                                  else 'utc' if value.endswith('Z') else 'floating_or_other')
                            counts[name+'_'+kind]+=1
        report['requests'][-1]['counts']=dict(counts)

    def run():
        discover=f'<d:propfind {ns}><d:prop><d:resourcetype/><d:displayname/><d:sync-token/><c:supported-calendar-component-set/><c:calendar-timezone/></d:prop></d:propfind>'
        items=request('discovery','PROPFIND',home,discover)
        if items is None:
            return
        calendars=[]
        for item in items:
            ps=list(props(item))
            if not any(p.tag==D+'resourcetype' and p.find(C+'calendar') is not None for p in ps):
                continue
            components=[c.get('name') for p in ps for c in p.iter(C+'comp')]
            if components and 'VEVENT' not in components:
                continue
            href=item.findtext(D+'href')
            if not href:
                continue
            try:
                url=urljoin(home,href)
                if origin(url)!=host or not urlsplit(url).path.startswith('/dav/'):
                    continue
            except ValueError:
                continue
            calendars.append((url,[k for k in ('displayname','sync-token','calendar-timezone','supported-calendar-component-set')
                                    if any(p.tag in (D+k,C+k) for p in ps)]))
        report['discovered']=len(calendars)
        if not calendars:
            calendars=[(home+'Calendar/',[])]
            report['default_fallback']=True
        calendars.sort(key=lambda pair:not pair[0].rstrip('/').endswith('/Calendar'))
        now=datetime.now(timezone.utc)
        start,end=[(now+timedelta(days=n)).strftime('%Y%m%dT%H%M%SZ') for n in (-7,30)]
        bounds=f'start="{start}" end="{end}"'
        for i,(url,features) in enumerate(calendars[:3],1):
            label='calendar '+str(i)
            request(label+' capabilities','OPTIONS',url)
            report['requests'][-1]['properties']=features
            for mode,extra in [('raw',''),('expanded',f'<c:expand {bounds}/>')]:
                query=f'''<c:calendar-query {ns}>
                <d:prop><d:getetag/><c:calendar-data>{extra}</c:calendar-data></d:prop>
                <c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">
                <c:time-range {bounds}/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>'''
                events=request(label+' '+mode,'REPORT',url,query)
                if events is not None:
                    summarize(events)
    try:
        run()
    except StopIteration:
        pass
    with tempfile.NamedTemporaryFile(mode='w',prefix='zync-',suffix='.log',dir='.',delete=False) as f:
        json.dump(report,f,indent=2,sort_keys=True)
        print('Review and share only',os.path.basename(f.name))
try:
    main()
except FileNotFoundError:
    sys.exit('Check that curl is installed and run in an interactive terminal.')
except (OSError,ValueError):
    sys.exit('Check the HTTPS origin, terminal and directory permissions.')
PY
