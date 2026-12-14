"""The CI workflow files must parse: GitHub rejects the whole file on a syntax
error and runs no jobs at all, so the push itself is the failure mode, not the
verifier - and a rejected file leaves every line below the first error
unvalidated.

A one-line `permissions: contents: read` (a YAML plain scalar cannot contain
": ") invalidated tests.yml at line 11 and left CI dark exactly this way. This
guard parses every workflow file locally, so a syntax error fails the suite
before any push can. Structure is checked loosely - every job has a runner and
steps, every step has uses or run - because freezing the config's contents here
would turn every deliberate CI change into a test edit.
"""
import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / '.github' / 'workflows'

def _workflow_files():
    return sorted(WORKFLOWS.glob('*.yml')) + sorted(WORKFLOWS.glob('*.yaml'))

def _parse(path):
    # safe_load raises on any syntax error - the class of failure GitHub rejects
    # the whole file for, running no jobs
    return yaml.safe_load(path.read_text(encoding='utf-8'))

def test_every_workflow_file_parses():
    files = _workflow_files()
    assert files, 'no workflow files found - did .github/workflows move?'
    for path in files:
        assert isinstance(_parse(path), dict), f'{path.name} did not parse to a mapping'

def test_every_job_has_a_runner_and_steps():
    for path in _workflow_files():
        data = _parse(path)
        jobs = data.get('jobs')
        assert isinstance(jobs, dict) and jobs, f'{path.name} has no jobs'
        for name, job in jobs.items():
            assert isinstance(job, dict), f'{path.name}: job {name} is not a mapping'
            assert 'runs-on' in job, f'{path.name}: job {name} has no runs-on'
            steps = job.get('steps')
            assert isinstance(steps, list) and steps, f'{path.name}: job {name} has no steps'
            for i, step in enumerate(steps):
                assert isinstance(step, dict), f'{path.name}: job {name} step {i} is not a mapping'
                assert 'uses' in step or 'run' in step, f'{path.name}: job {name} step {i} has neither uses nor run'
