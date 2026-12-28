"""Tk desktop over the same request and evidence store as the CLI."""
from pathlib import Path
from queue import Queue, Empty
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import json
from uuid import uuid4
from session import Cancelled
import workbench

INK, JADE, PAPER, DARK = "#152e35", "#006a62", "#f5f7f4", "#142e36"


def button(parent, label, fn, bg=JADE, fg="white"):
    return tk.Button(parent, text=label, command=fn, font=("Segoe UI",10,"bold"),
                     bg=bg, fg=fg, activebackground="#9ddacd", activeforeground=INK,
                     relief="flat", bd=0, cursor="hand2", padx=10, pady=8)


class Desk:
    def __init__(self, root, store, thread):
        self.root, self.store, self.thread = root, store, thread
        self.busy = self.closing = False
        root.title("Thoth   /   Math notebook   ·   Development")
        root.geometry("1020x710")
        root.minsize(780,530)
        root.configure(bg=PAPER)
        root.protocol("WM_DELETE_WINDOW",self.close)
        side = tk.Frame(root,bg=DARK)
        side.pack(side="left",fill="y")
        tk.Label(side,text="Thoth",font=("Georgia",25,"bold"),bg=DARK,fg="white").pack(anchor="w",padx=17,pady=(22,0))
        tk.Label(side,text="CSC-001    /    OFFLINE",font=("Segoe UI",9,"bold"),
                 bg=DARK,fg="#9edacf").pack(anchor="w",padx=19,pady=(0,18))
        button(side,"+   New conversation",self.new).pack(fill="x",padx=14)
        tk.Label(side,text="SEARCH HISTORY",bg=DARK,fg="#bfcece",font=("Segoe UI",9)).pack(anchor="w",padx=14,pady=(22,4))
        self.search = tk.Entry(side,font=("Segoe UI",11),width=20,relief="flat")
        self.search.pack(fill="x",padx=14,ipady=6)
        self.search.bind("<KeyRelease>",lambda e:self.list_threads())
        self.items = tk.Listbox(side,bg=DARK,fg="white",selectbackground=JADE,bd=0,
                                highlightthickness=0,font=("Segoe UI",12),activestyle="none",width=21)
        self.items.pack(fill="both",expand=True,padx=14,pady=12)
        self.items.bind("<<ListboxSelect>>",self.select)
        self.history_button = tk.Menubutton(side,text="History & evidence ▾",bg="#244650",fg="white",
                                           font=("Segoe UI",10,"bold"),pady=8,cursor="hand2")
        self.history_menu = tk.Menu(self.history_button,tearoff=False)
        self.history_button.configure(menu=self.history_menu)
        self.history_menu.add_command(label="Goal and scope",command=self.goal)
        self.history_menu.add_command(label="Inspect evidence",command=self.inspect)
        self.history_menu.add_command(label="Storage and turn limit",command=self.storage)
        self.history_menu.add_command(label="Remove this conversation…",command=self.remove_thread)
        if not store.core:
            self.history_menu.add_command(label="Reusable lemmas",command=self.lemma_panel)
            self.history_menu.add_command(label="Teach and compare",command=self.teach_compare)
            self.history_menu.add_command(label="Typed concepts and lessons",command=lambda:self.ask_review("concepts"))
            self.history_menu.add_command(label="Save Lean digest",command=self.save_digest)
            self.history_menu.add_command(label="Local token usage",command=lambda: self.ask_review("token usage"))
            self.history_menu.add_command(label="Teach numeric and symbolic links",command=lambda: self.ask_review("link help"))
        self.history_button.pack(fill="x",padx=14,pady=6)
        button(side,"Save proof",self.save_proof,"#244650").pack(fill="x",padx=14,pady=(0,6))
        button(side,"Export JSON",self.export,"#244650").pack(fill="x",padx=14,pady=(0,14))
        body = tk.Frame(root,bg=PAPER)
        body.pack(fill="both",expand=True,padx=20,pady=15)
        self.title=tk.Label(body,font=("Segoe UI",16,"bold"),bg=PAPER,fg=INK,anchor="w")
        self.title.pack(fill="x",pady=(0,8))
        self.note=tk.StringVar(value="Private notebook  ·  Type lessons to inspect or withdraw examples")
        tk.Label(body,textvariable=self.note,bg=PAPER,fg=JADE,anchor="w",font=("Segoe UI",10)).pack(side="bottom",fill="x")
        bar=tk.Frame(body,bg="white")
        bar.pack(side="bottom",fill="x",pady=8)
        button(bar,"Open text",self.load,"#d8ede7",INK).pack(side="left")
        if not store.core:
            button(bar,"Open Lean file",self.open_lean,"#d8ede7",INK).pack(side="left",padx=4)
        button(bar,"Goal",self.goal,"#d8ede7",INK).pack(side="left",padx=2)
        if not store.core:
            button(bar,"Matrix",self.matrix,"#d8ede7",INK).pack(side="left")
        self.send=button(bar,"Ask  →",self.submit)
        self.send.pack(side="right")
        self.entry=tk.Entry(bar,font=("Segoe UI",12),bd=0,fg=INK)
        self.entry.pack(fill="x",expand=True,padx=10,ipady=9)
        self.entry.bind("<Return>",lambda e:self.submit() if not self.busy else None)
        samples=tk.Frame(body,bg=PAPER)
        samples.pack(side="bottom",fill="x",pady=(10,0))
        if store.core:
            root.title("Thoth   /   Core math and proofs")
            self.note.set("Core mode  ·  Separate history  ·  Learning disabled")
        buttons=("Calculate 2+3","Prove A -> A","Check in Lean","Why?") if store.core else (
            "Assumptions","Check in Lean","Lessons","Why?")
        for text in buttons:
            button(samples,text,lambda q=text:self.fill(q),"#d8ede7",INK).pack(side="left",padx=(0,5))
        scrollbar=ttk.Scrollbar(body)
        scrollbar.pack(side="right",fill="y")
        self.chat=tk.Text(body,wrap="word",bg="white",fg=INK,relief="flat",height=6,width=25,
                          padx=18,pady=14,font=("Segoe UI",12),yscrollcommand=scrollbar.set)
        self.chat.pack(fill="both",expand=True)
        scrollbar.configure(command=self.chat.yview)
        self.chat.tag_configure("who",foreground=JADE,font=("Segoe UI",10,"bold"),spacing1=12,spacing3=4)
        self.chat.tag_configure("label",foreground="#526c73",font=("Segoe UI",10),spacing1=3,spacing3=10)
        self.refresh()
        self.entry.focus_set()
        if not store.core:
            import lean_drop
            try:
                self.drop_hwnd=lean_drop.install(root,self.open_lean)
            except (OSError,AttributeError,ValueError,tk.TclError):
                self.drop_hwnd=None
            if self.drop_hwnd:
                self.note.set("Drop one .lean file here to save a local copy without running it.")

    def list_threads(self):
        term=self.search.get().casefold()
        self.items.delete(0,"end")
        found={self.thread:None} if not term else {}
        for row in reversed(self.store.read()):
            if term in (row["thread"]+" "+row["prompt"]+" "+row["result"]["answer"]).casefold():
                found[row["thread"]]=None
        for name in found:
            self.items.insert("end",name)

    def select(self,event):
        if not self.busy and self.items.curselection():
            self.thread=self.items.get(self.items.curselection()[0])
            self.refresh()

    def new(self):
        if self.busy:
            return
        name=simpledialog.askstring("New conversation","Conversation name",parent=self.root)
        if name and name.strip() and len(name)<=80:
            self.thread=name.strip()
            self.search.delete(0,"end")
            self.refresh()

    def refresh(self):
        self.list_threads()
        self.title.configure(text=self.thread)
        self.chat.configure(state="normal")
        self.chat.delete("1.0","end")
        rows=self.store.read(self.thread)
        if not rows and self.store.core:
            self.chat.insert("end","Core mode. Try calculate 2+3, solve 3x + 1 = 10 or prove A -> A.")
        elif not rows:
            self.chat.insert("end","THOTH   /   MATH NOTEBOOK\n","who")
            self.chat.insert("end","Try calculate (3/4)^2 or solve 3x + 1 = 10.\n\nFor an exact system, ask matrix 1 2 | 3; 2 4 | 6 target 1 2.\n\nWith Lean installed, try prove (A and B) -> A. Open History & evidence to teach a lemma or compare proof strategies.\n\n")
            self.chat.insert("end","Choose an example below and press Ask. History saves locally.","label")
        revisions=workbench.links.ledger(rows)[2]
        from linear_exact import superseded
        expired=superseded(rows)
        expired.update(row["result"]["episode"]["parent"] for row in rows if "episode" in row["result"])
        for row in rows:
            r=row["result"]
            self.chat.insert("end","YOU\n","who")
            self.chat.insert("end",row["prompt"]+"\n")
            self.chat.insert("end","THOTH\n","who")
            if row['id'] in expired or workbench.historical(r,revisions):
                self.chat.insert("end","HISTORICAL   /   Newer state available.\n","label")
            self.chat.insert("end",r["answer"]+"\n")
            self.chat.insert("end",f'#{row["id"]}   ·   {r["origin"]}   ·   {r["status"]}\n',"label")
        self.chat.configure(state="disabled")
        self.chat.see("end" if rows else "1.0")

    def lemma_panel(self):
        if self.busy or self.closing:
            return
        panel=tk.Toplevel(self.root)
        panel.title("Reusable lemmas")
        panel.configure(bg=PAPER)
        tk.Label(panel,text="Reuse a checked proof",font=("Segoe UI",16,"bold"),bg=PAPER,fg=INK).pack(pady=10)
        tk.Label(panel,text="Edit the example in chat and send. Review the checked theorem.\nUse actual turn IDs when approving material for local use.",
                 bg=PAPER,fg=INK).pack(padx=18,pady=6)
        def choose(prompt):
            panel.destroy()
            self.fill(prompt)
        for title,prompt in [
            ("Teach multiplication","teach lemma nat a*b=b*a"),
            ("Teach implication","teach lemma logic A -> B -> ((A & B) -> C) -> C"),
            ("Review lemmas","lemma book"),
            ("Approve examples","approve lemmas #1,#2"),
            ("Apply inside a product","use lemmas nat f*((a+b)*c)=f*(c*(a+b))"),
            ("Apply among distractors","use lemmas logic A -> B -> (C -> D) -> (D -> C) -> (E -> F) -> (F -> E) -> ((A & B) -> H) -> (C -> E) -> (E -> C) -> (F -> D) -> (D -> F) -> H"),
            ("Try extended search","extend proof nat (a+b)*c=c*a+c*b"),
            ("Withdraw a lemma","withdraw lemma #1")]:
            button(panel,title,lambda p=prompt:choose(p)).pack(fill="x",padx=20,pady=3)

    def teach_compare(self):
        if self.busy or self.closing:
            return
        panel=tk.Toplevel(self.root)
        panel.title("Teach and compare")
        panel.configure(bg=PAPER)
        tk.Label(panel,text="Proof lessons",font=("Segoe UI",16,"bold"),bg=PAPER,fg=INK).pack(pady=10)
        tk.Label(panel,text="Choose a prompt, edit it in the chat and send.\nApproval confirms local training rights. Use your own turn numbers.",
                 bg=PAPER,fg=INK).pack(padx=18,pady=6)
        def choose(prompt):
            panel.destroy()
            self.fill(prompt)
        for title,prompt in [
            ("Teach logic","teach proof logic (A | B) -> (C | D) -> (A -> E) -> (B -> E) -> E"),
            ("Teach arithmetic","teach proof nat a*((b+c)+d) = a*b+(a*c+a*d)"),
            ("Review lessons and checkpoints","proof lessons"),
            ("Approve selected lessons","approve proofs #1,#2"),
            ("Train an inactive candidate","train proofs"),
            ("Activate checkpoint","activate proofs #4"),
            ("Compare logic","Given A or B, A implies C, B implies C, prove C"),
            ("Compare arithmetic","For natural numbers, prove a*(b+(c+0)) = a*b+a*c"),
            ("Compare open Lean theorem","compare proof lean NAME"),
            ("Withdraw lesson","withdraw proof #1"),
            ("Return to fixed search","activate proofs off")]:
            button(panel,title,lambda p=prompt:choose(p)).pack(fill="x",padx=20,pady=2)

    def fill(self,text):
        if not self.busy:
            self.entry.delete(0,"end")
            self.entry.insert(0,text)
            self.entry.focus_set()

    def open_lean(self,path=None):
        if self.busy or self.closing or self.store.core:
            return
        if path is None:
            path=filedialog.askopenfilename(filetypes=[("Lean source","*.lean")])
            if not path:
                return
        if Path(path).suffix.lower()!=".lean":
            self.note.set("Drop one .lean file.")
            return
        self.submit(path)

    def submit(self,path=None):
        if self.busy:
            self.stop.set()
            self.note.set("Cancelling…")
            return
        text=self.entry.get().strip()
        if not text and not path:
            return
        self.busy=True
        self.stop=threading.Event()
        self.queue=Queue()
        self.entry.configure(state="disabled")
        self.send.configure(text="Cancel")
        self.note.set("Checking locally…")
        def work():
            try:
                self.queue.put(self.store.open_lean(self.thread,path,self.stop) if path else self.store.ask(self.thread,text,self.stop))
            except Exception as e:
                self.queue.put(e)
        threading.Thread(target=work).start()
        self.root.after(50,self.finish)

    def finish(self):
        try:
            result=self.queue.get_nowait()
        except Empty:
            self.root.after(50,self.finish)
            return
        self.busy=False
        if self.closing:
            self.root.destroy()
            return
        self.entry.configure(state="normal")
        self.send.configure(text="Ask  →")
        if isinstance(result,Exception):
            self.note.set("Cancelled. No answer saved." if isinstance(result,Cancelled) else str(result))
        else:
            self.note.set("Saved locally  ·  Inspect evidence for details")
            if not isinstance(result["result"].get("snapshot"),str):
                self.fill("")
            self.refresh()

    def close(self):
        if self.busy:
            self.closing=True
            self.stop.set()
        else:
            self.root.destroy()

    def load(self):
        if self.busy:
            return
        path=filedialog.askopenfilename(filetypes=[("Text question","*.txt")])
        if path:
            try:
                with Path(path).open("rb") as f:
                    raw=f.read(2052)
                if len(raw)>2051 or b"\x00" in raw:
                    raise ValueError("Use a short UTF-8 text file.")
                text=raw.decode("utf-8-sig").strip()
                if not 0<len(text)<=512 or len(text.splitlines())!=1:
                    raise ValueError("Select one plain-text question, up to 512 characters.")
                if text.strip().lower().startswith(("teach ", "withdraw ", "assume ", "retract ", "yes")):
                    if not messagebox.askyesno("Review lesson command",
                            f"{text}\n\nLoad this command for review? Press Ask to apply it to this notebook."):
                        return
                self.fill(text)
            except (OSError,ValueError) as exc:
                messagebox.showerror("Cannot read question",str(exc))

    def storage(self):
        if self.busy:
            return
        try:
            s=self.store.storage(self.thread)
            size=(f"{s['turns']:,} saved turns across this profile, {s['thread_turns']:,} here.\n"
                  f"{s['body_bytes']:,} of {s['byte_limit']:,} bytes of saved content.\n"
                  f"Database file uses {s['database_bytes']:,} bytes.\n\n"
                  "Profile turn limit (1 to 10,000). Older turns are never evicted.")
            count=simpledialog.askinteger("Notebook storage",size,parent=self.root,
                                          initialvalue=s["turn_limit"],minvalue=1,maxvalue=10000)
            if count is not None:
                self.store.set_limit(count)
                self.note.set(f"Profile limit set to {count:,} turns")
        except (ValueError,OSError) as exc:
            messagebox.showerror("Storage unavailable",str(exc))

    def remove_thread(self):
        if self.busy:
            return
        thread=self.thread
        try:
            s=self.store.storage(thread)
            if not s["thread_turns"]:
                self.note.set("This conversation is empty.")
                return
            prompt=(f"Remove all {s['thread_turns']} turns from “{thread}”, including lessons and evidence?\n\n"
                    "This cannot be undone here. Cancel to export first. Existing exports are kept.")
            if messagebox.askyesno("Remove conversation",prompt,default="no",parent=self.root):
                self.store.remove_thread(thread,s["removal_token"])
                self.refresh()
                self.note.set("Conversation removed. No saved context remains in this thread.")
        except (ValueError,OSError) as exc:
            messagebox.showerror("Removal stopped",str(exc))

    def matrix(self):
        if self.busy or self.entry.get().strip():
            self.note.set("Send or clear your draft before opening the matrix editor.")
            return
        w=tk.Toplevel(self.root)
        w.title("Solve rational equations")
        w.configure(bg=PAPER)
        tk.Label(w,text="One equation per line. Put | before the right side.",
                 bg=PAPER,fg=INK,font=("Segoe UI",12)).pack(padx=18,pady=10)
        tk.Label(w,text="Example   1  2 | 5     means    x1 + 2x2 = 5",bg=PAPER,fg=JADE).pack()
        box=tk.Text(w,width=46,height=8,font=("Consolas",13),wrap="none")
        box.pack(fill="both",expand=True,padx=18,pady=10)
        box.focus_set()
        tk.Label(w,text="Optional target weights, in column order",bg=PAPER,fg=INK).pack()
        weights=tk.Entry(w,font=("Consolas",13))
        weights.pack(fill="x",padx=18,pady=6)
        compact=tk.BooleanVar(value=False)
        tk.Checkbutton(w,text="Target only · show witnesses",variable=compact,bg=PAPER).pack()
        def solve():
            if self.busy or self.entry.get().strip():
                return
            body="; ".join(s.strip() for s in box.get("1.0","end").splitlines() if s.strip())
            target=weights.get().strip()
            self.fill(("target matrix " if compact.get() else "solve matrix ")+body+(" target "+target if target else ""))
            w.destroy()
            self.submit()
        button(w,"Solve exactly",solve).pack(pady=12)
        w.bind("<Control-Return>",lambda event:solve())
        w.bind("<Escape>",lambda event:w.destroy())
        return box,weights,solve

    def goal(self):
        window=tk.Toplevel(self.root)
        window.title("Goal and scope · saved turn snapshot")
        box=tk.Text(window,wrap="word",font=("Segoe UI",11),bg=PAPER,fg=INK,
                    padx=20,pady=18,width=74,height=21)
        box.pack(fill="both",expand=True)
        box.insert("end",workbench.card(self.store.read(self.thread)))
        box.configure(state="disabled")
        return box

    def inspect(self):
        window=tk.Toplevel(self.root)
        window.title("Evidence · "+self.thread)
        box=tk.Text(window,wrap="word",font=("Consolas",11),padx=12,pady=12)
        box.pack(fill="both",expand=True)
        box.insert("end",json.dumps(self.store.read(self.thread)[::-1],indent=2,ensure_ascii=False))
        box.configure(state="disabled")

    def ask_review(self,command):
        if self.busy:
            return
        if self.entry.get().strip():
            self.note.set("Send or clear your draft before starting a review.")
            return
        self.fill(command)
        self.submit()

    def save_digest(self):
        if self.busy:
            return
        path=filedialog.asksaveasfilename(defaultextension=".md",filetypes=[("Markdown","*.md"),("JSON","*.json")])
        if path:
            try:
                saved=self.store.export_digest(self.thread,path)
                self.note.set(f"Saved source digest for turn #{saved['turn']}")
            except (ValueError,OSError) as exc:
                messagebox.showerror("Could not export digest",str(exc))

    def save_proof(self):
        if self.busy:
            return
        path=filedialog.asksaveasfilename(defaultextension=".lean",initialfile="Thoth-"+uuid4().hex[:6]+".lean")
        if path:
            try:
                saved=self.store.export_proof(self.thread,path)
                self.note.set(f"Saved exact Lean source for turn #{saved['turn']}")
            except (ValueError,OSError) as exc:
                messagebox.showerror("Could not export proof",str(exc))

    def export(self):
        path=filedialog.asksaveasfilename(defaultextension=".json",initialfile="Thoth-"+uuid4().hex[:6]+".json")
        if path:
            try:
                count=self.store.export(self.thread,path)
                self.note.set(f"Exported {count} turns")
            except OSError as e:
                messagebox.showerror("Choose a new file",str(e))


def launch(store, thread):
    root=tk.Tk()
    Desk(root,store,thread)
    root.mainloop()
