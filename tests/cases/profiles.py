import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile


def check(root,work,command,require,blocked,component):
    base = json.loads((root / 'image/base.lock.json').read_text())
    require(base.get('suite') == 'noble' and base['architecture'] == 'amd64',
            'image base differs from the receiver-supported target')
    folder=Path(os.environ.get('W3_PROFILES',root/'image/profiles'))
    if not folder.is_dir():
        raise blocked('no role manifests supplied')
    roles={p.stem:json.loads(p.read_bytes()) for p in folder.glob('*.json')}
    require(roles.keys()=={'sitting-stick','node'},'image roles share the wrong kernel')
    sitting,node=roles['sitting-stick'],roles['node']
    def symbols(role):
        return set((root/'image/kernel'/role['config']).read_text().splitlines())
    require(sitting['config']!=node['config'] and sitting['suffix']=='-mr-sitting' and node['suffix']=='-mr-node',
            'image roles share the wrong kernel')
    require('CONFIG_NETDEVICES=y' not in symbols(sitting) and 'CONFIG_NETDEVICES=y' in symbols(node),
            'image roles share the wrong kernel')
    require({'CONFIG_FRAMEBUFFER_CONSOLE=y', 'CONFIG_DRM_FBDEV_EMULATION=y'} <= symbols(sitting),
            'sitting kernel cannot display boot refusals on the framebuffer console')
    require('mr-sitting' in sitting['applications'] and 'mr-sitting' not in node['applications'],
            'image roles share the wrong kernel')
    require({'cryptsetup','e2fsprogs'} <= set(sitting['packages']) and 'cryptsetup' not in node['packages'],
            'the encrypted scratch folder packages belong to the sitting role')
    require({'CONFIG_BLK_DEV_RAM=y','CONFIG_DM_CRYPT=y','CONFIG_CRYPTO_XTS=y'} <= symbols(sitting),
            'sitting kernel cannot provide the encrypted scratch folder')
    require('CONFIG_INTEL_IOMMU_DEFAULT_ON=y' in symbols(sitting),
            'sitting kernel does not translate device memory access from the start')
    require(not {f'CONFIG_{key}=y' for key in ('MAGIC_SYSRQ','PROC_KCORE','DEBUG_FS')} & symbols(sitting),
            'sitting kernel keeps a debugging door')
    applications={'mr','mr-sitting','mr-gui','mr-finalize-sitting','me','ms','mk','picotool'}
    def accepted(names):
        bundle = Path(tempfile.mkdtemp(prefix="bundle-", dir=work))
        rows=[]
        for name in sorted(names):
            data=name.encode()
            (bundle/name).write_bytes(data)
            digest=hashlib.sha256(data).hexdigest()
            rows.append({'name':name,'revision':'a'*40,'source':name,'source_sha256':digest,'artifact':name,
                         'artifact_sha256':digest,'license':'fixture','recipe_sha256':'b'*64,
                         'lockfile_sha256':'c'*64,'policy':'strict' if name=='mr-sitting' else 'standard'})
        manifest=bundle/'inputs.json'
        manifest.write_text(json.dumps({'role':'sitting-stick','applications':rows}))
        return command([sys.executable,'-B',root/'scripts/check-inputs.py','sitting-stick',bundle,
                        '--trusted-digest',hashlib.sha256(manifest.read_bytes()).hexdigest()]).returncode==0
    # mr-sitting starts mr-finalize-sitting from beside itself, so a bundle without it cannot sit.
    require(not accepted(applications-{'mr-finalize-sitting'}),'application roles differ')
    require(not accepted(applications-{'mr-gui'}),'application roles differ')
    require(accepted(applications),'application roles differ')
    require(set(sitting['applications'])==applications,'application roles differ')
