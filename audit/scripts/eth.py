import sys, json, urllib.request, urllib.parse
from eth_hash.auto import keccak
KEY="R6PYYNEX4CNFAXX4YX3K8W4NXSBGGG4QGJ"
EV2="https://api.etherscan.io/v2/api"

def sel(sig): return keccak(sig.encode())[:4].hex()
def call(to, sig, args_hex="", chainid=1):
    data = "0x"+sel(sig)+args_hex
    url = f"{EV2}?chainid={chainid}&module=proxy&action=eth_call&to={to}&data={data}&tag=latest&apikey={KEY}"
    r = json.load(urllib.request.urlopen(url))
    return r.get("result")
def raw_call(to, data, chainid=1):
    url = f"{EV2}?chainid={chainid}&module=proxy&action=eth_call&to={to}&data={data}&tag=latest&apikey={KEY}"
    return json.load(urllib.request.urlopen(url)).get("result")
def addr(x):
    if x is None or x=="0x": return None
    return "0x"+x[-40:]
if __name__=="__main__":
    cmd=sys.argv[1]
    if cmd=="sel": print(sel(sys.argv[2]))
    elif cmd=="call":
        to=sys.argv[2]; sig=sys.argv[3]; args=sys.argv[4] if len(sys.argv)>4 else ""
        print(call(to,sig,args))
