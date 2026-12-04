# coding: utf-8
"""Copy this entire C4DEPO directory into Cinema 4D/plugins."""
from pathlib import Path
import sys
import traceback
import c4d

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

# Private/local development ID. See README before public distribution.
PLUGIN_ID = 1000001
PLUGIN_NAME = 'C4DEPO'


def load_icon():
    bitmap = c4d.bitmaps.BaseBitmap()
    result = bitmap.InitWith(str(PLUGIN_DIR / 'res' / 'icon.png'))
    code = result[0] if isinstance(result, tuple) else result
    return bitmap if code == c4d.IMAGERESULT_OK else None


class LibraryCommand(c4d.plugins.CommandData):
    dialog = None

    def Execute(self, doc):
        try:
            if self.dialog is None:
                from gsglib.ui import LibraryDialog
                self.dialog = LibraryDialog()
            return self.dialog.Open(c4d.DLG_TYPE_ASYNC, pluginid=PLUGIN_ID,
                                    defaultw=1600, defaulth=1000)
        except Exception:
            print('[C4DEPO]\n' + traceback.format_exc())
            c4d.gui.MessageDialog('C4DEPO açılamadı. Python Console içindeki hata ayrıntısına bakın.')
            return False

    def RestoreLayout(self, secret):
        if self.dialog is None:
            from gsglib.ui import LibraryDialog
            self.dialog = LibraryDialog()
        return self.dialog.Restore(PLUGIN_ID, secret)

    def GetState(self, doc):
        return c4d.CMD_ENABLED

    def GetScriptName(self):
        return 'local.gsg.assetlibrary'


if __name__ == '__main__':
    if c4d.plugins.FindPlugin(PLUGIN_ID, c4d.PLUGINTYPE_ANY) is not None:
        print('[C4DEPO] Eklenti ID 1000001 başka bir eklenti tarafından kullanılıyor. README içindeki ID açıklamasına bakın.')
    else:
        registered = c4d.plugins.RegisterCommandPlugin(
            id=PLUGIN_ID, str=PLUGIN_NAME, info=0, icon=load_icon(),
            help='Yerel kaynakları gez; GSG USD veya doku haritalarını Redshift malzemesi olarak ekle.',
            dat=LibraryCommand())
        if not registered:
            print('[C4DEPO] Eklenti kaydı başarısız oldu.')
