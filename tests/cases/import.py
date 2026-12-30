import hashlib
import json
import os
from pathlib import Path


def check(root,work,command,require,blocked,component):
    binary=os.environ.get('W3_PUBLIC_CODEC')
    invalid=b'refugium-plan 1\nnetwork signet\nplan-id 01234567\n\nprivate fixture data\n'
    if not binary:
        if os.environ.get('W3_NEGATIVE_HEADER_ONLY')=='1':
            require(not invalid.startswith(b'refugium-plan 1\n'),'unsafe import or source changed')
        raise blocked('set W3_PUBLIC_CODEC to the pinned codec utility')
    r=command([binary,'plan','01234567'],input=invalid)
    require(r.returncode==2 and not r.stdout,'unsafe import or source changed')
    good=(root/'tests/fixtures/public-plan.txt').read_bytes()
    r=command([binary,'plan','0000000c'],input=good)
    require(r.returncode==0 and r.stdout==b'plan 0000000c cold\n','unsafe import or source changed')
    require(command([binary,'plan','01234567'],input=good).returncode==2,'unsafe import or source changed')
    # The wallet's approval carries its plan and is named by its own SHA-256.
    def approval(**fields):
        value={'format':'refugium-offline-sitting-3','network':'signet','plan':good.decode()}
        value.update(fields)
        return json.dumps(value).encode()
    def takes(data,name=None):
        name=name or hashlib.sha256(data).hexdigest()
        answer=command([binary,'approval',name],input=data)
        require(answer.returncode in (0,2),'unsafe import or source changed')
        require(answer.stdout==(f'approval {name}\n'.encode() if answer.returncode==0 else b''),
                'unsafe import or source changed')
        return answer.returncode==0
    require(takes(approval()),'valid approval refused')
    require(takes(approval(tip_source='typed',node_height=1,node_median_time=2,
                           typing_confirmed=True,owner_heir=False,receipt_states=['verified'])),
            'current approval fields refused')
    for bad in (approval(extra='fixture'),approval(format='refugium-offline-sitting-2'),approval(plan=invalid.decode()),
                approval(plan=good.decode()+'\n'),approval(plan=None),good,b'{}',b'',
                approval(filler='x'*(1024*1024))):
        require(not takes(bad),'unsafe import or source changed')
    require(not takes(approval(),'0'*64),'unsafe import or source changed')
    if not component: raise blocked('read-only FAT32 and graphical import on the image are required')
