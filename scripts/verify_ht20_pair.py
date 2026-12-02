"""Verify a paired binary driver dump and unscaled CSI_DATA row through both C decoders."""
import argparse
import csv
import ctypes as ct
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]

class Packet(ct.Structure):
    _fields_=[('mac',ct.c_uint8*6),('channel',ct.c_uint8),('secondary',ct.c_uint8),
              ('bandwidth',ct.c_uint8),('sig_mode',ct.c_uint8),('rx_state',ct.c_uint8),
              ('first_invalid',ct.c_uint8),('length',ct.c_uint16),('timestamp',ct.c_uint32),
              ('iq',ct.c_int8*128)]

class CsvPacket(ct.Structure):
    _fields_=[('sequence',ct.c_uint32),('timestamp_us',ct.c_uint32),('mac',ct.c_uint8*6),
              ('channel',ct.c_uint8),('invalid',ct.c_uint8),('bandwidth',ct.c_uint8),
              ('secondary',ct.c_uint8),('sig_mode',ct.c_uint8),('stbc',ct.c_uint8),
              ('length',ct.c_uint16),('iq',ct.c_int16*128)]


def verify(payload,row):
    with tempfile.TemporaryDirectory(prefix='ht20-pair-') as d:
        binary=Path(d)/'decoder.so'
        subprocess.run(['cc','-std=c11','-O2','-shared','-fPIC',ROOT/'native/final_receiver.c',
                        ROOT/'native/esp_csi.c','-o',binary],check=True)
        lib=ct.CDLL(str(binary))
        lib.sp_parse_csv.argtypes=[ct.c_char_p,ct.c_size_t,ct.POINTER(CsvPacket)]
        csv_packet=CsvPacket()
        if lib.sp_parse_csv(row,len(row),ct.byref(csv_packet))!=0: raise ValueError('C parser rejected row')
        fields=next(csv.reader([row.decode().strip()]))
        signed=list((ct.c_int8*len(payload)).from_buffer_copy(payload))
        if len(fields)!=25 or len(payload)!=128 or json.loads(fields[-1])!=signed:
            raise ValueError('length or signed-byte mismatch')
        p=Packet()
        for k in ['mac','channel','secondary','bandwidth','sig_mode','length']: setattr(p,k,getattr(csv_packet,k))
        p.timestamp=csv_packet.timestamp_us
        p.first_invalid=csv_packet.invalid
        p.rx_state=int(fields[21])
        p.iq[:]=signed
        if not lib.bf_supported(ct.byref(p)) or not lib.sp_profile_supported(ct.byref(csv_packet)):
            raise ValueError('unsupported fixed LLTF-first HT20 profile')
        floats=(ct.c_float*104)()
        doubles=(ct.c_double*104)()
        lib.bf_decode(ct.byref(p),floats)
        if not lib.sp_packet_frame(ct.byref(csv_packet),doubles): raise ValueError('invalid frame')
        for i,k in enumerate([*range(-26,0),*range(1,27)]):
            bin=k%64
            expected=[signed[2*bin+1],signed[2*bin]]
            if k==1 and p.first_invalid: expected=[0,0]
            if list(floats[2*i:2*i+2])!=expected or list(doubles[2*i:2*i+2])!=expected:
                raise ValueError(f'signed tone {k} differs')
    return {'driver_bytes':len(payload),'signed_pairs_checked':52,'first_word_invalid':p.first_invalid,
            'timestamp_us':p.timestamp,'channel':p.channel,'payload_sha256':hashlib.sha256(payload).hexdigest(),
            'row_sha256':hashlib.sha256(row).hexdigest()}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--log',type=Path,help='receiver paired DRIVER_HEX and CSI_DATA capture log')
    cli.add_argument('--payload',type=Path)
    cli.add_argument('--row',type=Path)
    cli.add_argument('--save',type=Path,help='write the already verified pair to a new directory')
    args=cli.parse_args()
    if args.log:
        lines=args.log.read_bytes().splitlines()
        raw=next(l for l in lines if l.startswith(b'DRIVER_HEX,')).split(b',')
        row=next(l for l in lines if l.startswith(b'CSI_DATA,'))
        payload=bytes.fromhex(raw[3].decode())
        cols=next(csv.reader([row.decode()]))
        if cols[1]!=raw[1].decode() or cols[18]!=raw[2].decode():
            raise ValueError('packet sequence/timestamp mismatch')
        row+=b'\n'
    elif args.payload and args.row:
        payload=args.payload.read_bytes()
        row=args.row.read_bytes()
    else: cli.error('provide --log or --payload and --row')
    summary=verify(payload,row)
    if args.save:
        args.save.mkdir(parents=True,exist_ok=False)
        (args.save/'payload.bin').write_bytes(payload)
        (args.save/'row.csv').write_bytes(row)
        (args.save/'verified.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__': main()
