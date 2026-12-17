"""Run both venue listeners and stop the field listener when the console exits."""
import os
import signal
import subprocess
import sys


def main():
    if sys.argv[1]=="8474": os.environ.setdefault("AE_TEAM_PORT","8477")
    processes=[]
    def stop(signum=None,frame=None):
        for process in processes:
            if process.poll() is None: process.terminate()
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    server=[sys.executable,"-m","uvicorn","asgi:application","--timeout-graceful-shutdown","5"]
    try:
        publisher=subprocess.Popen([sys.executable,"manage.py","publish_scores"])
        processes.append(publisher)
        processes.append(subprocess.Popen([sys.executable, "manage.py", "publish_entries"]))
        if not os.getenv("AE_LAN_HOST"):
            field=subprocess.Popen([*server,"--host","0.0.0.0","--port",os.getenv("AE_TEAM_PORT","8476"),
                                    "--no-access-log","--no-proxy-headers"],
                                   env={**os.environ,"DJANGO_SETTINGS_MODULE":"team_settings"})
            processes.append(field)
        console=subprocess.Popen([*server,"--host","127.0.0.1","--port",sys.argv[1]])
        processes.append(console)
        return console.wait()
    finally:
        stop()
        for process in processes: process.wait()


if __name__=="__main__": sys.exit(main())
