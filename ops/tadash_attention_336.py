#!/usr/bin/python3
"""Install or run the bounded attention assessment after hourly integration."""
from copy import deepcopy
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

COMMIT = 'beb88a7d74a9062ac157ba2d193502eaf23158a6'
MANIFEST = '3bc57d2007859d39b5e3fefe0a3603efd0dd327675b12608b5fcbeffe4895968'
REPO = '/var/lib/nasuraya/zohraya'
UNIT = 'nasuraya-agent-integration.service'
TIMER = UNIT.replace('.service', '.timer')
PREFIX = Path('/usr/local/lib/nasuraya')
DROP = Path('/etc/systemd/system') / (UNIT + '.d') / '86-tadash-attention.conf'
MARK = 'TADASH336 '
ENV = dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin', LANG='C.UTF-8', SYSTEMD_PAGER='cat')


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sources(read, destination):
    raw = read('PUBLIC_FILES_SHA256.json')
    check(sha(raw) == MANIFEST, 'unexpected_manifest')
    entries = json.loads(raw)
    check(len(entries) == 71, 'incomplete_manifest')
    for name, digest in entries.items():
        check(not Path(name).is_absolute() and '..' not in Path(name).parts, 'source_path')
        data = read(name)
        check(sha(data) == digest, 'source_digest')
        out = destination / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    (destination / 'PUBLIC_FILES_SHA256.json').write_bytes(raw)


def assess(snapshot, now, work):
    """Use actual verified component states. All body variables are simulated."""
    from reflection_cycle import ReflectionCycle
    from synthetic_fixture import prepare_defaults, MemoryBodyLoop, RenalMemoryLoop
    from unified_body_v2 import PersistentEmbodiment

    check(snapshot['status'] == 'ok' and snapshot['records'] > 0, 'unverified_status')
    row = snapshot['latest']
    hour = dt.datetime.strptime(row['hour'], '%Y-%m-%dT%H:00Z').replace(tzinfo=dt.timezone.utc)
    check(0 <= (now-hour).total_seconds() < 3660, 'stale_observation')
    states = row['states']
    check(set(states) == {'continuity','awake','frontier','cognition','feedback'}, 'components')
    good = {key: ('structural_only' if key == 'awake' else 'verified_history') for key in states}
    gaps = sum(value != good[key] for key, value in states.items())
    check(row['local_checks_passed'] is (gaps == 0), 'contradictory_status')
    # Operational priority proxies only. No human affect, sensing or learned weights.
    cue = 'fear' if 'invalid' in states.values() else 'curiosity'
    strength = gaps / len(states)
    prepare_defaults()
    memory = MemoryBodyLoop(context='hourly-review', epoch='tadash-336')
    renal = RenalMemoryLoop.from_v08_checkpoint(memory.checkpoint())
    body = PersistentEmbodiment.bootstrap(renal.checkpoint(), now - dt.timedelta(seconds=1))
    # Exercise the fixed zero branch even when this hour has real evidence gaps.
    # These two isolated controls never enter the live journal or the review input.
    def zero(label):
        clone = deepcopy(body)
        item = clone.cycle(event_id='control', at_utc=now.isoformat(), duration_s=1.,
                           requested='observe', external=dict(emotion=label, emotion_intensity=0.))
        return item['attention_mode'], clone.aux['emotion'], clone.aux['arousal']
    neutral = zero('neutral')
    check(neutral[:2] == ('balanced', 'neutral') and zero('curiosity') == neutral
          and zero('fear') == neutral, 'zero_intensity_regression')
    event = body.cycle(event_id='status-review', at_utc=now.isoformat(), duration_s=1.,
                       requested='observe', external=dict(emotion=cue, emotion_intensity=strength))
    mode = event['attention_mode']
    expected = 'balanced' if not gaps else ('narrow' if cue == 'fear' else 'expanded')
    check(mode == expected and body.aux['emotion'] == (cue if gaps else 'neutral'), 'attention')
    review = dict(narrow='review_integrity', expanded='review_gaps', balanced='routine_review')[mode]
    # An attention label must never constitute evidence that checks passed.
    stamp = sha(json.dumps(row, sort_keys=True).encode())
    def observation(key, value):
        return dict(id=key, kind='observed', source_ref='local:agent-integration', locator=row['hour'],
                    source_sha256=stamp, claim=dict(key=key, value=value))
    def option(name, score, key):
        quality = dict(respect=score, honesty=score, balance=score, dignity=score, compassion=score,
                       evidence_confidence=1., disharmony=0., consequences=[
                           dict(probability=1., harm=.01, benefit=.5, cost=0., confidence=1.)])
        return dict(id=name, score=quality, requires_evidence=[key], claims=[dict(key=key,value=True)],
                    requires_tools=[], violates_goals=[], expected_outcome={'report':name})
    request = dict(id='review', context='local-status', topic='hourly-attention',
                   goal='Report only verified scope', goals=[], tools={}, at_utc=now.isoformat(),
                   evidence=[observation('history_read', True), observation('local_checks', not gaps)],
                   actions=[option('local_checks_passed', .9, 'local_checks'),
                            option('observation_only', .6, 'history_read')])
    with ReflectionCycle(work / 'review.sqlite') as engine:
        selected = engine.decide(request)['selected_action']
    check(selected == ('observation_only' if gaps else 'local_checks_passed'), 'evidence')
    return dict(zero_control=True, hour=row['hour'], mode=mode, review=review, claim=selected, simulated_body=True)


