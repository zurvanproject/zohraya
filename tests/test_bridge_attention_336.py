import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ops import bridge_attention_336 as m

UID=1024
BOOT='b'*32
IID='a'*32
OWNER='zurvanproject'
T0=m.stamp('2027-01-01T17:00:00Z')
TIMER={'LastTriggerUSec':'Fri 2027-01-01 17:00:06 UTC','ActiveState':'active'}
MAIN={'ExecMainStartTimestamp':'Fri 2027-01-01 17:00:06 UTC','Result':'success',
      'ActiveState':'inactive','ExecMainStatus':'0'}
ROW=dict(hour=m.WINDOW[0],mode='balanced',claim='local_checks_passed',
         review='routine_review',simulated_body=True,revision=m.REV,invocation=IID,
         zero_control=True,ok=True)
SECRET='never publish this value'


def entry(**kw):
    return {'_SYSTEMD_UNIT':m.SERVICE, '_UID':str(UID), '_BOOT_ID':BOOT,
            '_SYSTEMD_INVOCATION_ID':IID, '__REALTIME_TIMESTAMP':str((T0+14)*10**6),
            'MESSAGE':'TADASH336 '+json.dumps(dict(ROW,**kw))}


def comment(body='nasu-linux: attention-status',user=OWNER):
    return dict(id=555,user={'login':user},created_at=m.utc(T0+252),updated_at=m.utc(T0+252),body=body)


def read(*entries,service=MAIN,timer=TIMER):
    return m.extract(T0+185,timer,service,entries,UID,BOOT)


class TestReader(unittest.TestCase):
    def test_real_format(self):
        for mode,(review,claim) in m.PAIRS.items():
            r=read(entry(mode=mode,review=review,claim=claim,private=SECRET))
            self.assertEqual('ok',r['state'])
            self.assertEqual(mode,r['mode'])
            self.assertEqual('2027-01-01T17:00:06Z',r['trigger'])
            self.assertEqual(m.clean(r), r)
            self.assertNotIn(SECRET,str(r))
            self.assertNotIn(IID,str(r))

    def test_false_positive_guards(self):
        for change in [dict(zero_control=False),dict(ok=1),dict(revision='wrong'),
                       dict(invocation='c'*32),dict(hour=m.WINDOW[1]),dict(simulated_body=False),
                       dict(review='review_gaps'),dict(claim='observation_only')]:
            self.assertEqual(read(entry(**change))['state'],'mismatch')
        self.assertEqual('ambiguous',read(entry(),entry())['state'])
        self.assertEqual('missing',read()['state'])
        self.assertEqual('service_error',read(entry(),service=dict(MAIN,Result='failed'))['state'])
        for key in ['_SYSTEMD_UNIT','_UID','_BOOT_ID','__REALTIME_TIMESTAMP','_SYSTEMD_INVOCATION_ID']:
            e=entry()
            e[key]='0'
            self.assertNotEqual(read(e)['state'],'ok')

    def test_manual_not_automatic(self):
        manual=dict(MAIN,ExecMainStartTimestamp='Fri 2027-01-01 17:00:13 UTC')
        self.assertEqual('mismatch',read(entry(),service=manual)['state'])
        self.assertEqual('unverified',read(entry(),timer=dict(TIMER,ActiveState='inactive'))['state'])
        late=dict(TIMER,LastTriggerUSec='Fri 2027-01-01 17:02:06 UTC')
        self.assertEqual('delayed',read(entry(),timer=late)['state'])

    def test_cache_redaction(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'DATA',Path(td)/'rows'):
            m.DATA.write_text(json.dumps([dict(read(entry()),note=SECRET)]))
            self.assertNotIn(SECRET,str(m.cached()))
            m.DATA.write_text(json.dumps([dict(read(entry()),mode=SECRET)]))
            with self.assertRaises((ValueError,KeyError)):
                m.cached()

    def test_collect_three_hours(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'DATA',Path(td)/'rows'), \
             patch.object(m.pwd,'getpwnam') as user,patch.object(m,'properties') as props, \
             patch.object(m,'execute') as journal,patch.object(Path,'read_text',autospec=True,
                   side_effect=lambda path:BOOT if path.name=='boot_id' else path.read_bytes().decode()):
            user.return_value.pw_uid=UID
            for i,h in enumerate(m.WINDOW):
                t=T0+3600*i
                ts='Fri 2027-01-01 %02d:00:06 UTC'%(17+i)
                props.side_effect=[dict(TIMER,LastTriggerUSec=ts),dict(MAIN,ExecMainStartTimestamp=ts)]
                iid='%032x'%(i+1)
                e=entry(hour=h,invocation=iid)
                e.update(_SYSTEMD_INVOCATION_ID=iid,__REALTIME_TIMESTAMP=str((t+10)*1000000))
                journal.return_value=json.dumps(e)
                m.collect(t+185)
            rows=m.cached()
            self.assertEqual([x['hour'] for x in rows],list(m.WINDOW))
            self.assertEqual(len({x['run'] for x in rows}),3)
            self.assertTrue(all(x['state']=='ok' for x in rows))


