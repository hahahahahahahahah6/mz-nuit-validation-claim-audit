import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from mz_nuit_validation_claim_audit.audit import NEGATIVE_ID, POSITIVE_ID, audit_path, main

ROOT = Path(__file__).resolve().parents[1]

def write(root, name, text):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')

class AuditTests(unittest.TestCase):
    def test_self_audit(self):
        self.assertEqual(audit_path(ROOT)[0], [])

    def test_subjects_and_fences(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'README.md', 'Validates NUIT.\nValidates tax number.\nValidates Mozambique NUIT.\nMozambican NUIT validation is supported.\nValidates mz.nuit numbers.\n```\nValidates Mozambique NUIT\n```\n')
            findings, _ = audit_path(tmp)
            self.assertEqual([f['line'] for f in findings], [3, 4, 5])
            self.assertTrue(all(f['id'] == POSITIVE_ID for f in findings))

    def test_evidence_calls_and_severity(self):
        examples = ['from stdnum.mz import nuit\nnuit.validate("x")', 'import stdnum.mz.nuit as v\nv.is_valid("x")', 'from stdnum.mz.nuit import validate as check\ncheck("x")', 'from stdnum import mz as m\nm.nuit.validate("x")', 'import stdnum.mz.nuit\nstdnum.mz.nuit.is_valid("x")']
        for source in examples:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                write(tmp, 'README.md', 'No Mozambican NUIT validation is provided.\n')
                write(tmp, 'tests/test_x.py', source)
                findings, _ = audit_path(tmp)
                self.assertEqual([(f['id'], f['severity']) for f in findings], [(NEGATIVE_ID, 'medium')])
                write(tmp, 'app.py', source)
                self.assertEqual(audit_path(tmp)[0][0]['severity'], 'high')

    def test_non_evidence(self):
        sources = ['from stdnum.mz.nuit import validate', 'from stdnum.mz import nuit\nnuit.compact("x")\nnuit.calc_check_digit("x")\nnuit.format("x")', 'def validate_mz_nuit(x): return True']
        sources += [f'from stdnum.{module} import validate\nvalidate("x")' for module in ('mt.vat', 'mk.edb', 'luhn', 'vatin')]
        for source in sources:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                write(tmp, 'README.md', 'Validates Mozambique NUIT numbers.\n')
                write(tmp, 'app.py', source)
                self.assertEqual([f['id'] for f in audit_path(tmp)[0]], [POSITIVE_ID])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'README.md', 'Mozambican NUIT validation is supported.\n')
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(['audit', tmp, '--json', '--verbose']), 1)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload['findings'][0]['id'], POSITIVE_ID)
            self.assertIn('scanned', payload)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(['audit', tmp, '--ignore', POSITIVE_ID]), 0)
                with self.assertRaises(SystemExit) as ctx:
                    main(['--version'])
                self.assertEqual(ctx.exception.code, 0)
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(['audit', str(Path(tmp) / 'missing')]), 2)
                self.assertEqual(main([]), 2)

class StdnumFactsTests(unittest.TestCase):
    def test_live_facts(self):
        try:
            from stdnum.mz import nuit
            from stdnum.exceptions import InvalidChecksum, InvalidFormat, InvalidLength
        except ImportError:
            self.skipTest('python-stdnum not installed')
        for name in ('compact', 'calc_check_digit', 'validate', 'is_valid', 'format'):
            self.assertTrue(hasattr(nuit, name), name)
        for name in ('checksum', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert', 'to_vat'):
            self.assertFalse(hasattr(nuit, name), name)
        self.assertEqual(nuit.validate('400339910'), '400339910')
        self.assertEqual(nuit.validate('400 005 834'), '400005834')
        self.assertTrue(nuit.is_valid('000000000'))
        self.assertFalse(nuit.is_valid('400339911'))
        self.assertEqual(nuit.compact(' ４００-００５.８３４ '), '400005834')
        for value in ('400_005834', '400\t005834', 'MZ400005834', 'abc'):
            self.assertEqual(nuit.compact(value), value)
        for value, expected in [('400339911', '400 339 911'), ('abc', 'abc  abc'), ('', '  '), ('1234', '123  234')]:
            self.assertEqual(nuit.format(value), expected)
        for value, expected in [('', '0'), ('40033991', '0'), ('400339919', '0')]:
            self.assertEqual(nuit.calc_check_digit(value), expected)
        with self.assertRaises(ValueError):
            nuit.calc_check_digit('x')
        for value in ('', 'abc', '400_005834', '400\t005834', 'MZ400005834'):
            with self.subTest(value=value), self.assertRaises(InvalidLength):
                nuit.validate(value)
        with self.assertRaises(InvalidFormat):
            nuit.validate('40033991x')
        with self.assertRaises(InvalidChecksum):
            nuit.validate('400339911')
        weights = (8, 9, 4, 5, 6, 7, 8, 9)
        self.assertEqual('01234567891'[sum(int(d)*w for d, w in zip('40033991', weights)) % 11], '0')

if __name__ == '__main__':
    unittest.main()
