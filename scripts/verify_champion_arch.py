"""Check standalone C11 arm64 and x86-64 traces using one sealed signed input."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from experiments.showdown_rooms import recording
from scripts.champion_runtime import CORE, wire_bytes
from scripts.replay_champion import seeds
from scripts.run_showdown import load_rows


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as fp:
        for data in iter(lambda:fp.read(2**20),b''):
            h.update(data)
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    rows=load_rows(ROOT/'results/showdown/sealed.jsonl.gz')
    with tempfile.TemporaryDirectory(prefix='champion-architecture-') as scratch:
        tmp=Path(scratch)
        input_path=tmp/'input.bin'
        with input_path.open('wb') as fp:
            for r in rows:
                sample=recording(r['seed'],r['arm'])
                wire,mask=wire_bytes(sample.h)
                fp.write(struct.pack('<2I',*seeds(r['seed'])))
                fp.write(wire.tobytes())
                fp.write(mask.astype('<u8').tobytes())
                fp.write(sample.y.astype(np.int8).tobytes())
        outputs={}
        for arch in ('arm64','x86_64'):
            executable=tmp/arch
            subprocess.run(['cc','-arch',arch,'-std=c11','-O2','-Werror','-Wall','-Wextra',
                            '-ffp-contract=off','-fno-fast-math','-I',CORE,'-I',ROOT/'native',
                            ROOT/'tests/champion_wire_runner.c',
                            *(CORE/f'{name}.c' for name in ('arithmetic','dsp','scoring')),'-o',executable],check=True)
            target=tmp/f'{arch}.bin'
            with input_path.open('rb') as src, target.open('wb') as out:
                subprocess.run([executable],stdin=src,stdout=out,check=True)
            outputs[arch]=dict(sha256=sha(target),bytes=target.stat().st_size)
        assert outputs['arm64']==outputs['x86_64']
        proof=dict(windows=len(rows)*64,sessions=len(rows),input_sha256=sha(input_path),outputs=outputs,
                   compiler=subprocess.check_output(['cc','--version'],text=True).splitlines()[0],
                   execution=dict(arm64='Apple Silicon',x86_64='Rosetta 2 translation'),
                   target_executed=False)
    args.output.write_text(json.dumps(proof,indent=2)+'\n')
    print(json.dumps(proof,indent=2))


if __name__=='__main__':
    main()