class TestQueue(unittest.TestCase):
    def test_owner_only_no_arguments(self):
        for c in [comment(user='other'),comment('nasu-linux: attention-status /etc'),
                  comment('nasu-linux: attention-status\n\nnasu-linux: sync'),
                  dict(comment(),updated_at=m.utc(T0+253))]:
            self.assertEqual([],list(m.jobs([c],T0+270,[])))
        rows=[read(entry())]
        jobs=list(m.jobs([comment()],T0+270,rows))
        self.assertEqual(len(jobs),2)
        self.assertTrue(jobs[0][1].startswith('nasu-linux-result request_id=555\naction=attention-status;'))
        self.assertEqual([],list(m.jobs([comment()]+[comment(body) for _,body in jobs],T0+280,rows)))

    def test_only_three_fixed_slots(self):
        t=T0+3*3600
        self.assertEqual(len(list(m.jobs([],t,[]))),3)
        self.assertEqual([],list(m.jobs([],t+86400,[])))
        self.assertEqual([],list(m.jobs([],T0+180,[read(entry())])))

    def test_confirmed_posts_do_not_repeat(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'STATE',Path(td)/'sent'), \
                patch.object(m,'transport') as factory,patch.object(m,'cached',return_value=[read(entry())]):
            v=factory.return_value
            v.OWNER=OWNER
            v.all_comments.return_value=[comment()]
            v.owned.return_value=True
            v.save.side_effect=lambda p,d:p.write_text(json.dumps(d))
            v.api.side_effect=lambda *a: a[2] if a[0]=='POST' else {'state':'open','login':OWNER}
            for _ in range(3):
                m.queue(T0+280)
            self.assertEqual(len([c for c in v.api.call_args_list if c.args[0]=='POST']),2)

    def test_separation(self):
        cfg=m.units()
        r=cfg[m.ROOT/(m.READER+'.service')]
        w=cfg[m.ROOT/(m.WRITER+'.service')]
        self.assertIn('IPAddressDeny=any',r)
        self.assertIn('InaccessiblePaths=-/var/lib/nasuraya',r)
        self.assertNotIn('systemd-journal',w)
        self.assertIn('User=nasuraya',w)

    def test_summary_does_not_count_duplicate_runs(self):
        rows=[]
        for i,h in enumerate(m.WINDOW):
            r=read(entry())
            rows.append(dict(r,hour=h,time=m.utc(T0+3600*i+15),trigger=m.utc(T0+3600*i+6)))
        def summary():
            return json.loads(list(m.jobs([],T0+7500,rows))[-1][1].splitlines()[2])
        self.assertFalse(summary()['complete'])
        for i,row in enumerate(rows):
            row['run']='%020x'%i
        self.assertTrue(summary()['complete'])
        self.assertEqual(summary()['verified_hours'],3)


