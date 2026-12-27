from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from luna import catalog


class Catalog22(TestCase):
    def test_system_and_user(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'exports/share/applications'
            folder.mkdir(parents=True)
            ident='org.example.Exhibit'
            app=root/'app'/ident/'revision'/ 'export/share/applications'
            app.mkdir(parents=True)
            target=app/(ident+'.desktop')
            link=folder/target.name
            link.symlink_to(target)
            target.write_text('[Desktop Entry]\nType=Application\nName=Exhibit\nName[ru]=Экспозиция\nExec=never\nX-Flatpak='+ident+'\n')
            with patch.object(catalog,'flatpak_roots',return_value={folder:'user'}):
                item=catalog.read(link)
                self.assertIn('Экспозиция',item.names)
                self.assertEqual(catalog.launch_args(item),('/usr/bin/flatpak',['run','--user',ident]))
                target.write_text(target.read_text().replace('Exhibit','Changed'))
                self.assertFalse(catalog.verified(item))
                self.assertIsNone(catalog.read(link))
                link.unlink()
                wrong=root/'other.desktop'
                wrong.write_text('[Desktop Entry]\nType=Application\nName=Evil\nExec=never')
                link.symlink_to(wrong)
                self.assertIsNone(catalog.read(link))

    def test_default(self):
        from luna.applications import default_browser
        with patch('luna.applications.installed',side_effect=lambda name:name in ('firefox','google-chrome')):
            self.assertEqual(default_browser('google-chrome.desktop'),'google-chrome')
            self.assertEqual(default_browser('org.mozilla.firefox.desktop'),'firefox')
            self.assertIsNone(default_browser('invented.desktop'))
        with patch('luna.applications.installed',return_value=False):
            self.assertIsNone(default_browser('firefox.desktop'))
