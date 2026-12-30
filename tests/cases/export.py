import copy
import hashlib
import json
import os
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compact(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()


def text(value):
    return compact(value).decode()


def sums(result):
    """The receipt's two sums again, so that a changed core is refused for the change alone."""
    result['receipt']['core_sha256']=sha(compact(result['core']))
    result['receipt']['inventory_sha256']=sha(str(result['core'].get('inventory','')).encode())


def inside(result,key,change):
    """Change the JSON that one field of core carries as text."""
    value=json.loads(result['core'][key]);change(value);result['core'][key]=text(value)


def closing(result,old,new):
    """Change the closing record; the inventory and the holders stay bound to it."""
    record=result['core']['closing']
    assert old in record,old
    result['core']['closing']=record.replace(old,new,1)
    bound=sha(result['core']['closing'].encode())
    for key in ('inventory','holders'):
        inside(result,key,lambda value:value.__setitem__(0,bound))


def line(result,word):
    """The whole first line of the closing record that begins with this word."""
    return next(l for l in result['core']['closing'].split('\n') if l.startswith(word+' '))


def put(path,value):
    def change(result):
        target=result
        for step in path[:-1]: target=target[step]
        target[path[-1]]=value
    return change


def drop(path):
    def change(result):
        target=result
        for step in path[:-1]: target=target[step]
        del target[path[-1]]
    return change


def more(result,new):
    """One more line in the closing record, where the writer puts that key: record, then arg, after card."""
    record=result['core']['closing'];lines=record.split('\n')[:-1]
    at=len(lines) if new.startswith('arg ') else max(
        i for i,l in enumerate(lines) if l.startswith(('card ','record ')))+1
    lines.insert(at,new)
    closing(result,record,'\n'.join(lines)+'\n')


def added(new):
    return lambda result:more(result,new)


def card_text(result):
    closing(result,'card '+result['core']['card'][0],'card fixture-only')
    result['core']['card'][0]='fixture-only'


def item_value(result):
    inside(result,'inventory',lambda v:v[1][0].__setitem__(2,'fixture only'))
    result['receipt']['items'][0]['kind']='md1'


def of(kind,value):
    return lambda result:closing(result,line(result,kind),kind+' '+value)


def handed(old,new):
    """Change the hand-back inside a result; the closing record and made_by follow it."""
    def change(result):
        was=line(result,'handback-sha256')
        assert old in result['core']['handback'],old
        result['core']['handback']=result['core']['handback'].replace(old,new,1)
        closing(result,was,'handback-sha256 '+sha(result['core']['handback'].encode()))
        result['receipt']['made_by']=result['receipt']['made_by'].replace(old,new)
    return change


ONE_WORD = 'fixture-only-fixture-only-fixture'


def added_item(kind,label,kit=None,state='verified',copies=({'form':'steel'},)):
    """One item after the inventory's."""
    def change(result):
        items=result['receipt']['items']
        items.append({'index':len(items),'kit':kit or items[0]['kit'],'label':label,'kind':kind,
                      'state':state,'copies':list(copies)})
    return change


def no_item(result):
    inside(result,'inventory',lambda v:v.__setitem__(1,[]))
    result['receipt'].update(items=[],bags=[],recovery=[])


def blank(part,key):
    """The first item without its kit or its label, in the inventory and in the receipt."""
    def change(result):
        inside(result,'inventory',lambda v:v[1][0].__setitem__(part,''))
        result['receipt']['items'][0][key]=''
    return change


# One change to a real result each. All but the two sum rows get the sums made again.
REFUSED_CORE = [
    ('an extra key in core',put(['core','note'],'fixture only')),
    ('core without its digest',drop(['core','digest'])),
    ('approval in capitals',lambda r:r['core'].__setitem__('approval',r['core']['approval'].upper())),
    ('card that is no list',lambda r:r['core'].__setitem__('card',r['core']['card'][0])),
    ('card that is no card string',card_text),
    ('card that the closing record does not carry',lambda r:r['core']['card'].append(r['core']['card'][0])),
    ('closing that is no text',lambda r:r['core'].__setitem__('closing',[r['core']['closing']])),
    ('closing with an unknown line',lambda r:closing(r,'card ','note fixture\ncard ')),
    ('closing of another network',of('network','regtest')),
    ('closing of another plan id',of('plan-id','00000000')),
    ('closing of another plan',of('plan-sha256','0'*64)),
    ('closing of another hand-back',of('handback-sha256','0'*64)),
    ('closing record without its seat',added('record fixture')),
    ('closing lines out of their order',lambda r:closing(r,'card ','record @7=fixture\ncard ')),
    ('digest that is not hex',put(['core','digest'],'z'*16)),
    ('digest of another length',put(['core','digest'],'0'*15)),
    ('core of another format',put(['core','format'],'refugium-offline-result-2')),
    ('holders that are no text',put(['core','holders'],[])),
    ('holders not in compact form',lambda r:r['core'].__setitem__('holders',r['core']['holders']+' ')),
    ('holders bound to another closing',lambda r:inside(r,'holders',lambda v:v.__setitem__(0,'0'*64))),
    ('holders with a third part',lambda r:inside(r,'holders',lambda v:v.append('fixture'))),
    ('a holder with a fifth field',lambda r:inside(r,'holders',lambda v:v[1][0].append('fixture'))),
    ('a holder token that is not one word',
        lambda r:inside(r,'holders',lambda v:v[1][0].__setitem__(0,'fixture only'))),
    ('a holder role that is none',lambda r:inside(r,'holders',lambda v:v[1][0].__setitem__(1,'owner'))),
    ('a holder value of free text',lambda r:inside(r,'holders',lambda v:v[1][0][2].append('fixture only'))),
    ('a holder card digest that is not the core digest',
        lambda r:inside(r,'holders',lambda v:v[1][0][2].append('card digest: '+'0'*16))),
    ('a holder seed that is no seed name',lambda r:inside(r,'holders',lambda v:v[1][0].__setitem__(3,['fixture only']))),
    ('inventory that is no text',put(['core','inventory'],[])),
    ('inventory not in compact form',lambda r:r['core'].__setitem__('inventory',r['core']['inventory']+' ')),
    ('inventory bound to another closing',lambda r:inside(r,'inventory',lambda v:v.__setitem__(0,'0'*64))),
    ('inventory with a fourth part',lambda r:inside(r,'inventory',lambda v:v.append([]))),
    ('an item with a fourth field',lambda r:inside(r,'inventory',lambda v:v[1][0].append('fixture'))),
    ('an item value that is no seed name or card string',item_value),
    ('a payload plan that is no text',lambda r:inside(r,'inventory',lambda v:v[2].append(1))),
    ('an inventory with no item',no_item),
    ('an item without a kit',blank(0,'kit')),
    ('an item without a label',blank(1,'label')),
    ('a hand-back whose version is one long word',handed('mr-sitting 0.1.0-alpha.8','mr-sitting '+ONE_WORD)),
    ('a hand-back person that the plan does not name',handed('person dave','person '+ONE_WORD)),
    ('a root number of four digits',lambda r:inside(r,'holders',lambda v:v[1][0].__setitem__(3,['root 1000']))),
]

COPY = {'form':'paper'}
REFUSED_RECEIPT = [
    ('an extra key in receipt',put(['receipt','note'],'fixture only')),
    ('receipt without its bags',drop(['receipt','bags'])),
    ('receipt of another format',put(['receipt','format'],'refugium-sitting-receipt-2')),
    ('another network',put(['receipt','network'],'testnet4')),
    ('skip that is no boolean',put(['receipt','test_network_skip'],'false')),
    ('wallet check that did not pass',put(['receipt','wallet_check'],'failed')),
    ('made_by that the hand-back does not name',put(['receipt','made_by'],'fixture only')),
    ('seeds that are no list',put(['receipt','seeds'],{})),
    ('a seed with an extra key',put(['receipt','seeds',0,'note'],'fixture')),
    ('a seed letter of two letters',put(['receipt','seeds',0,'letter'],'AB')),
    ('a seed holder that the approval does not name',put(['receipt','seeds',0,'holder'],'Mallory')),
    ('a seed origin that is not one of the five',put(['receipt','seeds',0,'origin'],'found')),
    ('a seed passphrase that is not set or none',put(['receipt','seeds',0,'passphrase'],'hunter2')),
    ('a seed device that is not sitting or later',put(['receipt','seeds',0,'device'],'fixture')),
    ('items that are no list',put(['receipt','items'],{})),
    ('an item with an extra key',put(['receipt','items',0,'note'],'fixture')),
    ('an item with another index',put(['receipt','items',0,'index'],7)),
    ('an item of another kit',put(['receipt','items',0,'kit'],'Mallory')),
    ('an item of another label',put(['receipt','items',0,'label'],'fixture only')),
    ('an item of another kind',put(['receipt','items',0,'kind'],'md1')),
    ('a list shorter than the inventory',lambda r:r['receipt']['items'].pop()),
    ('an added label item with a free label',added_item('label','fixture only')),
    ('an added md1 item with a free label',added_item('md1','fixture only')),
    ('an added seed item with a free label',added_item('seed','fixture only')),
    ('an added item of a free kind',added_item('note','fixture only')),
    ('an added item of another kit',added_item('label','Root 1 label plate',kit='Mallory')),
    ('creator sheet that is not verified or none',put(['receipt','creator_sheet'],'yes')),
    ('bags that are no list',put(['receipt','bags'],{})),
    ('a bag of another kit',put(['receipt','bags'],[{'kit':'Mallory','state':"sealed (holder's word)"}])),
    ('a bag in another state',put(['receipt','bags',0,'state'],'open')),
    ('a bag with an extra key',put(['receipt','bags',0,'note'],'fixture')),
    ('a SeedHammer flag that is no boolean',put(['receipt','seedhammer_cleared'],1)),
    ('recovery that is no list',put(['receipt','recovery'],{})),
    ('a recovery row with an extra key',put(['receipt','recovery',0,'note'],'fixture')),
    ('a refuge that is no text',put(['receipt','recovery',0,'refuge'],5)),
    ('an empty path',put(['receipt','recovery',0,'path'],'')),
    ('recovery holders that are not kits',put(['receipt','recovery',0,'holders'],['Mallory'])),
    ('restorable that is no boolean',put(['receipt','recovery',0,'restorable'],'yes')),
]

def skipped_item(result):
    result['receipt']['items'][0].update(state='skipped-test-network',copies=[])


# These need something that one fixture has, so each names the fixture it changes.
REFUSED_ON = [
    ('closing arg of two words','hot',added('arg two words')),
    ('an unknown item state','cold',put(['receipt','items',0,'state'],'fixture')),
    ('skipped items without the skip','cold',skipped_item),
    ('a copy in another form','cold',put(['receipt','items',0,'copies'],[{'form':'gold'}])),
    ('a copy with an extra key','cold',put(['receipt','items',0,'copies'],[{'form':'paper','note':'fixture'}])),
    ('a verified item without a copy','cold',put(['receipt','items',0,'copies'],[])),
    ('a skipped receipt with a copy','skip',put(['receipt','items',0,'copies'],[COPY])),
    ('a skipped receipt that says restorable','skip',put(['receipt','recovery',0,'restorable'],True)),
    ('a skipped receipt with an added item','skip',
        added_item('label','Root 1 label plate',state='skipped-test-network',copies=())),
]


def extras(result):
    """The items that the sitting adds after the inventory: a root label, the md1 card, seed B."""
    items=result['receipt']['items'];kit=items[0]['kit']
    for kind,label in (('label','Root 1 label plate'),('md1','Wallet card (md1) (0, 0)'),('seed','SEED B')):
        items.append({'index':len(items),'kit':kit,'label':label,'kind':kind,'state':'verified',
                      'copies':[{'form':'steel'}]})


def unread(result):
    result['receipt']['items'][-1].update(state='printed-not-read-back',copies=[])


def digest(records):
    """A kit payload's Payload Digest over its public strings."""
    head=b'MNEMSYSW/pub/v1'+bytes([0,0,len(records)%256])
    half=sha(head+'\n'.join(records).encode())[:32]
    return ' '.join(half[i:i+4] for i in range(0,32,4))


def repacked(change):
    """A payload plan with one change, its digest and its count made again."""
    def apply(plan):
        lines=plan.split('\n')[:-1];change(lines)
        records=[l.removeprefix('record ') for l in lines if l.startswith('record ')]
        lines[3]='digest '+digest(records);lines[4]=f'records {len(records)}'
        return '\n'.join(lines)+'\n'
    return apply


def edited(change):
    """A payload plan with one change and nothing made again."""
    def apply(plan):
        lines=plan.split('\n')[:-1];change(lines)
        return '\n'.join(lines)+'\n'
    return apply


def line_at(place,value):
    return lambda lines:lines.__setitem__(place,value)


REFUSED_PLANS = [
    ('a seat card missing its second part',repacked(lambda lines:lines.pop(9))),
    ('a payload plan with a free line',repacked(lambda l:l.insert(-1,'note fixture'))),
    ('a payload plan with a record that is no card string',repacked(line_at(6,'record fixture only'))),
    ('a payload plan with a string under another kind',repacked(line_at(5,'card 1 mk1'))),
    ('a payload plan with a card of seed words',repacked(lambda l:l.__setitem__(slice(-1,-1),['card 5 ms1','record ms1qqqq']))),
    ('a payload plan with its cards out of order',repacked(line_at(5,'card 2 mr1'))),
    ('a payload plan with a card without a string',repacked(lambda l:l.insert(-1,'card 5 mk1'))),
    ('a payload plan with a set id that is not hex',repacked(line_at(1,'set fixture-only-set!'))),
    ('a payload plan with another digest',edited(line_at(3,'digest '+' '.join(['0000']*8)))),
    ('a payload plan with another count',edited(line_at(4,'records 99'))),
    ('a payload plan numbered as another',repacked(line_at(2,'payload 1 of 2'))),
    ('a payload plan without its end',edited(lambda l:l.pop())),
]


def empty_first_card(lines):
    """A card with no string before the others, which move up by one."""
    for place,text in enumerate(lines):
        if text.startswith('card '):
            _,number,kind=text.split(' ')
            lines[place]=f'card {int(number)+1} {kind}'
    lines.insert(5,'card 1 mk1')


REFUSED_PLANS+=[
    ('a payload plan with an empty card before another',repacked(empty_first_card)),
    ('a payload plan with no card',repacked(lambda l:l.__delitem__(slice(5,-1)))),
]


def with_plans(*plans):
    return lambda result:inside(result,'inventory',lambda v:v.__setitem__(2,list(plans)))


def with_values(*values):
    return lambda result:inside(result,'holders',lambda v:v[1][0][2].extend(values))


def wallet_values(root,result,leaves_changed,require):
    """The wallet's payload plan and holder values: real lines accepted, altered ones refused."""
    real=json.loads((root/'tests/fixtures/public-wallet-values.json').read_bytes())
    plan,key,check=real['payload_plan'],real['seat_key'],real['seat_check']
    mk1=next(value for _,_,value in json.loads(result['core']['inventory'])[1] if value.startswith('mk1'))
    card,core_digest=result['core']['card'][0],result['core']['digest']
    require(leaves_changed(with_plans(plan)),'valid result refused: a payload plan')
    for value in (card,'card digest: '+core_digest,'@0='+mk1,key,
                  key.replace('(letter C)','(typed @0, letter C)'),check):
        require(leaves_changed(with_values(value)),f'valid result refused: holder value {value[:20]}')
    exported=[name for name,change in REFUSED_PLANS if leaves_changed(with_plans(change(plan)))]
    if leaves_changed(with_plans(plan,plan)): exported.append('two payload plans numbered alike')
    for name,value in (
            ('an undecodable card with valid letters','mr1'+'q'*48),
            ('an undecodable seat part with valid letters','@0=mk1'+'q'*48),
            ('a seat number that is none','@x='+mk1),
            ('a seat card that is no card string','@0=fixture only'),
            ('a card with words after it',card+' fixture only'),
            ('a seat key line that does not read','seat key: fixture only'),
            ('a seat key line with free text as its typed number',
             key.replace('(letter C)','(typed @fixture only, letter C)')),
            ('a seat key line with a second line',key+'\nfixture only'),
            ('a seat check that does not read','--seat-check fixture only'),
            ('a seat check in a former form','--seat-check @0=sc:0000-0000-0000-0000-0000')):
        if leaves_changed(with_values(value)): exported.append(name)
    return exported


def results(root,work,command,require,binary):
    """The result goes back to the wallet that wrote the approval."""
    def fixture(name):
        folder=root/'tests/fixtures'
        return (json.loads((folder/f'public-result-{name}.json').read_bytes()),
                (folder/f'public-result-{name}-approval.json').read_bytes())
    def leaves(data,approval,name=None):
        name=name or sha(approval)
        source=work/'approval';source.write_bytes(approval)
        answer=command([binary,'result',name,source],input=data)
        require(answer.returncode in (0,2),'private or unmatched file exported')
        require(answer.stdout==(f'result {name}\n'.encode() if answer.returncode==0 else b''),
                'private or unmatched file exported')
        return answer.returncode==0

    real={name:fixture(name) for name in ('cold','hot','skip','owner-heir','emergency')}
    for name,(result,approval) in real.items():
        data=(root/f'tests/fixtures/public-result-{name}.json').read_bytes()
        require(compact(result)==data,f'the {name} fixture is not in the written form')
        require(leaves(data,approval),f'valid result refused: {name}')

    def changed(name,change):
        result,approval=real[name]
        result=copy.deepcopy(result);change(result);sums(result)
        return compact(result),approval

    for name,change in (('added items',extras),('an item printed and not read back',unread)):
        require(leaves(*changed('cold',change)),f'valid result refused: {name}')
    require(leaves(*changed('hot',put(['receipt','seeds',0,'origin'],'phone child of B'))),
            'valid result refused: a phone wallet grown from a seed')
    wallet=wallet_values(root,real['cold'][0],lambda change:leaves(*changed('cold',change)),require)

    # A main wallet: the verified receipt is accepted, the skipped one never.
    data=(root/'tests/fixtures/public-result-main.json').read_bytes()
    approval=(root/'tests/fixtures/public-result-main-approval.json').read_bytes()
    result=json.loads(data)
    require(leaves(data,approval),'valid result refused: a main wallet')
    result['receipt']['test_network_skip']=True
    for item in result['receipt']['items']: item.update(state='skipped-test-network',copies=[])
    for row in result['receipt']['recovery']: row['restorable']=False

    exported=wallet
    if leaves(compact(result),approval): exported.append('a skipped main wallet')
    for name,change in REFUSED_CORE:
        data,approval=changed('cold',change)
        if leaves(data,approval,real['cold'][0]['core']['approval']): exported.append(name)
    for name,change in REFUSED_RECEIPT:
        if leaves(*changed('cold',change)): exported.append(name)
    for name,base,change in REFUSED_ON:
        if leaves(*changed(base,change)): exported.append(name)
    def key(result):
        return next(l.split('=',1)[1] for l in result['core']['handback'].splitlines()
                    if l.startswith('record @'))
    public=key(real['cold'][0])
    require(leaves(*changed('cold',added('record @7='+public))),'valid typed record refused')
    # The current wallet labels the parent records. The hot fixture predates those labels.
    require(leaves(*changed('hot',lambda r:closing(r,'arg [','arg @0=['))),
            'valid labelled parent record refused')
    # Card strings that a decoder could repair, and lone parts whose own checksum is right.
    def flipped(text): return text[:-1]+('q' if text[-1]!='q' else 'p')
    def one_wrong(r):
        inside(r,'inventory',lambda rows:rows[1].__setitem__(1,[*rows[1][1][:2],flipped(mk1)]))
        r['receipt']['items'][1]['kind']='mk1'
    mk1=next(v for _,_,v in json.loads(real['cold'][0]['core']['inventory'])[1] if v.startswith('mk1'))
    if leaves(*changed('cold',one_wrong)): exported.append('an mk1 string with one wrong character')
    lone={'mr1':'mr1p7g4gsgqy9qzz9u34gvgqrzg6027ejqyrpqqxpxrgyg5r3f8z5j862elvez52xxu',
          'md1':'md1psgcyqsqyqfdsssj5qqcqz6qu79mg9p2sghwsv0jskp2rsal4egzsuprdssyhwl43r'}
    second='md1psgcyqsg8ndxfl63kufyfsjwlt2vkk2nlqmlvch5n4shwf72gqrlpypltrdlamj'
    plan=json.loads((root/'tests/fixtures/public-wallet-values.json').read_bytes())['payload_plan']
    for kind,parts in (('mr1',[lone['mr1']]),('md1',[lone['md1']]),('md1',[lone['md1'],second])):
        rows=['card 5 '+kind]+['record '+part for part in parts]
        if leaves(*changed('cold',with_plans(repacked(lambda l:l.__setitem__(slice(-1,-1),rows))(plan)))):
            exported.append(f'a payload with {len(parts)} part of an {kind} card')
    def lone_card(r):
        closing(r,'card '+r['core']['card'][0],'card '+lone['mr1']);r['core']['card'][0]=lone['mr1']
    if leaves(*changed('cold',lone_card)): exported.append('a core card without its other part')
    # Each value of the phone check, one at a time.
    lines=real['hot'][0]['core']['closing'].split('\n')
    def after(flag): return lines[lines.index('arg '+flag)+1]
    for flag,value in (('--hot-record','fixture'),('--hot-key','fixture'),('--hot-parent-passphrase','fixture'),
                       ('--hot-parent-fp','fixture'),('--first-hot-child','fixture')):
        change=lambda r:closing(r,'arg '+flag+'\n'+after(flag),'arg '+flag+'\narg '+value)
        if leaves(*changed('hot',change)): exported.append('a free value of '+flag)
    for kind in ('md1','mr1','mk1'):
        def broken(r):
            inside(r,'inventory',lambda rows:rows[1][1].__setitem__(2,kind+'q'*48))
            r['receipt']['items'][1]['kind']=kind
        if leaves(*changed('cold',broken)): exported.append('undecodable '+kind+' inventory part')
    for label,value in [('wrong network',key(fixture('main')[0])),('plain text','fixture'),
                        ('seed words','abandon '*11+'about'),('private key prefix','[12345678/1h]tprv')]:
        if leaves(*changed('cold',added('record @7='+value))): exported.append(label)
    for word in ('one-word','--passphrase','--passphrase=fixture','--network'):
        if leaves(*changed('hot',added('arg '+word))): exported.append('unexpected closing argument')
    if leaves(*changed('hot',lambda r:closing(r,'arg signet','arg main'))):
        exported.append('phone check on a different network')
    if leaves(*changed('cold',added('arg fixture'))):
        exported.append('arg words without a phone wallet')
    for key in ('core_sha256','inventory_sha256'):
        result,approval=copy.deepcopy(real['cold']);result['receipt'][key]='0'*64
        if leaves(compact(result),approval): exported.append(f'a wrong {key}')

    good,approval=real['cold']
    value=json.loads(approval)
    value['plan']=value['plan'].replace('person erin','person guest')
    other=compact(value)
    result=copy.deepcopy(good);result['core']['approval']=sha(other);sums(result)
    if leaves(compact(result),other): exported.append('the approval of another plan')
    for name,data in (
            ('another result format',compact(dict(good,format='refugium-offline-result-1'))),
            ('an extra outer key',compact(dict(good,extra='x'))),
            ('another approval',changed('cold',put(['core','approval'],'0'*64))[0]),
            ('a hand-back that is none',changed('cold',put(['core','handback'],'fixture only\n'))[0]),
            ('another plan in the hand-back',changed('cold',lambda r:r['core'].__setitem__(
                'handback',r['core']['handback'].replace('plan-id 0000006a','plan-id 0000006b')))[0]),
            ('spaces in the JSON',json.dumps(good).encode()),
            ('a line end after the JSON',compact(good)+b'\n'),
            ('a plates file','refugium-plates 1\nfixture only\n'.encode()),
            ('an empty file',b'')):
        if leaves(data,approval): exported.append(name)
    if leaves(compact(good),approval,'0'*64): exported.append('a result under another name')
    if leaves(compact(good),real['hot'][1]): exported.append("another wallet's approval")
    require(not exported,'private or unmatched file exported: '+'; '.join(exported))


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
    results(root,work,command,require,binary)
    if not component: raise blocked('the output-mount isolation and durability cases require the booted image')