class TestAdmin(unittest.TestCase):
    def exercise(self,fail=False):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            fake=root/'v2'
            fake.write_bytes(b'fixture')
            def system(*args):
                if args[:2]==('start',m.WRITER+'.service') and fail:
                    raise RuntimeError('failure')
                if 'ExecStartPost' in args: return 'attention336-test'
                if 'Result,ExecMainStatus' in args: return 'Result=success\nExecMainStatus=0'
                if args[0]=='is-enabled': return 'enabled'
                if args[0]=='is-active': return 'active'
                return 'success'
            original=Path.stat
            def wrapped(path,*a,**kw):
                result=original(path,*a,**kw)
                if path.parent==root:
                    from types import SimpleNamespace
                    return SimpleNamespace(st_uid=0,st_mode=result.st_mode)
                return result
            import builtins
            real_open=builtins.open
            def secure_open(name,*a,**kw):
                if name=='/run/lock-nasu336-bridge':
                    name=root/'lock'
                return real_open(name,*a,**kw)
            with patch.object(m,'ROOT',root),patch.object(m,'SELF',root/'self'), \
                    patch.object(m,'safe_dir'),patch.object(m,'system',side_effect=system), \
                    patch.object(m.os,'geteuid',return_value=0),patch.object(m.os,'umask'), \
                    patch.object(m,'TRANSPORT',fake),patch.object(m,'PIN',m.digest(b'fixture')), \
                    patch.object(m,'cached',return_value=[dict(hour=m.utc(m.time.time(),True),state='unverified')]), \
                    patch.object(Path,'stat',wrapped),patch.object(builtins,'open',secure_open):
                paths=[m.SELF,*m.units()]
                if fail:
                    with self.assertRaises(RuntimeError):m.admin('install')
                else:
                    m.admin('install')
                    self.assertTrue(all(p.exists() for p in paths))
                    m.admin('install')
                    m.admin('remove')
                self.assertFalse(any(p.exists() for p in paths))

    def test_install_reinstall_remove(self):
        self.exercise()

    def test_rollback(self):
        self.exercise(True)


class TestWriterDiagnostics(unittest.TestCase):
    def test_explicit_queue_failure_and_redaction(self):
        with patch.object(m,'transport',side_effect=ImportError(SECRET)), patch('builtins.print') as output:
            self.assertEqual(40,m.queue_main(T0))
            self.assertNotIn(SECRET,str(output.call_args))
        with patch.object(m,'transport'), patch.object(m,'cached', side_effect=PermissionError(SECRET)), \
                patch('builtins.print') as output:
            self.assertEqual(41,m.queue_main(T0))
            self.assertNotIn(SECRET,str(output.call_args))

    def test_remote_retry_does_not_hide_auth_failures(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'STATE',Path(td)/'sent'), \
             patch.object(m,'transport') as factory,patch.object(m,'cached',return_value=[read(entry())]), \
             patch('builtins.print') as output:
            for exc,expected in [(TimeoutError(SECRET),75),
                    (m.urllib.error.URLError(SECRET),75),
                    (m.urllib.error.HTTPError(SECRET,502,'',{},None),75),
                    (m.urllib.error.HTTPError(SECRET,401,'',{},None),43),
                    (m.urllib.error.HTTPError(SECRET,403,'',{},None),43),
                    (m.urllib.error.URLError(m.ssl.SSLCertVerificationError(SECRET)),43)]:
                factory.return_value.all_comments.side_effect=exc
                self.assertEqual(expected,m.queue_main(T0))
                self.assertNotIn(SECRET,str(output.call_args))
            factory.return_value.api.assert_not_called()

    def test_no_sensitive_traceback(self):
        for log in ["PermissionError: [Errno 13] "+str(m.DATA)+SECRET,
                    "urllib.error.HTTPError: HTTP Error 403: "+SECRET,
                    "FileNotFoundError: [Errno 2] /var/lib/nasuraya/github-token "+SECRET]:
            with patch.object(m,'execute',return_value=log),patch('builtins.print') as out:
                m.diagnose()
                self.assertIn('LAST_QUEUE_ERROR',str(out.call_args))
                self.assertNotIn(SECRET,str(out.call_args))

    def test_nonzero_not_mistaken_for_success(self):
        with patch.object(m,'system',return_value='41'),patch.object(m,'diagnose'), \
                patch.object(m,'properties',return_value={'ExecMainStatus':'41','Result':'exit-code'}), \
                patch('builtins.print'):
            with self.assertRaises(ValueError):
                m.start_checked(m.WRITER+'.service')
        with patch.object(m,'system'),patch.object(m,'properties',
                return_value={'ExecMainStatus':'75','Result':'success'}):
            self.assertEqual(75,m.start_checked(m.WRITER+'.service'))


