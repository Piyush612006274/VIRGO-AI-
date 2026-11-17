"""Windows Recycle Bin only. No permanent-delete fallback."""
import os
from pathlib import Path


def entries():
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitialize()
    try:
        return [{"trash_id": item.Path, "original_path": str(Path(item.ExtendedProperty('System.Recycle.DeletedFrom')) / item.ExtendedProperty("System.FileName"))}
                for item in Dispatch('Shell.Application').NameSpace(10).Items()]
    finally:
        pythoncom.CoUninitialize()


def recycle(path):
    import pythoncom
    from win32com.shell import shell, shellcon
    from win32com.server.exception import COMException
    from send2trash.win.IFileOperationProgressSink import FileOperationProgressSink
    class RecycleOnlySink(FileOperationProgressSink):
        def PreDeleteItem(self, flags, item):
            if not flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE:
                raise COMException(desc='Permanent deletion is forbidden', scode=-2147467259)
            return 0
    if os.name != 'nt' or not path.exists() or path == Path(path.anchor):
        raise ValueError('Existing non-root Windows path required')
    pythoncom.CoInitialize()
    try:
        op = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_ALL, shell.IID_IFileOperation)
        op.SetOperationFlags(0x20000000 | 0x80000 | 0x100000 | 0x400 | 0x4 | 0x10)
        sink = RecycleOnlySink()
        op.DeleteItem(shell.SHCreateItemFromParsingName(str(path), None, shell.IID_IShellItem),
                      pythoncom.WrapObject(sink, shell.IID_IFileOperationProgressSink))
        result = op.PerformOperations()
        if result or op.GetAnyOperationsAborted() or path.exists():
            raise OSError('Recycle failed; permanent deletion will not be attempted')
        matches = [item for item in entries() if item['original_path'].casefold() == str(path).casefold()]
        return {"ok": True, "recycle_bin": "Windows", "verified": bool(matches),
                "original_path": str(path), "entries": matches}
    finally:
        pythoncom.CoUninitialize()


def restore(token):
    import pythoncom
    from win32com.shell import shell
    match = next((item for item in entries() if item['trash_id'] == token), None)
    if not match:
        raise ValueError('Recycle Bin item not found')
    destination = Path(match['original_path'])
    if destination.exists() or not destination.parent.is_dir():
        raise ValueError('Restore requires an unoccupied path and existing parent')
    pythoncom.CoInitialize()
    try:
        op = pythoncom.CoCreateInstance(shell.CLSID_FileOperation, None, pythoncom.CLSCTX_ALL, shell.IID_IFileOperation)
        op.SetOperationFlags(0x100000 | 0x400 | 0x4)
        item = shell.SHCreateItemFromParsingName(token, None, shell.IID_IShellItem)
        folder = shell.SHCreateItemFromParsingName(str(destination.parent), None, shell.IID_IShellItem)
        op.MoveItem(item, folder, destination.name, None)
        result = op.PerformOperations()
        if result or op.GetAnyOperationsAborted() or not destination.exists():
            raise OSError('Restore did not complete')
        return {"ok": True, "path": str(destination), "verified": True}
    finally:
        pythoncom.CoUninitialize()