def hook():
    check(os.geteuid() != 0, 'hook_must_be_unprivileged')
    invocation = os.environ['INVOCATION_ID']
    check(re.fullmatch('[0-9a-f]{32}', invocation), 'expected_systemd_invocation')
    sys.path.insert(0, str(Path.cwd()))
    from tools import nasu_live_integration
    snapshot = nasu_live_integration.status()
    root = Path(__file__).resolve().parent / 'runtime'
    with tempfile.TemporaryDirectory(prefix='attention-') as name:
        work = Path(name)
        sources(lambda path: (root / path).read_bytes(), work)
        sys.path.insert(0, str(work))
        result = assess(snapshot, dt.datetime.now(dt.timezone.utc), work)
    print(MARK + json.dumps(dict(result, invocation=invocation, revision=COMMIT, ok=True)), flush=True)


def execute(*args, timeout=110):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, timeout=timeout,
                          cwd='/', env=ENV, stdin=subprocess.DEVNULL).stdout


def git_source(name):
    return execute('/usr/sbin/runuser', '-u', 'nasuraya', '--', '/usr/bin/git',
                   '-C', REPO, 'cat-file', 'blob', COMMIT + ':runtimes/tadash_body/' + name,
                   timeout=15)


def system(*args):
    return execute('/usr/bin/systemctl', *args).decode().strip()


def trusted(directory):
    for path in (directory, *directory.parents):
        check(path.is_dir() and not path.is_symlink() and path.stat().st_uid == 0
              and not path.stat().st_mode & 0o022, 'untrusted_directory')


def settings(release):
    # A failed review must not break the existing hourly observation service.
    return ('# managed by tadash-attention-336\n[Service]\n'
            'ExecStartPost=-/usr/bin/python3 -I -B ' + str(release / 'review.py') + ' hook\n').encode()


def stage(code):
    trusted(PREFIX)
    release = PREFIX / ('attention336-' + sha(code)[:16])
    with tempfile.TemporaryDirectory(prefix='.attention-', dir=PREFIX) as name:
        tmp = Path(name)
        (tmp / 'review.py').write_bytes(code)
        sources(git_source, tmp / 'runtime')
        if release.exists():
            trusted(release)
            for path in tmp.rglob('*'):
                current = release / path.relative_to(tmp)
                if path.is_dir():
                    trusted(current)
                else:
                    check(not current.is_symlink() and current.is_file() and
                          current.stat().st_uid == 0 and not current.stat().st_mode & 0o022
                          and current.read_bytes() == path.read_bytes(), 'release_conflict')
        else:
            tmp.chmod(0o755)
            tmp.rename(release)
    return release