class TestHandoff(unittest.TestCase):
    def test_writer_gets_only_snapshot(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'DATA',Path(td)/'blocked'), \
             patch.object(m.sys,'argv',['script','queue']),patch.dict(m.os.environ,CREDENTIALS_DIRECTORY=td):
            m.DATA.write_text(SECRET)
            p=Path(td)/m.REPORT
            self.assertEqual(m.cached(),[])
            row=read(entry())
            p.write_text(json.dumps([row]))
            self.assertEqual(m.cached(),[row])
            p.unlink()
            p.symlink_to(m.DATA)
            with self.assertRaises(ValueError):
                m.cached()
        cfg=m.units()
        self.assertIn('LoadCredential='+m.REPORT+':'+str(m.DATA),cfg[m.ROOT/(m.WRITER+'.service')])
        self.assertIn('RuntimeDirectoryMode=0700',cfg[m.ROOT/(m.READER+'.service')])

    def test_managed_link_private_file(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'DATA',Path(td)/'link'/'report.json'), \
             patch.object(m,'properties',side_effect=ValueError),patch.object(m,'backfill'):
            directory=Path(td)/'managed'
            directory.mkdir(mode=0o700)
            m.DATA.parent.symlink_to(directory)
            with patch.object(Path,'chmod',side_effect=AssertionError):
                self.assertEqual(0,m.collect_main(T0+200))
            self.assertEqual(0o600,m.DATA.stat().st_mode & 0o777)
            self.assertEqual(0o700,directory.stat().st_mode & 0o777)
            self.assertEqual('unverified',m.cached()[0]['state'])

    def test_reader_failure_sanitized(self):
        with patch.object(m,'collect',side_effect=PermissionError(SECRET)),patch('builtins.print') as out:
            self.assertEqual(50,m.collect_main(T0))
            self.assertIn('PermissionError',str(out.call_args))
            self.assertNotIn(SECRET,str(out.call_args))

    def test_history_is_not_timer_evidence(self):
        with patch.object(m.pwd,'getpwnam') as user,patch.object(m,'recent_journal') as journal, \
             patch.object(Path,'read_text',return_value=BOOT):
            user.return_value.pw_uid=UID
            journal.return_value=[entry(private=SECRET)]
            history={}
            m.backfill(T0+3700,history)
            h=history[m.WINDOW[0]]
            self.assertEqual(h['state'],'journal_only')
            self.assertNotIn('trigger',h)
            self.assertNotIn(SECRET,str(h))
            self.assertNotIn(IID,str(h))
            data=json.loads(list(m.jobs([comment()],T0+3700,[h]))[0][1].splitlines()[-2])
            self.assertFalse(data['complete'])
            self.assertEqual(data['verified_hours'],0)
            with self.assertRaises(ValueError):
                m.clean(dict(h,trigger=m.utc(T0)))
            with self.assertRaises(ValueError):
                m.clean(dict(h,state='ok'))

    def test_history_ambiguity_and_time(self):
        with patch.object(m.pwd,'getpwnam') as user,patch.object(m,'recent_journal') as journal, \
             patch.object(Path,'read_text',return_value=BOOT):
            user.return_value.pw_uid=UID
            for records,expected in [([entry(),entry()],'ambiguous'),([],'missing'),
                                     ([entry(ok=False)],'mismatch'),
                                     ([dict(entry(),__REALTIME_TIMESTAMP=str((T0+260)*1000000))],'unverified')]:
                journal.return_value=records
                h={}
                m.backfill(T0+3700,h)
                self.assertEqual(expected,h[m.WINDOW[0]]['state'])
            h={m.WINDOW[0]:read(entry())}
            m.backfill(T0+3700,h)
            self.assertEqual(h[m.WINDOW[0]]['state'],'ok')

    def test_truncated_journal_rejected(self):
        with patch.object(m,'execute',return_value='{}\n'*65):
            with self.assertRaises(ValueError):
                m.recent_journal(T0,T0+3599)
