import hashlib
import json
import os
from pathlib import Path


def check(root,work,command,require,blocked,component):
    binary=os.environ.get('W3_PUBLIC_CODEC')
    fake=b'refugium-plates 1\nfixture only\n'
    name='refugium-handback-0000000c.txt'
    if not binary:
        if os.environ.get('W3_NEGATIVE_NAME_ONLY')=='1':
            require(not name.startswith('refugium-handback-'),'private or unmatched file exported')
        raise blocked('set W3_PUBLIC_CODEC to the pinned codec utility')
    plan=root/'tests/fixtures/public-plan.txt'
    r=command([binary,'handback','0000000c',plan],input=fake)
    require(r.returncode==2 and not r.stdout,'private or unmatched file exported')
    fixture=os.environ.get('W3_SIGNET_HANDBACK',root/'tests/fixtures/public-handback.txt')
    handback=Path(fixture).read_bytes()
    require(command([binary,'handback','0000000c',plan],input=handback).returncode==0,'valid hand-back refused')
    bad=work/'plan';bad.write_bytes(plan.read_bytes()+b'\n')
    require(command([binary,'handback','0000000c',bad],input=handback).returncode==2,'private or unmatched file exported')
    bad.write_bytes(plan.read_bytes().replace(b'person holder\n',b'person guest\n'))
    require(command([binary,'plan','0000000c'],input=bad.read_bytes()).returncode==0,'valid plan refused')
    different=command([binary,'handback','0000000c',bad],input=handback)
    require(different.returncode==2 and different.stdout==b'','private or unmatched file exported')
    # The result goes back to the wallet that wrote the approval.
    def sha(data): return hashlib.sha256(data).hexdigest()
    def compact(value): return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    approval=compact({'format':'refugium-offline-sitting-3','plan':plan.read_text()})
    identity=sha(approval)
    request=work/'approval';request.write_bytes(approval)
    def result(core=(),**fields):
        inner={'approval':identity,'handback':handback.decode(),**dict(core)}
        return {'core':inner,'format':'refugium-offline-result-2',
                'receipt':{'core_sha256':sha(compact(inner))},**fields}
    def leaves(data,name=identity,source=request):
        answer=command([binary,'result',name,source],input=data)
        require(answer.returncode in (0,2),'private or unmatched file exported')
        require(answer.stdout==(f'result {name}\n'.encode() if answer.returncode==0 else b''),
                'private or unmatched file exported')
        return answer.returncode==0
    good=result()
    require(leaves(compact(good)),'valid result refused')
    for bad in (compact(result(format='refugium-offline-result-1')),compact(result(extra='x')),
                compact(result(receipt={'core_sha256':'0'*64})),compact(result(core={'approval':'0'*64})),
                compact(result(core={'handback':'fixture only\n'})),
                compact(result(core={'handback':handback.decode().replace('plan-id 0000000c','plan-id 0000000d')})),
                json.dumps(good).encode(),compact(good)+b'\n',fake,b''):
        require(not leaves(bad),'private or unmatched file exported')
    require(not leaves(compact(good),'0'*64),'private or unmatched file exported')
    other=compact({'format':'refugium-offline-sitting-3',
                   'plan':plan.read_text().replace('person holder','person guest')})
    second=work/'other';second.write_bytes(other)
    require(not leaves(compact(result(core={'approval':sha(other)})),sha(other),second),
            'private or unmatched file exported')
    if not component: raise blocked('the output-mount isolation and durability cases require the booted image')
