import os, json, subprocess, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name('zimbra-probe.sh')

class ProbeTests(unittest.TestCase):
    def probe(self, scenario='', url='https://private.example'):
        with tempfile.TemporaryDirectory() as d:
            mock = Path(d)/'curl'
            mock.write_text("""#!/usr/bin/env python3
import sys, os
from xml.etree import ElementTree as ET
args=sys.argv
assert 'secret' in sys.stdin.read() and 'secret' not in str(args)
assert args[args.index('--url')+1].startswith('https://private.example/')
scenario=os.environ['SCENARIO']
if scenario=='auth':
    print('private\\n401',end='')
    exit()
if scenario=='html':
    print('<html>private</html>\\n200',end='')
    exit()
if 'OPTIONS' in args:
    print('DAV: calendar-access\\n200',end='')
    exit()
ET.fromstring(args[-1])
if 'PROPFIND' in args:
    data='<d:resourcetype><c:calendar/></d:resourcetype><d:displayname>private</d:displayname>'
else:
    data='<d:getetag>private</d:getetag><c:calendar-data>BEGIN:VEVENT\\nSUMMARY:private\\nDTSTART;VALUE=DATE:20260601\\nEND:VEVENT</c:calendar-data>'
href='https://other.example/dav/private/' if scenario=='external' else '/dav/private/Work/'
print(f'<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:href>{href}</d:href><d:propstat><d:prop>{data}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>\\n207',end='')
""")
            mock.chmod(0o700)
            env=dict(os.environ, PATH=d+':'+os.environ['PATH'], SCENARIO=scenario,
                     ZIMBRA_URL=url,ZIMBRA_USERNAME='private',ZIMBRA_PASSWORD='secret')
            result=subprocess.run([SCRIPT],cwd=d,env=env,capture_output=True)
            if url.startswith('http:'):
                self.assertNotEqual(result.returncode,0)
                self.assertFalse(list(Path(d).glob('*.log')))
                return
            self.assertEqual(result.returncode,0,result.stderr)
            file,=Path(d).glob('*.log')
            self.assertEqual(file.stat().st_mode & 0o777,0o600)
            raw=file.read_text()
            self.assertNotRegex(raw,'private|secret|20260601')
            return json.loads(raw)

    def test_calendar(self):
        rows=self.probe()['requests']
        self.assertEqual(len(rows),4)
        for row in rows[2:]:
            self.assertEqual(row['counts']['DTSTART_date'],1)
            self.assertEqual(row['counts']['SUMMARY'],1)

    def test_auth_stops(self):
        self.assertEqual(self.probe('auth')['requests'],[dict(step='discovery',http=401)])

    def test_external_link_ignored(self):
        result=self.probe('external')
        self.assertEqual(result['discovered'],0)
        self.assertEqual(result['requests'][-1]['http'],207)

    def test_login_page(self):
        self.assertEqual(self.probe('html')['requests'][0]['format'],'other')

    def test_insecure_url(self):
        self.probe(url='http://private.example')
