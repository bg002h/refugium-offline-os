import importlib.util
import os
import sys
import gzip


def check(root, work, command, require, blocked, component):
    target=root/'image/stick/preflight.py'
    # Control: a stock Debian session can start a normal program with no preflight at all.
    baseline=command([sys.executable,'-B','-c','print("wallet entry reached")'])
    if not target.is_file():
        require(b'wallet entry reached' not in baseline.stdout,'unsafe boot reached the wallet')
    spec=importlib.util.spec_from_file_location('w3_preflight',target)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for d in ('proc/sys/kernel','sys/class/net/lo','etc/refugium','usr/lib/refugium','usr/bin','run/user/1000','home/live','tmp'):
        (work/d).mkdir(parents=True,exist_ok=True)
    (work/'run/user/1000').chmod(0o700)
    config=''.join('CONFIG_'+k+'=y\n' for k in mod.REQUIRED)
    config_file=work/'proc/config.gz'
    config_file.write_bytes(gzip.compress(config.encode()))
    (work/'etc/os-release').write_text('ID=mr-sitting-stick\n')
    (work/'proc/sys/kernel/osrelease').write_text('6.12.118-mr-sitting\n')
    (work/'proc/self').mkdir()
    mounts='''1 0 0:1 / / ro - squashfs /dev/loop0 ro
2 1 0:2 / /proc rw - proc proc rw
3 1 0:3 / /sys rw - sysfs sysfs rw
4 1 0:4 / /run rw - tmpfs tmpfs rw
5 1 0:5 / /home rw - tmpfs tmpfs rw
6 1 0:6 / /tmp rw - tmpfs tmpfs rw
'''
    m=work/'proc/self/mountinfo';m.write_text(mounts)
    binary=work/'usr/bin/mr-sitting'; binary.write_bytes(b'test strict input')
    import hashlib
    digest=hashlib.sha256(binary.read_bytes()).hexdigest()
    (work/'usr/lib/refugium/strict-helper.sha256').write_text(digest+'\n')
    cmdline = work/'proc/cmdline'
    boot_report = work/'run/refugium-mem-auto-init'
    cmdline.write_text((root/'image/boot/cmdline').read_text())
    boot_report.write_text('mem auto-init: stack:all(zero), heap alloc:on, heap free:on\n')
    marker = work/'etc/mr-sitting/strict-memory'
    marker.parent.mkdir()
    marker.touch()
    def seen(limits=(536870912,536870912)):
        return mod.check(work, '/run/user/1000',os.getuid(),limits)
    require(seen() is None,'valid boot refused')
    for path, bad in [(cmdline, 'ro noresume'), (cmdline, 'ro -- init_on_free=1'),
                      (cmdline, 'init_on_free=1 init-on-free=0'),
                      (boot_report, 'mem auto-init: stack:off, heap alloc:on, heap free:off')]:
        good = path.read_text()
        path.write_text(bad)
        require(seen()==mod.MEMORY, 'page clearing mutation passed preflight')
        path.unlink()
        require(seen()==mod.MEMORY, 'missing page clearing evidence passed preflight')
        path.write_text(good)
    for key in ('SWAP','NETDEVICES','MODULES','HIBERNATION','MAGIC_SYSRQ','PROC_KCORE','DEBUG_FS'):
        config_file.write_bytes(gzip.compress((config+'CONFIG_'+key+'=y\n').encode()))
        require(seen()==mod.KERNEL,'unsafe boot reached the wallet')
    config_file.write_bytes(gzip.compress(config.replace('CONFIG_INTEL_IOMMU_DEFAULT_ON=y\n','').encode()))
    require(seen()==mod.KERNEL,'unsafe boot reached the wallet')
    config_file.unlink(); require(seen()==mod.KERNEL,'unsafe boot reached the wallet')
    config_file.write_bytes(gzip.compress(config.encode()))
    net=work/'sys/class/net/extra';net.mkdir()
    require(seen()==mod.NETWORK,'unsafe boot reached the wallet');net.rmdir()
    m.write_text(mounts+'7 1 8:1 / /mnt/other ro - vfat /dev/sda1 ro\n')
    require(seen()==mod.STORAGE,'unsafe boot reached the wallet');m.write_text(mounts)
    # The one allowed device mount: the encrypted scratch folder on the RAM disk.
    mapping=work/'sys/dev/block/253:0'
    (mapping/'dm').mkdir(parents=True);(mapping/'slaves/ram0').mkdir(parents=True)
    (mapping/'dm/name').write_text('securemem\n')
    (mapping/'dm/uuid').write_text('CRYPT-PLAIN-securemem\n')
    row='8 1 253:0 / /mnt/secure rw,nosuid,nodev,relatime shared:5 - ext4 /dev/mapper/securemem rw\n'
    m.write_text(mounts+row)
    require(seen() is None,'encrypted scratch folder refused')
    m.write_text(mounts+row+row)
    require(seen() is not None,'stacked scratch mounts passed')
    for old,new in (('253:0 / ', '253:0 /part/ '),('/mnt/secure ','/mnt/other '),(' ext4 ',' vfat '),('/dev/mapper/securemem','/dev/sda1'),
                    ('rw,nosuid,nodev','rw,nodev'),('rw,nosuid,nodev','rw,nosuid'),('253:0','8:1')):
        m.write_text(mounts+row.replace(old,new,1))
        require(seen()==mod.STORAGE,'unexpected scratch mount passed: '+new)
    m.write_text(mounts+row)
    for name,bad in (('dm/name','other\n'),('dm/uuid','CRYPT-LUKS2-0-securemem\n'),('dm/uuid','LVM-x\n'),
                     ('dm/uuid','CRYPT-PLAIN-other\n')):
        good=(mapping/name).read_text();(mapping/name).write_text(bad)
        require(seen()==mod.STORAGE,'unencrypted scratch mapping passed');(mapping/name).write_text(good)
    (mapping/'slaves/sda1').mkdir()
    require(seen()==mod.STORAGE,'scratch mapping on a drive passed');(mapping/'slaves/sda1').rmdir()
    (mapping/'slaves/ram0').rmdir()
    require(seen()==mod.STORAGE,'scratch mapping without the RAM disk passed')
    m.write_text(mounts)
    (work/'proc/swaps').write_text('Filename Type Size Used Priority\n/zram partition 10 0 5\n')
    require(seen()==mod.STORAGE,'unsafe boot reached the wallet');(work/'proc/swaps').unlink()
    require(seen((8388608,8388608))==mod.MEMORY,'unsafe boot reached the wallet')
    require(seen((64 << 20,64 << 20))==mod.MEMORY,'obsolete limit passed')
    marker.unlink()
    require(seen()==mod.MEMORY,'missing strict-memory marker passed')
    marker.symlink_to(binary)
    require(seen()==mod.MEMORY,'symlinked strict-memory marker passed')
    marker.unlink()
    marker.touch()
    binary.write_bytes(b'ordinary helper')
    require(seen()==mod.MEMORY,'unsafe boot reached the wallet')

    if not component:
        raise blocked('booted GUI success and preflight refusal paths are required')
