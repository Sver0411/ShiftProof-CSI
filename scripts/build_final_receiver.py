"""Link the aligned ordered-feature receiver and archive its ESP32-S3 build evidence."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'board'
OUT = ROOT / 'results/deployment'
CORE = ('finalist_features', 'final_controller', 'final_receiver')
ALLOC = {'malloc','free','calloc','realloc','aligned_alloc','heap_caps_malloc','pvPortMalloc'}


def output(argv, **kwargs):
    return subprocess.check_output(list(map(str, argv)), text=True, **kwargs)


def environment():
    env = dict(os.environ, IDF_COMPONENT_MANAGER='0', IDF_TARGET='esp32s3',
               PYTHONDONTWRITEBYTECODE='1')
    sdk = Path(env.get('IDF_PATH', Path.home()/'esp/esp-idf')).resolve()
    env['IDF_PATH'] = str(sdk)
    if 'IDF_PYTHON_ENV_PATH' in env:
        python = Path(env['IDF_PYTHON_ENV_PATH']) / 'bin/python'
    else:
        envs = Path(env.get('IDF_TOOLS_PATH', Path.home()/'.espressif')) / 'python_env'
        python = sorted(envs.glob('idf5.4*_env/bin/python'))[-1]
    for line in output([python,sdk/'tools/idf_tools.py','export','--format','key-value'],env=env).splitlines():
        key,sep,val = line.partition('=')
        if sep: env[key] = val.replace('$PATH',env['PATH'])
    return python,sdk,env


def archive(build, destination):
    desc = json.loads((build/'project_description.json').read_text())
    assert desc['target'] == 'esp32s3' and desc['git_revision'] == 'v5.4.4'
    gcc = Path(desc['c_compiler'])
    prefix = desc['monitor_toolprefix']
    nm = gcc.with_name(prefix+'nm')
    size = gcc.with_name(prefix+'size')
    elf = build/desc['app_elf']
    symbols = {}
    for line in output([nm,'-S',elf]).splitlines():
        fields=line.split()
        if len(fields)==4:
            address,n,section,key=fields
            symbols[key]=(int(n,16),section)
    required={'esp_heap_trace_alloc_hook','bf_offer','bf_take','bf_decode','bf_push','bf_reset','bf_init','bf_step',
              'bf_reply','bf_audit','on_csi','app_main','esp_wifi_set_csi_rx_cb','bf_source_model','receiver'}
    assert required <= symbols.keys(), required-symbols.keys()
    dest=Path(destination)
    dest.mkdir(parents=True,exist_ok=True)
    app=build/desc['app_bin']
    flash_files=json.loads((build/'flasher_args.json').read_text())['flash_files']
    images={}
    for offset,name in flash_files.items():
        p=build/name
        shutil.copyfile(p,dest/p.name)
        images[offset]={'file':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    link_map=elf.with_suffix('.map')
    (dest/'b_finalist_s3.map.gz').write_bytes(gzip.compress(link_map.read_bytes(),mtime=0))
    frames={}
    map_text=link_map.read_text(errors='replace').split('Linker script and memory map',1)[-1]
    lib_sections=re.findall(r'^ +\.text[^\s]*\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+'
        r'[^\n]*?(libm\.a|libgcc\.a)\(([^)]+)\)\s*$',map_text,re.M)
    math_library_text={name:sum(int(n,16) for addr,n,archive,_ in lib_sections
                                if archive==name and int(addr,16)!=0)
                       for name in ('libm.a','libgcc.a')}
    object_sizes={}
    imports={}
    for name in (*CORE,'main'):
        obj=next((build/'esp-idf/main').rglob(name+'.c.obj'))
        secs={k:int(v) for k,v in re.findall(r'^\s*(\.\S+)\s+(\d+)\s+', output([size,'-A',obj]),re.M)}
        object_sizes[name]={'text':sum(v for k,v in secs.items() if k.startswith('.text')),
                            'literals_rodata':sum(v for k,v in secs.items() if k.startswith(('.rodata','.literal'))),
                            'data_bss':sum(v for k,v in secs.items() if k.startswith(('.sdata','.sbss','.data','.bss')))}
        imports[name]=sorted(line.split()[-1] for line in output([nm,'-u',obj]).splitlines() if line.strip())
        for line in obj.with_suffix('.su').read_text().splitlines():
            fn,n,mode=line.split('\t')
            if mode != 'static': raise ValueError('unbounded frame '+line)
            frames[fn.split(':')[-1]]=int(n)
    # Xtensa relaxes same-image C calls to direct call8 instructions; measure
    # their application frame chain from the linked disassembly. SDK, libm,
    # indirect calls and interrupt paths are outside this static estimate.
    objdump=gcc.with_name(prefix+'objdump')
    calls={}
    for name in frames:
        disasm=output([objdump,'--disassemble='+name,elf])
        calls[name]=sorted({dest for dest in re.findall(r'\bcall(?:0|4|8|12)\s+[^\n]*?<([^>]+)>',disasm)
                            if dest in frames and dest!=name})
    def depth(name):
        children=[depth(target) for target in calls[name]]
        n,path=max(children,default=(0,[]))
        return frames[name]+n,[name]+path
    scoped_stack={entry:dict(zip(('bytes','path'),depth(entry))) for entry in ('app_main','on_csi')}
    # These are target ABI measurements. The synthetic size probe stays outside
    # the flashed image and never executes.
    layouts = {'packet':'bf_packet','mailbox_including_both_packets':'bf_mailbox',
               'feature_state':'bf_window','controller_state_including_tickets':'bf_session',
               'frame_52_complex_float':'bf_iq[52]','output_48_float':'float[48]'}
    with tempfile.TemporaryDirectory() as temp:
        temp=Path(temp)
        source=temp/'sizes.c'
        source.write_text('#include "final_receiver.h"\n#include "final_controller.h"\n'+
            ''.join('unsigned char '+n+'[sizeof('+ctype+')];\n' for n,ctype in layouts.items()))
        probe=temp/'sizes.o'
        subprocess.run([gcc,'-std=c11','-I',ROOT/'native','-c',source,'-o',probe],check=True)
        measured={}
        for line in output([nm,'-S',probe]).splitlines():
            fields=line.split()
            if len(fields)==4 and fields[3] in layouts: measured[fields[3]]=int(fields[1],16)
        assert measured.keys()==layouts.keys()
    allocator=sorted(ALLOC & {sym for x in CORE for sym in imports[x]})
    assert not allocator
    m=output([size,'-A',elf])
    elf_sections={k:int(v) for k,v in re.findall(r'^\s*(\.\S+)\s+(\d+)\s+',m,re.M)
                  if k.startswith(('.iram','.flash','.dram','.rtc'))}
    math_imports=sorted({n for name in CORE for n in imports[name]
                         if re.search(r'^__(?:[a-z]+(?:sf|df|di)\d|.*(?:sf|df).*)$',n)
                         or n in {'expf','sqrtf','atan2f','logf','log1pf','cosf','sinf','cos','sin','powf','fmaxf','fminf','fabsf','hypotf','roundf','lrintf','exp','sqrt','asinhf'}})
    math_symbols={k:symbols[k][0] for k in math_imports if k in symbols}
    rom_symbols = {line.split()[-1] for line in output([nm,elf]).splitlines()
                   if len(line.split())==3 and line.split()[1]=='A'}
    math_rom = sorted(rom_symbols.intersection(math_imports))
    project_text=sum(sizes['text'] for sizes in object_sizes.values())
    config=json.loads((build/'config/sdkconfig.json').read_text())
    source_inputs = [*sorted(PROJECT.rglob('*.c')),PROJECT/'CMakeLists.txt',PROJECT/'sdkconfig.defaults',
        PROJECT/'main/Kconfig.projbuild',PROJECT/'main/CMakeLists.txt',ROOT/'native/final_model.h']
    for name in CORE:
        source_inputs.extend(ROOT/'native'/f'{name}.{ext}' for ext in ('h','c'))
    source_hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_inputs}
    report=dict(source_sha256=source_hashes,target=desc['target'],idf=desc['git_revision'],compiler=output([gcc,'--version']).splitlines()[0],
        callback_setup='registered CSI on live unassociated STA, fixed channel, promiscuous data RX, LLTF-only',
        linked=True,board_execution=False,physical_latency_us=None,physical_energy_j=None,physical_stack_high_water_bytes=None,
        physical_packet_loss=None,original_ht20_capture=None,
        image_bytes=app.stat().st_size,flash_images=images,map_sha256=hashlib.sha256(link_map.read_bytes()).hexdigest(),
        target_elf_sections=elf_sections,component_objects=object_sizes,component_object_text_bytes=project_text,
        core_object_text_bytes=sum(object_sizes[n]['text'] for n in CORE),
        runtime_target_abi_bytes=measured,receiver_bytes=symbols['receiver'][0],model_flash_bytes=symbols['bf_source_model'][0],
        total_project_static_ram_bytes=sum(v['data_bss'] for v in object_sizes.values()),
        application_stack_reservation_bytes=config['ESP_MAIN_TASK_STACK_SIZE'],external_core_allocator_imports=allocator,
        core_undefined_symbols={k:imports[k] for k in CORE},math_imports=math_imports,direct_math_linked_symbol_bytes=math_symbols,math_symbols_in_rom=math_rom,whole_image_math_library_text=math_library_text,
        application_frame_bytes=frames,all_project_frames_sum_excluding_libraries=sum(frames.values()),
        linked_direct_application_stack_paths=scoped_stack,
        linked_required_symbols={k:symbols[k][0] for k in sorted(required)},capture_enabled=config['BF_CAPTURE_ONE'],scoped_device_heap_hook=config['HEAP_USE_HOOKS'],
        source_mac=config['BF_SOURCE_MAC'],channel=config['BF_CHANNEL'],query_cap=config['BF_QUERY_CAP'],
        sdkconfig_defaults_sha256=hashlib.sha256((PROJECT/'sdkconfig.defaults').read_bytes()).hexdigest(),
        model_header_sha256=hashlib.sha256((ROOT/'native/final_model.h').read_bytes()).hexdigest(),
        scope='Object .text before linker GC; full map includes SDK. .su frame sum excludes library/SDK/ISR paths. Runtime telemetry requires hardware.')
    (dest/'esp32s3.json').write_text(json.dumps(report,indent=2)+'\n')
    print(f"{app.stat().st_size} bytes linked, {report['total_project_static_ram_bytes']} project static RAM, {project_text} project instruction bytes")


def build(where,out):
    where=Path(where).resolve()
    where.mkdir(parents=True,exist_ok=True)
    python,sdk,env=environment()
    argv=[python,sdk/'tools/idf.py','-C',PROJECT,'-B',where/'build','-D','SDKCONFIG='+str(where/'sdkconfig'),'build']
    with (where/'build.log').open('w') as log:
        result=subprocess.run(argv,env=env,stdout=log,stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError((where/'build.log').read_text()[-6500:])
    archive(where/'build',out)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,help='retain/reuse build for IDF monitor, flashing, menuconfig')
    p.add_argument('--out',type=Path,default=OUT)
    args=p.parse_args()
    if args.work:
        build(args.work,args.out)
    else:
        with tempfile.TemporaryDirectory(prefix='b-finalist-idf-') as scratch: build(scratch,args.out)
