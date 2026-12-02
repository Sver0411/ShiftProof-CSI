#!/usr/bin/env python3
"""Link the compact ESP32-S3 image and verify repeat compilation of its native objects."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_final_receiver import environment, output

CORE=('arithmetic','dsp','scoring','policy','serial','final_receiver')
PROJECT=ROOT/'board_champion'
DISTRIBUTION=ROOT/'results/champion'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text())


def archive(build,dest,model_dir):
    desc=read(build/'project_description.json')
    assert desc['target']=='esp32s3' and desc['git_revision']=='v5.4.4'
    gcc=Path(desc['c_compiler'])
    nm=gcc.with_name(desc['monitor_toolprefix']+'nm')
    size=gcc.with_name(desc['monitor_toolprefix']+'size')
    elf=build/desc['app_elf']
    symbols={}
    for line in output([nm,'-S',elf]).splitlines():
        row=line.split()
        if len(row)==4:
            symbols[row[3]]=(int(row[1],16),row[2])
    assert set(('receiver','sp_step','sp_push','sp_reply','sp_audit','on_csi','bf_source_model'))<=symbols.keys()
    commands=read(build/'compile_commands.json')
    selected={}
    frames={}
    with tempfile.TemporaryDirectory(prefix='champion-objects-') as tmp:
        for name in (*CORE,'main'):
            file=next((build/'esp-idf/main').rglob(name+'.c.obj'))
            sections={k:int(v) for k,v in re.findall(r'^\s*(\.\S+)\s+(\d+)\s+',output([size,'-A',file]),re.M)}
            source=(ROOT/('native/final_receiver.c' if name=='final_receiver' else
                          'board_champion/main/main.c' if name=='main' else f'native/champion/{name}.c'))
            compile_entry,= [r for r in commands if Path(r['file']).resolve()==source]
            args=shlex.split(compile_entry['command'])
            scratch=Path(tmp)/file.name
            args[args.index('-o')+1]=str(scratch)
            subprocess.run(args,cwd=compile_entry['directory'],check=True)
            if scratch.read_bytes()!=file.read_bytes():
                raise ValueError(f'{name} object failed exact rebuild')
            imports=[line.split()[-1] for line in output([nm,'-u',file]).splitlines() if line.strip()]
            alloc={'malloc','calloc','free','realloc','aligned_alloc','heap_caps_malloc','pvPortMalloc'}
            assert name=='main' or not set(imports)&alloc
            for line in file.with_suffix('.su').read_text().splitlines():
                fn,n,mode=line.split('\t')
                assert mode=='static',line
                frames[fn.split(':')[-1]]=int(n)
            selected[name]=dict(object_sha256=sha(file),identical_recompile=True,
                static_bytes=sum(v for k,v in sections.items() if k.startswith(('.bss','.data','.sbss','.sdata'))),
                text_bytes=sum(v for k,v in sections.items() if k.startswith('.text')),imports=imports)
    dest.mkdir(parents=True,exist_ok=True)
    images={}
    for offset,name in read(build/'flasher_args.json')['flash_files'].items():
        p=build/name
        shutil.copyfile(p,dest/p.name)
        images[offset]=dict(file=p.name,bytes=p.stat().st_size,sha256=sha(p))
    linkmap=elf.with_suffix('.map')
    (dest/'shiftproof_champion_s3.map.gz').write_bytes(gzip.compress(linkmap.read_bytes(),mtime=0))
    config=read(build/'config/sdkconfig.json')
    static=sum(v['static_bytes'] for v in selected.values())
    reserve=config['ESP_MAIN_TASK_STACK_SIZE']
    assert static+reserve<=8192,(static,reserve)
    files=[*(ROOT/'native/champion').glob('*.[ch]'),ROOT/'native/final_receiver.c',
           ROOT/'native/final_receiver.h',ROOT/'native/finalist_features.h',ROOT/'native/final_controller.h',
           *PROJECT.rglob('*.c'),*PROJECT.rglob('CMakeLists.txt'),*PROJECT.rglob('Kconfig.projbuild'),
           PROJECT/'sdkconfig.defaults']
    report=dict(linked=True,target='ESP32-S3',idf=desc['git_revision'],
        compiler=output([gcc,'--version']).splitlines()[0],board_execution=False,
        physical_capture=None,physical_latency_us=None,physical_packet_loss=None,
        physical_energy=None,physical_stack_high_water_bytes=None,physical_system_heap_high_water_bytes=None,
        project_static_bytes=static,main_task_stack_reserved_bytes=reserve,
        project_charged_bytes=static+reserve,project_limit_bytes=8192,
        receiver_bytes=symbols['receiver'][0],model_bytes=symbols['bf_source_model'][0]+symbols['sp_source_calibration'][0],
        main_object_and_core=selected,app_static_stack_frames=frames,
        query_cap=config['SP_QUERY_CAP'],map_sha256=sha(linkmap),images=images,
        source_sha256={str(p.relative_to(ROOT)):sha(p) for p in sorted(files)},
        model_sha256={n:sha(model_dir/n) for n in ('champion_model.h','model_core.h')})
    (dest/'esp32s3.json').write_text(json.dumps(report,indent=2)+'\n')
    print(f"ESP-IDF v5.4.4 links with {static+reserve:,} B charged RAM. All seven object recompiles match.")


def build(work,out,model_dir):
    python,sdk,env=environment()
    work.mkdir(parents=True,exist_ok=True)
    with (work/'build.log').open('w') as log:
        rc=subprocess.run([python,sdk/'tools/idf.py','-C',PROJECT,'-B',work/'build',
                           '-D',f'SDKCONFIG={work}/sdkconfig','-D',f'SP_MODEL_DIR={model_dir}',
                           '-D','CMAKE_C_FLAGS=-Wno-array-parameter','build'],
                          env=env,stdout=log,stderr=subprocess.STDOUT)
    if rc.returncode:
        raise RuntimeError((work/'build.log').read_text()[-8000:])
    archive(work/'build',out,model_dir)


if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--work',type=Path,required=True)
    arg.add_argument('--out',type=Path,default=DISTRIBUTION/'deployment')
    arg.add_argument('--model-dir',type=Path,default=DISTRIBUTION)
    a=arg.parse_args()
    build(a.work.resolve(),a.out.resolve(),a.model_dir.resolve())
