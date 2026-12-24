"""Reject network access from Python replay processes."""
import sys

def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                 "socket.sendto", "socket.sendmsg", "urllib.Request"}:
        raise RuntimeError("Network access disabled during the replay: " + event)

sys.addaudithook(offline)
sys.replay_offline = True
