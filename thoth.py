"""One offline entrance for Thoth. Launch without options for the desktop."""
import argparse
import json
import os
from pathlib import Path
import sqlite3


from session import History


def default_profile():
    if os.name=="nt":
        base=Path(os.environ.get("LOCALAPPDATA",""))
        if not base.is_absolute():
            base=Path.home()/"AppData"/"Local"
    else:
        base=Path(os.environ.get("XDG_DATA_HOME",""))
        if not base.is_absolute():
            base=Path.home()/".local"/"share"
    return base/"Thoth"/"companion"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--core",action="store_true",help="Use a separate exact-math and proof notebook")
    parser.add_argument("--thread", default="Notebook")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--stdio",action="store_true",help="Temporary JSON-lines target and receipt session")
    actions.add_argument("--ask")
    actions.add_argument("--open-lean",type=Path)
    actions.add_argument("--storage",action="store_true")
    actions.add_argument("--turn-limit",type=int)
    actions.add_argument("--remove-thread",metavar="REMOVAL_TOKEN")
    actions.add_argument("--goal",action="store_true",help="Show current goal and evidence")
    actions.add_argument("--history", action="store_true")
    actions.add_argument("--export", type=Path)
    actions.add_argument("--save-proof",type=Path)
    actions.add_argument("--save-digest",type=Path)
    actions.add_argument("--search")
    actions.add_argument("--backup", type=Path)
    args = parser.parse_args()
    if args.stdio:
        if args.profile or args.core:
            parser.error("stdio does not open notebooks")
        from local_stdio import serve
        serve()
        return
    if args.profile is None:
        args.profile=default_profile()
    history = History(args.profile / ("core.sqlite" if args.core else "history.sqlite"),core=args.core)
    if args.open_lean:
        result=history.open_lean(args.thread,args.open_lean)
        result["result"].pop("snapshot")
    elif args.ask is not None:
        result = history.ask(args.thread,args.ask)
    elif args.backup:
        history.read()
        with args.backup.open("xb"):
            pass
        try:
            with history.connect() as db:
                backup = sqlite3.connect(args.backup)
                try:
                    db.backup(backup)
                finally:
                    backup.close()
            restored = History(args.backup).read()
            result = {"backed_up":len(restored)}
        except Exception:
            args.backup.unlink(missing_ok=True)
            raise
    elif args.storage:
        result = history.storage(args.thread)
    elif args.turn_limit is not None:
        result = history.set_limit(args.turn_limit)
    elif args.remove_thread is not None:
        result = history.remove_thread(args.thread,args.remove_thread)
    elif args.goal:
        from workbench import card
        result={"goal_card":card(history.read(args.thread))}
    elif args.history:
        result = history.read(args.thread)
    elif args.save_digest:
        result=history.export_digest(args.thread,args.save_digest)
    elif args.save_proof:
        result = history.export_proof(args.thread,args.save_proof)
    elif args.export:
        result = {"exported":history.export(args.thread,args.export)}
    elif args.search is not None:
        result = [x for x in history.read() if args.search.casefold() in
                  (x["thread"]+" "+x["prompt"]+" "+x["result"]["answer"]).casefold()]
    else:
        from desktop import launch
        launch(history, args.thread)
        return
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
