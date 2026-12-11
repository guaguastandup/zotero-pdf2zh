import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location(
    'package_winexe', Path(__file__).resolve().parents[1] / 'package_winexe.py')
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)

SERVER = Path(__file__).resolve().parents[2] / 'server'


class PackageWinexeTests(unittest.TestCase):
    def make_bundle(self, root):
        bundle = root / 'pdf2zh'
        (bundle / 'runtime').mkdir(parents=True)
        (bundle / 'site-packages').mkdir()
        (bundle / 'pdf2zh.exe').write_bytes(b'fake-exe')
        (bundle / '_pystand_static.int').write_text('print("upstream")\n', encoding='utf-8')
        (bundle / 'runtime' / 'pythonw.exe').write_bytes(b'fake-python')
        return bundle

    def test_build_installs_server_and_creates_second_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = self.make_bundle(root)
            deps = root / 'deps'
            (deps / 'flask').mkdir(parents=True)
            (deps / 'flask' / '__init__.py').write_text('', encoding='utf-8')

            output = root / 'dist' / 'zotero-pdf2zh-winexe.zip'
            result = package.build(root, output=output, dependencies=[deps], server_root=SERVER)

            self.assertEqual(bundle.joinpath('pdf2zh_next.int').read_text(), 'print("upstream")\n')
            self.assertFalse(bundle.joinpath('_pystand_static.int').exists())
            self.assertEqual(bundle.joinpath('zotero_pdf2zh_console.exe').read_bytes(), b'fake-exe')
            launcher = bundle.joinpath('zotero_pdf2zh_console.int').read_text(encoding='utf-8')
            self.assertIn('import zotero_pdf2zh.server', launcher)
            self.assertIn('asyncio.run(zotero_pdf2zh.server.main())', launcher)
            self.assertIn('ZOTERO_PDF2ZH_DATA_DIR', launcher)

            installed = bundle / 'site-packages' / 'zotero_pdf2zh'
            self.assertTrue((installed / 'server.py').is_file())
            self.assertTrue((installed / 'utils' / 'execute.py').is_file())
            self.assertTrue((bundle / 'site-packages' / 'flask' / '__init__.py').is_file())
            subprocess.run(
                ['python', '-m', 'py_compile', str(installed / 'server.py'),
                 str(installed / 'utils' / 'execute.py')], check=True)

            self.assertEqual(result['archive'], str(output))
            with zipfile.ZipFile(output) as archive:
                names = set(archive.namelist())
            self.assertIn('pdf2zh/zotero_pdf2zh_console.exe', names)
            self.assertIn('pdf2zh/zotero_pdf2zh_console.int', names)
            self.assertIn('pdf2zh/pdf2zh_next.int', names)
            self.assertIn('pdf2zh/site-packages/zotero_pdf2zh/server.py', names)
            self.assertIn('pdf2zh/site-packages/zotero_pdf2zh/utils/execute.py', names)

    def test_missing_engine_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                package.build(directory, server_root=SERVER)

    def test_zip_source_is_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = self.make_bundle(root)
            archive_path = root / 'upstream.zip'
            with zipfile.ZipFile(archive_path, 'w') as archive:
                for path in bundle.rglob('*'):
                    if path.is_file():
                        archive.write(path, path.relative_to(root).as_posix())
            result = package.build(archive_path, server_root=SERVER)
            # The builder extracted into a temporary directory, so only assert it
            # recognized the expected PyStand layout and installed the package.
            self.assertTrue(result['package'].endswith('site-packages/zotero_pdf2zh'))


if __name__ == '__main__':
    unittest.main()
