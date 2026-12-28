"""Native Windows file drops for the Tk top-level window."""
import ctypes as c
from ctypes import wintypes as w
import sys
import weakref

DROP=0x233
DESTROY=0x82
hooks={}


def install(root,open_file):
    if sys.platform!="win32":
        return None
    root.update_idletasks()
    hwnd=int(root.tk.call("wm","frame",root._w),0)
    shell=c.WinDLL("shell32")
    common=c.WinDLL("comctl32")
    size=c.c_size_t
    proc=c.WINFUNCTYPE(c.c_ssize_t,w.HWND,w.UINT,size,c.c_ssize_t,size,size)
    common.DefSubclassProc.argtypes=[w.HWND,w.UINT,size,c.c_ssize_t]
    common.DefSubclassProc.restype=c.c_ssize_t
    common.SetWindowSubclass.argtypes=[w.HWND,proc,size,size]
    common.RemoveWindowSubclass.argtypes=[w.HWND,proc,size]
    shell.DragAcceptFiles.argtypes=[w.HWND,w.BOOL]
    shell.DragQueryFileW.argtypes=[w.HANDLE,w.UINT,w.LPWSTR,w.UINT]
    shell.DragFinish.argtypes=[w.HANDLE]

    target=weakref.WeakMethod(open_file)
    widget=weakref.ref(root)

    @proc
    def callback(window,msg,wp,lp,ident,ref):
        if msg==DROP:
            try:
                receiver=target()
                tkroot=widget()
                if receiver is None or tkroot is None:
                    return 0
                count=shell.DragQueryFileW(wp,0xffffffff,None,0)
                if count==1:
                    buf=c.create_unicode_buffer(shell.DragQueryFileW(wp,0,None,0)+1)
                    if shell.DragQueryFileW(wp,0,buf,len(buf)):
                        tkroot.after_idle(receiver,buf.value)
                else:
                    tkroot.after_idle(receiver,"")
            finally:
                shell.DragFinish(wp)
            return 0
        if msg==DESTROY:
            current=hooks.pop(window,None)
            if current is not None:
                common.RemoveWindowSubclass(window,current,ident)
        return common.DefSubclassProc(window,msg,wp,lp)

    if not common.SetWindowSubclass(hwnd,callback,1,0):
        return None
    hooks[hwnd]=callback
    shell.DragAcceptFiles(hwnd,True)
    return hwnd
