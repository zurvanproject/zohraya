"""Integration with a synthetic V4 and an ephemeral HTTP server, never the VPS."""
import contextlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import threading
import time
import unittest
from unittest.mock import patch

from tools import nasu_fa3_v5 as v

SOURCE = """
import json
print('NASURAYA MEMORY BRIDGE V4')
def ask(route,obj):
    if route=='chat': raise AssertionError('unadapted chat')
    return route
assert ask('tags',{})=='tags'
chat=[]
while True:
    q=input('> ').strip()
    if q=='/exit': break
    if q=='/clear':
        chat=[]
        continue
    msg=json.dumps(dict(question=q,chapter='chapter11',notes=['private-fixture']))
    try:
        r=ask('chat',dict(model='fixture',stream=False,think=False,messages=chat+[dict(role='user',content=msg)]))
    except Exception as e:
        print(e)
        continue
    a=r['message']['content']
    print(a)
    chat=(chat+[dict(role='user',content=q[:400]),dict(role='assistant',content=a[:650])])[-4:]
"""


def frame(piece='', done=False, reason=None):
    return json.dumps(dict(message=dict(content=piece), done=done,
                           done_reason=reason)).encode()+b'\n'


GOOD = [frame('در'), frame('ود'), frame('!', True, 'stop')]


class Bridge(unittest.TestCase):
    def run_console(self, prompts, replies):
        transcript = io.StringIO()
        inputs = iter(prompts + ['/exit'])
        session = v.Console('کاربر', lambda label: next(inputs))
        ns = dict(input=session.prompt, _fa5_bind=session.bind)
        with contextlib.redirect_stderr(transcript), contextlib.redirect_stdout(transcript), \
                patch.object(v, 'request', side_effect=replies) as send:
            exec(v.prepare(SOURCE, 'fixture.py'), ns)
        return ns['chat'], [call.args[0] for call in send.call_args_list], transcript.getvalue()

    def test_questions_and_context(self):
        result = v.collect(io.BytesIO(b''.join(GOOD)), lambda: None)
        chat, bodies, log = self.run_console(['/test','/self'], [result]*3)
        self.assertIn("completed=3", log)
        self.assertEqual(len(chat),4)
        self.assertNotIn('private-fixture',log)
        for i,b in enumerate(bodies):
            self.assertTrue(b['stream'])
            self.assertFalse(b['think'])
            self.assertEqual(len(b['messages']),2+2*i)
            p=b['messages'][0]['content']
            for word in ('ناسورایا','روباه آبی','یگانگی','زوروان','ChatGPT','کاربر'):
                self.assertIn(word,p)
            self.assertIn('پاسخ پیشین کامل رسید' if i else 'هنوز پاسخی', p)
            u=json.loads(b['messages'][-1]['content'])
            self.assertEqual(u['question'],v.QUESTIONS[i])
            self.assertEqual(u['notes'],['private-fixture'])

    def test_retry_explicit_only(self):
        result = v.collect(io.BytesIO(b''.join(GOOD)), lambda: None)
        q = 'نامهٔ بلند ' * 200 + 'پرسش پایانی'
        chat, bodies, log = self.run_console([q,'/retry','/retry'], [v.Failure('FIRST_TIMEOUT'), result])
        self.assertEqual(len(bodies),2)
        self.assertIn('FIRST_TIMEOUT', log)
        self.assertEqual(len(chat),2)
        self.assertEqual(bodies[-1]['messages'][-1]['content'], q)
        self.assertNotIn('private-fixture',str(bodies[-1]))
        self.assertLess(bodies[-1]['options']['num_predict'],bodies[0]['options']['num_predict'])

    def test_clear_forgets_failure(self):
        chat, bodies, _ = self.run_console(['سلام','/clear','/retry'], [v.Failure('INCOMPLETE')])
        self.assertEqual((len(bodies),chat),(1,[]))

    def test_stop_group_on_failure(self):
        chat, bodies, _ = self.run_console(['/test'], [v.Failure('FIRST_TIMEOUT')])
        self.assertEqual((len(bodies),chat),(1,[]))

    def test_incompatible_source(self):
        for src in (SOURCE.replace("V4","V2"),SOURCE.replace("ask","call"),SOURCE.replace("input","read")):
            with self.assertRaises(v.Failure):
                v.prepare(src,'fixture.py')

    def test_incomplete(self):
        for content in [frame('ناقص'),frame('نیمه',True,'length'),frame('', True),
                        b'{"error":"private"}\n',b'x'*70000, b'[]\n', frame('x',True,'cancelled')]:
            with self.assertRaises(v.Failure):
                v.collect(io.BytesIO(content), lambda: None)

    def test_over_budget(self):
        body=dict(model='fixture', messages=[dict(role='user',content='a'*7201)])
        with self.assertRaisesRegex(v.Failure,'CONTEXT_TOO_LONG'):
            v.payload(body,'A')

    def test_loopback(self):
        real_connection = http.client.HTTPConnection
        for steps, expected in [(GOOD, 'درود!'), ([.18]+GOOD,'FIRST_TIMEOUT'),
                                ([GOOD[0],.18]+GOOD,'IDLE_TIMEOUT'),
                                ([GOOD[0]] + [.04, GOOD[1]]*10, 'TOTAL_TIMEOUT'),
                                ([b'bad\n'],'INVALID_STREAM')]:
            with self.subTest(expected=expected):
                class Handler(BaseHTTPRequestHandler):
                    protocol_version='HTTP/1.1'
                    def log_message(self,*args):
                        pass
                    def do_POST(self):
                        self.rfile.read(int(self.headers['content-length']))
                        self.send_response(200)
                        self.send_header('Transfer-Encoding','chunked')
                        self.end_headers()
                        try:
                            for step in steps:
                                if isinstance(step,float):
                                    time.sleep(step)
                                else:
                                    self.wfile.write(b'%x\r\n'%len(step)+step+b'\r\n')
                            self.wfile.write(b'0\r\n\r\n')
                        except OSError:
                            pass
                        self.close_connection=True

                with HTTPServer(('127.0.0.1',0),Handler) as server:
                    def connect(host,port,timeout):
                        self.assertEqual((host,port),('127.0.0.1',11434))
                        return real_connection(*server.server_address,timeout=timeout)
                    worker=threading.Thread(target=server.handle_request,daemon=True)
                    worker.start()
                    with patch.object(http.client,'HTTPConnection',connect), \
                            patch.multiple(v, FIRST=.12, IDLE=.1, TOTAL=.26), \
                            contextlib.redirect_stderr(io.StringIO()):
                        if expected=='درود!':
                            self.assertEqual(v.request({})['message']['content'],expected)
                        else:
                            with self.assertRaisesRegex(v.Failure,expected):
                                v.request({})
                    worker.join(timeout=1)
                    self.assertFalse(worker.is_alive())


if __name__ == '__main__':
    unittest.main()
