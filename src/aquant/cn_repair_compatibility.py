"""Execute local regression suites before a validated entry rule may activate.

The release embeds these tests. No caller-supplied passed flag or command is
accepted. Test economics/cache paths are isolated from the production ledger.
"""
import hashlib
import importlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from aquant.cn_repair_review_store import canonical, now

SUITES = {
    'executor_compatibility': ('oldtests/execution', 'test_full_image.py'),
    'old_risk_regression': ('oldtests/execution', 'test_lifecycle_image.py'),
    'ownership': ('oldtests/funding', 'test_ownership.py'),
    'capital_cap': ('cap', 'test_capacity.py'),
    't_plus_one': ('oldtests/funding', 'test_ownership.py'),
    'old_exit_contract': ('oldtests/execution', 'test_lifecycle_image.py'),
    'cross_version_dedupe': ('weekly', 'test_entry_gateway.py'),
    'exit_protection': ('exits', 'test_exit_integration.py'),
}


def run_compatibility(experiment_id, policy_hash, output_path, tests_root=None, progress=None):
    root=Path(tests_root or '/app/research-tests/weekly-compat').resolve()
    if not root.is_dir():raise ValueError('compatibility_suites_not_installed')
    import subprocess
    rows=[];logs=[]
    child = """import sys,json,unittest,importlib
from pathlib import Path
for name in ('cn_manager_ownership','cn_manager_migration'):
 try:sys.modules[name]=importlib.import_module('aquant.'+name)
 except ModuleNotFoundError:pass
suite=unittest.TestLoader().discover(sys.argv[1],pattern=sys.argv[2])
result=unittest.TextTestRunner(verbosity=2).run(suite)
Path(sys.argv[3]).write_text(json.dumps(dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped))))
raise SystemExit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
"""
    with tempfile.TemporaryDirectory(prefix='repair-compat-') as tmp:
        env=dict(os.environ)
        for key,name in zip(('AQUANT_DB_PATH','AQUANT_CN_LAB_DB','AQUANT_REPAIR_REVIEW_DB'),('aquant.db','cache.db','review.db')):env[key]=str(Path(tmp)/name)
        paths=[str(root/'oldtests/execution'),str(root/'oldtests/funding'),str(root/'weekly'),str(root/'cap'),str(Path(__file__).resolve().parent.parent)]
        if env.get('PYTHONPATH'):paths.append(env['PYTHONPATH'])
        env['PYTHONPATH']=os.pathsep.join(paths)
        for name,(directory,pattern) in SUITES.items():
            if progress:progress(name)
            location=root/directory
            if not location.is_dir() or not list(location.glob(pattern)):raise ValueError('required_suite_missing:'+name)
            resultfile=Path(tmp)/(name+'.json')
            proc=subprocess.run([sys.executable,'-c',child,str(location),pattern,str(resultfile)],env=env,cwd=tmp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
            logs.append(proc.stdout.decode('utf-8','replace'))
            row=dict(json.loads(resultfile.read_text()),id=name) if resultfile.exists() else dict(id=name,tests=0,failures=0,errors=1,skipped=0)
            rows.append(row)
            if proc.returncode or not row['tests'] or row['failures'] or row['errors'] or row['skipped']:
                Path(str(output_path)+'.failed.log').parent.mkdir(parents=True,exist_ok=True)
                Path(str(output_path)+'.failed.log').write_text('\n'.join(logs),encoding='utf-8')
                raise ValueError('compatibility_regression_failed:'+name)
    sources={}
    for name in ('cn_manager_execution','cn_manager_ownership','cn_manager_capacity','cn_repair_strategy','cn_repair_evolution','cn_portfolio_guard','cn_repair_entry_policy','cn_manager_adapter','cn_exit_batches','cn_exit_policy','cn_exit_state','cn_exit_manager','cn_exit_audit','cn_repair_compatibility'):
        module=importlib.import_module('aquant.'+name);path=Path(module.__file__).resolve()
        sources[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    value=dict(protocol='repair-compatibility-v1',experiment_id=experiment_id,policy_hash=policy_hash,completed_at=now(),source_hashes=sources,suites=rows)
    Path(output_path).parent.mkdir(parents=True,exist_ok=True)
    Path(output_path).write_text(canonical(value),encoding='utf-8')
    Path(str(output_path)+'.log').write_text('\n'.join(logs),encoding='utf-8')
    return value
