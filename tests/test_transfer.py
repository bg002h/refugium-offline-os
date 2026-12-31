"""Selection and readback without a physical drive."""
import hashlib
import os
from pathlib import Path
import runpy
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(ROOT/'scripts/verify-image.py'))['check_content']
candidates = runpy.run_path(str(ROOT/'image/stick/media_devices.py'))['candidates']


def partition(disk, uuid, number):
    return {'pkname':disk, 'partuuid':uuid, 'type':'part', 'maj:min':f'8:{number}'}


class Transfer(unittest.TestCase):
    def test_two_boot_copies(self):
        rows = [partition('a','boot',1), partition('b','BOOT',2),
                partition('b','other',3), partition('c','transfer',4)]
        found = candidates(rows,'boot',lambda r: ('2-1',17,'0000','0001'))
        self.assertEqual([r['pkname'] for r in found], ['c'])
        rows[0]['pkname'] = None
        self.assertFalse(candidates(rows,'boot',lambda r: ('2-1',17,'0000','0001')))

    def test_removal(self):
        def hardware(row):
            if row['pkname']=='b':
                raise FileNotFoundError
            return ('2-1',17,'0000','0001')
        rows=[partition('a','boot',1),partition('b','gone',2),partition('c','ok',3)]
        self.assertEqual([r['pkname'] for r in candidates(rows,'boot',hardware)],['c'])

    def test_regular_file(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            path=Path(d)/'image'
            path.write_bytes(b'abc')
            self.assertFalse(check(path,3,hashlib.sha256(b'abc').hexdigest(),True))

    def test_direct_read(self):
        data=b'x'*(1024*1024)+b'abc'
        digest=hashlib.sha256(data).hexdigest()
        with patch('os.open',return_value=99) as opened, patch('os.close') as closed, \
             patch('os.fstat',return_value=SimpleNamespace(st_mode=stat.S_IFBLK)), \
             patch('os.readv') as read:
            def chunk(fd, buffers):
                self.assertEqual(fd,99)
                buf,=buffers
                block=next(chunks)
                buf[:len(block)]=block
                return len(block)
            read.side_effect=chunk
            for last,ok in [(b'abc more',True),(b'ab',False),(b'abd',False)]:
                chunks=iter([data[:-3],last])
                self.assertEqual(check(Path('fake'),len(data),digest,True),ok)
                self.assertTrue(opened.call_args.args[1] & os.O_DIRECT)
                closed.assert_called_with(99)


if __name__=='__main__':
    unittest.main()