def check_service():
    check(system('is-active', TIMER) == 'active' and system('is-enabled', TIMER) == 'enabled',
          'hourly_timer_unavailable')
    props = dict(line.split('=', 1) for line in system('show', UNIT,
                 '-p', 'User,WorkingDirectory,ExecStart,LoadState,Type,ActiveState').splitlines())
    check(props['LoadState'] == 'loaded' and props['User'] == 'nasuraya'
          and props['Type'] == 'oneshot' and props['ActiveState'] == 'inactive'
          and ' -m tools.nasu_live_integration run' in props['ExecStart'], 'unexpected_agent')
    root = Path(props['WorkingDirectory'])
    check(root.parent == PREFIX / 'releases', 'unexpected_working_directory')
    trusted(root)
    check((root / 'tools/nasu_live_integration.py').is_file(), 'missing_agent')


def trial(previous):
    # Journal cursor excludes receipts from all earlier service invocations.
    line = execute('/usr/bin/journalctl', '-n', '1', '-o', 'json',
                   '--output-fields=__CURSOR', '--no-pager')
    cursor = json.loads(line)['__CURSOR']
    check(cursor and isinstance(cursor, str), 'no_cursor')
    system('start', UNIT)
    check(system('show', UNIT, '-p', 'Result', '--value') == 'success', 'service_failed')
    for _ in range(10):
        data = execute('/usr/bin/journalctl', '--no-pager', '-o', 'json',
                       '--after-cursor=' + cursor, '_SYSTEMD_UNIT=' + UNIT)
        for line in data.splitlines():
            item = json.loads(line)
            msg = item.get('MESSAGE')
            if not isinstance(msg, str) or not msg.startswith(MARK):
                continue
            receipt = json.loads(msg[len(MARK):])
            iid = receipt['invocation']
            check(re.fullmatch('[0-9a-f]{32}', iid) and iid not in previous and
                  iid == item.get('_SYSTEMD_INVOCATION_ID') and receipt['ok'] is True
                  and receipt.get('zero_control') is True
                  and receipt['revision'] == COMMIT and receipt['mode'] in
                  ('narrow', 'expanded', 'balanced'), 'invalid_receipt')
            previous.add(iid)
            print('PASS', len(previous), iid, 'zero=ok', receipt['mode'], receipt['claim'], flush=True)
            return
        time.sleep(.5)
    raise RuntimeError('missing_live_receipt')


def apply(release):
    target = settings(release)
    trusted(DROP.parent.parent)
    DROP.parent.mkdir(mode=0o755, exist_ok=True)
    trusted(DROP.parent)
    check(not DROP.is_symlink(), 'unsafe_override')
    fresh = not DROP.exists()
    if not fresh:
        check(DROP.is_file() and DROP.read_bytes() == target, 'existing_override_conflict')
    if fresh:
        with tempfile.TemporaryDirectory(dir=DROP.parent) as tmp:
            candidate = Path(tmp) / 'new'
            candidate.write_bytes(target)
            os.link(candidate, DROP)
    try:
        system('daemon-reload')
        check(str(release / 'review.py') in system('show', UNIT, '-p', 'ExecStartPost'),
              'override_not_loaded')
        seen = set()
        for _ in range(3):
            trial(seen)
        check(len(seen) == 3, 'three_receipts_required')
        check_service()
    except BaseException:
        if fresh and DROP.read_bytes() == target:
            DROP.unlink()
            system('daemon-reload')
            print('NEW_OVERRIDE_REMOVED', flush=True)
        raise
    print('TADASH336_ACTIVE 3/3 timer=enabled', flush=True)


def admin(mode):
    check(os.geteuid() == 0, 'administrator_required')
    os.umask(0o022)
    with open('/run/nasuraya-attention336.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code = Path(__file__).read_bytes()
        if mode == 'remove':
            trusted(DROP.parent)
            release = PREFIX / ('attention336-' + sha(code)[:16])
            check(not DROP.is_symlink() and DROP.read_bytes() == settings(release),
                  'existing_override_conflict')
            DROP.unlink()
            system('daemon-reload')
            print('TADASH336_REMOVED')
        else:
            check_service()
            apply(stage(code))


if __name__ == '__main__':
    check(sys.argv[1:] in (['install'], ['hook'], ['remove']), 'expected_install_hook_or_remove')
    if sys.argv[1] == 'hook':
        hook()
    else:
        admin(sys.argv[1])
