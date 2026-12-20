"""V4: offline synthetic affect model, reference-calibrated group fusion.
No sensing hardware, actions, user memory, sexual simulation, or network.
"""
from dataclasses import replace
from copy import deepcopy
from math import sqrt
from baseline_v3 import Engine as V3, Frame, Signal, CHANNELS, SCALARS, unit

MIN_N = 24
MAX_RMSE = .18
MAX_DISAGREEMENT = .35
DEFAULT_GROUPS = {'audio': 'group_a', 'visual': 'group_a', 'texture': 'group_b'}


def fit_reference(rows):
    """Rows: (channel, observed quality, independent synthetic reference).
    This is batch empirical error screening, NOT probability calibration.
    Caller must supply a trusted, disjoint reference set.
    """
    sums = {c: [0, 0.] for c in CHANNELS}
    for c, observed, reference in rows:
        if c not in CHANNELS or not unit(observed) or not unit(reference):
            raise ValueError('bad calibration row')
        sums[c][0] += 1
        sums[c][1] += (observed-reference)**2
    return {c: {'n': n, 'mse': total/n if n else 0.} for c,(n,total) in sums.items()}


def validated(profile, groups):
    if not isinstance(profile,dict) or set(profile)!=set(CHANNELS):
        raise ValueError('invalid calibration profile')
    if not isinstance(groups,dict) or set(groups)!=set(CHANNELS):
        raise ValueError('invalid provenance groups')
    if any(type(g) is not str or not g or len(g)>64 for g in groups.values()):
        raise ValueError('invalid group identifier')
    for p in profile.values():
        if (not isinstance(p,dict) or set(p)!={'n','mse'} or type(p['n']) is not int
            or p['n']<0 or not unit(p['mse']) or (p['n']==0 and p['mse']!=0)):
            raise ValueError('invalid calibration entry')
    return deepcopy(profile), deepcopy(groups)


class Engine:
    VERSION = '4.0-synthetic'
    def __init__(self, profile=None, groups=None):
        if profile is None: profile=fit_reference([])
        if groups is None: groups=DEFAULT_GROUPS
        self._profile,self._groups=validated(profile,groups)
        self.core=V3()

    def tick(self, f):
        f.check()
        selected={}; excluded={}
        def output(frame, reason=None):
            r=self.core.tick(frame)
            if reason is not None: r['reason']=reason
            r['group_count']=len(selected)
            r['group_representatives']={g:s.channel for g,s in sorted(selected.items())}
            r['excluded_channels']=dict(sorted(excluded.items()))
            return r
        if f.stop or not f.authorized:
            return output(replace(f,signals=()))
        for s in sorted(f.signals,key=lambda s:s.channel):
            p=self._profile[s.channel]
            if not s.valid or s.confidence<.2:
                excluded[s.channel]='invalid_or_low_reported_confidence'; continue
            if p['n']<MIN_N:
                excluded[s.channel]='insufficient_reference'; continue
            if sqrt(p['mse'])>MAX_RMSE:
                excluded[s.channel]='poor_reference_accuracy'; continue
            group=self._groups[s.channel]
            old=selected.get(group)
            rank=lambda x:(self._profile[x.channel]['mse'],x.channel)
            if old is None or rank(s)<rank(old):
                if old is not None: excluded[old.channel]='shared_provenance'
                selected[group]=s
            else: excluded[s.channel]='shared_provenance'
        if len(selected)<2:
            return output(replace(f,signals=()),'insufficient_independent_groups')
        reps=tuple(sorted(selected.values(),key=lambda s:s.channel))
        if max(s.quality for s in reps)-min(s.quality for s in reps)>MAX_DISAGREEMENT:
            return output(replace(f,signals=()),'group_disagreement')
        # Equal group weight; reported confidence cannot amplify a group's contribution.
        # Only representatives are learned, never duplicate observations.
        return output(replace(f,signals=tuple(replace(s,confidence=1.) for s in reps)))

    def checkpoint(self):
        return {'version':self.VERSION,'calibration':deepcopy(self._profile),
                'groups':deepcopy(self._groups),'core':self.core.checkpoint()}

    @classmethod
    def restore(cls,data):
        if (not isinstance(data,dict) or set(data)!={'version','calibration','groups','core'}
            or data['version']!=cls.VERSION): raise ValueError('invalid checkpoint version or schema')
        e=cls(data['calibration'],data['groups']); e.core=V3.restore(data['core']); return e
