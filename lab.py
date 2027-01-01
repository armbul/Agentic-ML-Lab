"""Durable DAG runner. The variable names had coffee; the state machine did not."""
from dataclasses import dataclass, asdict, replace
import copy
import fcntl
import hashlib
import json
import math
import multiprocessing
import os
from pathlib import Path
import resource
import signal
import sqlite3
from time import monotonic


def canonical(thing): return json.dumps(thing,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(thing): return hashlib.sha256(canonical(thing).encode()).hexdigest()

METRIC_FIELDS={'records','exact_matches','completed','truncated','repeated_unigrams','repeated_bigrams','model_calls'}

def _sha256(value):
    return (type(value) is str and len(value)==64
            and all(c in '0123456789abcdef' for c in value))

def evaluation_contract(value):
    if type(value) is not dict or set(value) != {'checkpoint_sha256','metrics','cap'}:
        raise ValueError('Expected evaluation receipt, metrics and cap')
    if not _sha256(value['checkpoint_sha256']): raise ValueError('Invalid checkpoint SHA-256')
    if type(value['cap']) is not int or value['cap'] < 1: raise ValueError('Invalid decode cap')
    metrics=value['metrics']
    if type(metrics) is not dict or set(metrics) != {'greedy','beam'}:
        raise ValueError('Expected greedy and beam metrics')
    for name,row in metrics.items():
        if type(row) is not dict or set(row) != METRIC_FIELDS:
            raise ValueError(f'Invalid {name} metric fields')
        if any(type(row[k]) is not int or row[k] < 0 for k in METRIC_FIELDS):
            raise ValueError(f'{name} metrics must be nonnegative integers')
        if row['completed'] + row['truncated'] != row['records']:
            raise ValueError(f'{name} completion counts do not match records')
        if row['exact_matches'] > row['records']:
            raise ValueError(f'{name} exact matches exceed records')
        if row['records'] and row['model_calls'] < row['records']:
            raise ValueError(f'{name} model calls are implausibly low')

def critic_contract(value):
    if type(value) is not dict or set(value) != {'needs_repair','reason'}:
        raise ValueError('Expected critic decision and reason')
    if type(value['needs_repair']) is not bool:
        raise ValueError('Critic decision must be boolean')
    if type(value['reason']) is not str or not value['reason'].strip():
        raise ValueError('Critic reason must be nonempty text')

def _lower_worker_limit(kind, requested):
    soft, hard = resource.getrlimit(kind)
    ceiling = min([requested] + [n for n in (soft, hard) if n != resource.RLIM_INFINITY])
    resource.setrlimit(kind, (ceiling, ceiling))
    return ceiling


def _worker_mouth(pipe, callback, args, inputs, key, working_directory,
                  max_result_bytes, file_size_limit_bytes, open_file_limit, address_space_limit_bytes):
    limits = {}
    try:
        if working_directory is not None: os.chdir(working_directory)
        if file_size_limit_bytes is not None:
            limits['file_size_limit_bytes'] = _lower_worker_limit(resource.RLIMIT_FSIZE, file_size_limit_bytes)
        if open_file_limit is not None:
            limits['open_file_limit'] = _lower_worker_limit(resource.RLIMIT_NOFILE, open_file_limit)
        if address_space_limit_bytes is not None:
            limits['address_space_limit_bytes'] = _lower_worker_limit(resource.RLIMIT_AS, address_space_limit_bytes)
        value=callback(args,inputs,key);frozen=canonical(value)
        if len(frozen.encode())>max_result_bytes:raise ValueError('Tool result exceeds byte limit')
        pipe.send(('ok',(frozen,limits)))
    except BaseException as error:
        pipe.send(('error',(type(error).__name__+': '+str(error),limits)))
    finally: pipe.close()

class WorkerTimeoutError(TimeoutError):
    def __init__(self, message, phase):
        super().__init__(message)
        self.phase = phase


def bounded_call(callback,args,inputs,key,timeout_seconds,working_directory,
                 max_result_bytes,file_size_limit_bytes,open_file_limit=None,
                 address_space_limit_bytes=None, *, diagnostics=None):
    context=multiprocessing.get_context('fork')
    parent,child=context.Pipe(duplex=False)
    process=context.Process(target=_worker_mouth,args=(child,callback,args,inputs,key,working_directory,max_result_bytes,file_size_limit_bytes,open_file_limit,address_space_limit_bytes),daemon=True)
    process.start()
    child.close()
    deadline = monotonic() + timeout_seconds
    try:
        if not parent.poll(timeout_seconds):
            raise WorkerTimeoutError(f'Tool exceeded {timeout_seconds} seconds', 'await_result')
        # Drain before joining. A full pipe will happily outwait both processes.
        try:
            reply = parent.recv()
        except EOFError:
            reply = None
        process.join(max(0, deadline - monotonic()))
        if process.is_alive():
            if reply is not None and diagnostics is not None:
                diagnostics.update(reply[1][1])
            raise WorkerTimeoutError(f'Tool exceeded {timeout_seconds} seconds', 'await_exit')
        if reply is None:
            if process.exitcode == -signal.SIGXFSZ:
                raise RuntimeError('Worker exceeded file size limit')
            raise RuntimeError(f'Worker exited without a result: {process.exitcode}')
        kind, payload = reply
    finally:
        parent.close()
        if process.is_alive():
            process.kill()
            process.join()
        process.close()
    frozen, limits = payload
    if diagnostics is not None:
        diagnostics.update(limits)
    if kind=='error':raise RuntimeError('Worker '+frozen)
    return json.loads(frozen)

@dataclass(frozen=True)
class Step:
    name: str
    tool: str
    dependencies: tuple=()
    args: dict|None=None
    attempts: int=2
    when: tuple|None=None  # (dependency name, boolean output field)

@dataclass(frozen=True)
class Tool:
    call: object
    version: str='1'
    replay_safe: bool=True
    validate: object=None
    capabilities: tuple=()
    timeout_seconds: float|None=None
    working_directory: str|None=None
    max_result_bytes: int=1_000_000
    file_size_limit_bytes: int|None=None
    open_file_limit: int|None=None
    address_space_limit_bytes: int|None=None

class Runtime:
    def __init__(self, path, steps, toolbox, *, budget=8, allowed_capabilities=()):
        if type(budget) is not int or budget<1: raise ValueError('budget must be positive')
        if (type(allowed_capabilities) is not tuple
                or any(type(cap) is not str or not cap for cap in allowed_capabilities)
                or len(set(allowed_capabilities)) != len(allowed_capabilities)):
            raise ValueError('Allowed capabilities must be unique nonempty strings')
        self.path=Path(path).resolve(); self.steps=copy.deepcopy(tuple(steps)); self.tools=dict(toolbox); self.budget=budget
        self.allowed_capabilities=frozenset(allowed_capabilities)
        names=[s.name for s in self.steps]
        if not names or len(names)!=len(set(names)): raise ValueError('Duplicate or empty plan')
        for s in self.steps:
            if not isinstance(s.name,str) or not s.name or s.tool not in self.tools: raise ValueError('Unknown tool or invalid step')
            if not self.tools[s.tool].replay_safe: raise ValueError('This runtime only accepts replay-safe tools')
            caps=self.tools[s.tool].capabilities
            if (type(caps) is not tuple or any(type(cap) is not str or not cap for cap in caps)
                    or len(set(caps)) != len(caps)):
                raise ValueError('Tool capabilities must be unique nonempty strings')
            denied=set(caps)-self.allowed_capabilities
            if denied: raise PermissionError(f'Tool {s.tool} requires denied capabilities: {sorted(denied)}')
            timeout=self.tools[s.tool].timeout_seconds
            # POSIX poll accepts a signed integer count of milliseconds.
            if timeout is not None and (type(timeout) not in (int,float)
                    or not 0 < timeout <= 2_147_483.647 or not math.isfinite(timeout)):
                raise ValueError('Tool timeout must be positive and fit the poll timer')
            workdir=self.tools[s.tool].working_directory
            if workdir is not None and (type(workdir) is not str or not Path(workdir).is_absolute() or not Path(workdir).is_dir()):
                raise ValueError('Tool working_directory must be an existing absolute directory')
            limit=self.tools[s.tool].max_result_bytes
            if type(limit) is not int or limit<1:raise ValueError('Tool max_result_bytes must be a positive integer')
            file_limit=self.tools[s.tool].file_size_limit_bytes
            if file_limit is not None and (type(file_limit) is not int or file_limit<1):
                raise ValueError('Tool file_size_limit_bytes must be a positive integer')
            if file_limit is not None and timeout is None:
                raise ValueError('Tool file_size_limit_bytes requires a bounded worker timeout')
            descriptor_limit=self.tools[s.tool].open_file_limit
            if descriptor_limit is not None and (
                    type(descriptor_limit) is not int or descriptor_limit < 1 or timeout is None):
                raise ValueError('Tool open_file_limit requires a positive integer and a worker timeout')
            memory_limit=self.tools[s.tool].address_space_limit_bytes
            if memory_limit is not None and (type(memory_limit) is not int
                    or not 0 < memory_limit <= 2**63-1 or timeout is None):
                raise ValueError('Tool address_space_limit_bytes requires a positive signed 64-bit integer and a worker timeout')
            if type(s.attempts) is not int or s.attempts<1: raise ValueError('Invalid retry limit')
            if len(set(s.dependencies))!=len(s.dependencies) or any(d not in names for d in s.dependencies): raise ValueError('Bad dependencies')
            if s.when and (len(s.when)!=2 or s.when[0] not in s.dependencies): raise ValueError('Guard must reference a dependency')
            canonical(s.args)
        done=set()
        while len(done)<len(names):
            ready=[s.name for s in self.steps if s.name not in done and set(s.dependencies)<=done]
            if not ready: raise ValueError('Cyclic plan')
            done.update(ready)
        self.fingerprint=digest({'steps':[asdict(s) for s in self.steps], 'budget':budget,
                                 'allowed_capabilities':sorted(self.allowed_capabilities),
                                 'tools':{s.tool:{'version':self.tools[s.tool].version,
                                          'capabilities':list(self.tools[s.tool].capabilities),
                                          'timeout_seconds':self.tools[s.tool].timeout_seconds,
                                          'working_directory':self.tools[s.tool].working_directory,
                                          'max_result_bytes':self.tools[s.tool].max_result_bytes,
                                          'file_size_limit_bytes':self.tools[s.tool].file_size_limit_bytes,
                                          **({'open_file_limit':self.tools[s.tool].open_file_limit}
                                             if self.tools[s.tool].open_file_limit is not None else {}),
                                          **({'address_space_limit_bytes':self.tools[s.tool].address_space_limit_bytes}
                                             if self.tools[s.tool].address_space_limit_bytes is not None else {})}
                                          for s in self.steps}})
        self.path.parent.mkdir(parents=True,exist_ok=True)

    def _event(self, db, step, kind, payload=None):
        db.execute('insert into events(step,kind,payload) values(?,?,?)',(step,kind,canonical(payload)))

    def advance(self, *, max_calls=None):
        if max_calls is not None and (type(max_calls) is not int or max_calls<1): raise ValueError('Invalid slice limit')
        # One conductor, please. SQLite records history; flock keeps two batons apart.
        with self.path.with_suffix(self.path.suffix+'.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with sqlite3.connect(self.path) as db:
                db.execute('create table if not exists run(fingerprint text primary key, used integer)')
                db.execute('create table if not exists steps(name text primary key,status text,attempts integer,result text,error text)')
                db.execute('create table if not exists events(seq integer primary key autoincrement,step text,kind text,payload text)')
                old=db.execute('select fingerprint from run').fetchone()
                if old and old[0]!=self.fingerprint: raise ValueError('Plan or tool version changed; use a new run database')
                if not old:
                    db.execute('insert into run values(?,0)',(self.fingerprint,))
                    db.executemany('insert into steps values(?,"pending",0,null,null)',[(s.name,) for s in self.steps])
                    db.commit()
                # Check stored successes before spending another call, including on completed runs.
                for step in self.steps:
                    validator = self.tools[step.tool].validate
                    row = db.execute('select result from steps where name=? and status="succeeded"',
                                     (step.name,)).fetchone()
                    if validator is not None and row is not None:
                        try:
                            validator(json.loads(row[0]))
                        except (ValueError, TypeError, OSError) as error:
                            raise ValueError(f'Cached result for {step.name} is invalid: {error}') from error
                # A crash can leave a committed start with no committed finish.
                for name, in db.execute('select name from steps where status="running"').fetchall():
                    db.execute('update steps set status="pending" where name=?',(name,)); self._event(db,name,'recovered')
                db.commit(); calls=0
                while True:
                    snapshot={r[0]:{'status':r[1],'attempts':r[2],'result':json.loads(r[3]) if r[3] else None,'error':r[4]}
                              for r in db.execute('select * from steps')}
                    used=db.execute('select used from run').fetchone()[0]
                    ready=[s for s in self.steps if snapshot[s.name]['status']=='pending'
                           and all(snapshot[d]['status'] in ('succeeded','skipped') for d in s.dependencies)]
                    if not ready: break
                    s=ready[0]; state=snapshot[s.name]
                    inputs={d:copy.deepcopy(snapshot[d]['result']) for d in s.dependencies}
                    if s.when:
                        flag=(inputs[s.when[0]] or {}).get(s.when[1])
                        if type(flag) is not bool: raise ValueError('Guard output must be an explicit boolean')
                        if not flag:
                            db.execute('update steps set status="skipped" where name=?',(s.name,));self._event(db,s.name,'skipped');db.commit();continue
                    if state['attempts']>=s.attempts:
                        db.execute('update steps set status="failed" where name=?',(s.name,));self._event(db,s.name,'exhausted');db.commit();continue
                    if used>=self.budget or (max_calls is not None and calls>=max_calls): break
                    db.execute('update run set used=used+1')
                    db.execute('update steps set status="running",attempts=attempts+1 where name=?',(s.name,))
                    self._event(db,s.name,'started',{'attempt':state['attempts']+1});db.commit();calls+=1
                    limits={}
                    try:
                        # Retry key survives crashes. Tool authors must honor replay safety.
                        key=digest({'plan':self.fingerprint,'step':s.name})
                        tool=self.tools[s.tool]
                        call_args=(copy.deepcopy(s.args or {}),inputs,key)
                        result=(bounded_call(tool.call,*call_args,tool.timeout_seconds,
                                             tool.working_directory,tool.max_result_bytes,
                                             tool.file_size_limit_bytes,tool.open_file_limit,
                                             tool.address_space_limit_bytes,diagnostics=limits)
                                if tool.timeout_seconds is not None else tool.call(*call_args))
                        frozen=canonical(result)
                        if len(frozen.encode())>tool.max_result_bytes:raise ValueError('Tool result exceeds byte limit')
                        validator = self.tools[s.tool].validate
                        if validator is not None:
                            validator(json.loads(frozen))
                    except Exception as oops:
                        status='pending' if state['attempts']+1<s.attempts else 'failed'
                        db.execute('update steps set status=?,error=? where name=?',(status,type(oops).__name__+': '+str(oops),s.name))
                        receipt = {'effective_worker_limits': limits} if limits else None
                        if isinstance(oops, WorkerTimeoutError):
                            receipt = {**(receipt or {}), 'worker_timeout_seconds': tool.timeout_seconds,
                                       'worker_attempt': state['attempts']+1,
                                       'remaining_call_budget': self.budget-used-1,
                                       'worker_timeout_phase': oops.phase}
                        self._event(db,s.name,'retry' if status=='pending' else 'failed',receipt);db.commit()
                    else:
                        db.execute('update steps set status="succeeded",result=?,error=null where name=?',(frozen,s.name))
                        receipt={'result_sha256':digest(result)}
                        if limits:
                            receipt['effective_worker_limits']=limits
                        self._event(db,s.name,'succeeded',receipt);db.commit()
                rows={r[0]:{'status':r[1],'attempts':r[2],'result':json.loads(r[3]) if r[3] else None,'error':r[4]}
                      for r in db.execute('select * from steps')}
                used=db.execute('select used from run').fetchone()[0]
                status='completed' if all(r['status'] in ('succeeded','skipped') for r in rows.values()) else 'failed' if any(r['status']=='failed' for r in rows.values()) else 'budget_exhausted' if used>=self.budget else 'paused'
                return {'status':status,'used_calls':used,'remaining_call_budget':self.budget-used,
                        'steps':rows,'events':[dict(seq=a,step=b,kind=c,payload=json.loads(d)) for a,b,c,d in db.execute('select * from events order by seq')]}


"""Plan -> execute -> critique -> repair -> verify, with an intentionally short first decode."""
import argparse
import json
from pathlib import Path
import tempfile
import os
from captioning.dataset import load_dataset
from captioning.model import CaptionRNN
from captioning.evaluation import evaluate_checkpoint


def run(manifest, output, *, slice_calls=None, address_space_limit_bytes=None, budget=8):
    root=Path(output).resolve();root.mkdir(parents=True,exist_ok=True)
    manifest=Path(manifest).resolve(); dataset=load_dataset(manifest)
    def train(args, inputs, key):
        model=CaptionRNN(seed=7);x,y=dataset.partition('train');model.fit(x,y,epochs=100)
        fd,tmp=tempfile.mkstemp(dir=root,suffix='.npz');os.close(fd)
        try: model.save(tmp);os.replace(tmp,root/'model.npz')
        finally:
            if Path(tmp).exists():Path(tmp).unlink()
        import hashlib
        return {'checkpoint_sha256':hashlib.sha256((root/'model.npz').read_bytes()).hexdigest()}
    def evaluate(args, inputs, key):
        report=evaluate_checkpoint(root/'model.npz',manifest,max_new_tokens=args['cap'])
        expected=inputs['train']['checkpoint_sha256']
        if report['checkpoint_sha256']!=expected:raise ValueError('Checkpoint changed')
        if report['provenance']!=dataset.provenance:raise ValueError('Dataset changed')
        return {'checkpoint_sha256':expected,'metrics':report['metrics'],'cap':args['cap']}
    def critic(args, inputs, key):
        noodles=inputs['short']['metrics']
        return {'needs_repair':any(m['truncated'] for m in noodles.values()),'reason':'Expand cap if either decoder is truncated'}
    def final(args, inputs, key):
        result=inputs['repair'] if inputs['repair'] is not None else inputs['short']
        if any(m['truncated'] for m in result['metrics'].values()):raise ValueError('Incomplete evaluation')
        return {'verified_complete':True,'metrics':result['metrics'],'checkpoint_sha256':result['checkpoint_sha256']}
    steps=[Step('train','train',args={'manifest':str(manifest),'provenance':dataset.provenance,'output':str(root)}),
           Step('short','evaluate',('train',),{'cap':2}),Step('critic','critic',('short',)),
           Step('repair','evaluate',('train','critic'),{'cap':8},when=('critic','needs_repair')),
           Step('final','final',('short','repair'))]
    def checkpoint_contract(value):
        if type(value) is not dict or set(value) != {'checkpoint_sha256'}:
            raise ValueError('Expected a checkpoint receipt')
        fingerprint = value['checkpoint_sha256']
        if not _sha256(fingerprint):
            raise ValueError('Expected a lowercase SHA-256 digest')
        if hashlib.sha256((root/'model.npz').read_bytes()).hexdigest() != fingerprint:
            raise ValueError('Checkpoint bytes differ from receipt')

    here=str(root)
    registry={'train':Tool(train, validate=checkpoint_contract, timeout_seconds=15,working_directory=here,
                          file_size_limit_bytes=5_000_000,
                          capabilities=('model:compute','artifact:write')),
              'evaluate':Tool(evaluate, validate=evaluation_contract,
                              capabilities=('model:compute','artifact:read'),timeout_seconds=10,working_directory=here,
                              file_size_limit_bytes=5_000_000),
              'critic':Tool(critic, validate=critic_contract, capabilities=('analysis:compute',),timeout_seconds=2,working_directory=here,
                            file_size_limit_bytes=5_000_000),
              'final':Tool(final, capabilities=('analysis:compute',),timeout_seconds=2,working_directory=here,
                           file_size_limit_bytes=5_000_000)}
    grants=('model:compute','artifact:write','artifact:read','analysis:compute')
    if address_space_limit_bytes is not None:
        registry = {name: replace(tool, address_space_limit_bytes=address_space_limit_bytes)
                    for name, tool in registry.items()}
    result=Runtime(root/'run.sqlite',steps,registry,budget=budget,
                   allowed_capabilities=grants).advance(max_calls=slice_calls)
    (root/'status.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',required=True);p.add_argument('--output',required=True);p.add_argument('--slice-calls',type=int)
    p.add_argument('--address-space-limit-bytes',type=int)
    p.add_argument('--budget',type=int,default=8)
    a=p.parse_args();print(json.dumps(run(a.manifest,a.output,slice_calls=a.slice_calls,
        address_space_limit_bytes=a.address_space_limit_bytes,budget=a.budget),indent=2,allow_nan=False))
if __name__=='__main__':main()

