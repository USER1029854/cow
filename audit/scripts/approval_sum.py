import eth, json, urllib.request, urllib.parse, time
from eth_hash.auto import keccak
from eth_abi import encode, decode
KEY=eth.KEY; EV2=eth.EV2
RELAYER="0xc92e8bdf79f0507f65a392b0ab4667716bfe0110"
MC3="0xcA11bde05977b3631167028862bE2a173976CA11"
APPROVAL="0x"+keccak(b"Approval(address,address,uint256)").hex()
relayer_topic="0x"+"0"*24+RELAYER[2:]
TOKENS={
 "WETH":("0xC02aaa39b223FE8D0A0e5C4F27eAD9083C756Cc2",18),
 "USDC":("0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",6),
 "USDT":("0xdAC17F958D2ee523a2206206994597C13D831ec7",6),
 "DAI" :("0x6B175474E89094C44Da98b954EedeAC495271d0F",18),
 "WBTC":("0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599",8),
 "COW" :("0xDEf1CA1fb7FBcDC777520aa7f396b4E015F497aB",18),
}
def get(url_params):
    url=f"{EV2}?chainid=1&{url_params}&apikey={KEY}"
    for _ in range(8):
        r=json.load(urllib.request.urlopen(url)).get("result")
        if isinstance(r,list) or (isinstance(r,str) and r.startswith("0x")): return r
        time.sleep(1.2)
    return r
def post_call(to,data):
    params={"chainid":"1","module":"proxy","action":"eth_call","to":to,"data":data,"tag":"latest","apikey":KEY}
    body=urllib.parse.urlencode(params).encode()
    for _ in range(8):
        req=urllib.request.Request(EV2, data=body, method="POST")
        r=json.load(urllib.request.urlopen(req)).get("result")
        if isinstance(r,str) and r.startswith("0x") and len(r)>2: return r
        time.sleep(1.2)
    return r
def latest():
    return int(get("module=proxy&action=eth_blockNumber"),16)
def recent_owners(token, want=150):
    lb=latest(); hi=lb; owners=[]; seen=set(); span=1_500_000
    while len(owners)<want and hi>9_000_000:
        lo=max(0,hi-span)
        res=get(f"module=logs&action=getLogs&address={token}&fromBlock={lo}&toBlock={hi}&topic0={APPROVAL}&topic0_2_opr=and&topic2={relayer_topic}")
        time.sleep(0.4)
        if isinstance(res,list):
            for l in reversed(res):
                o="0x"+l["topics"][1][-40:]
                if o not in seen: seen.add(o); owners.append(o)
                if len(owners)>=want: break
        hi=lo-1
    return owners
def agg3(calls):
    sel=keccak(b"aggregate3((address,bool,bytes)[])")[:4]
    tuples=[(bytes.fromhex(t[2:]),True,bytes.fromhex(cd)) for t,cd in calls]
    data="0x"+(sel+encode(["(address,bool,bytes)[]"],[tuples])).hex()
    r=post_call(MC3,data); time.sleep(0.35)
    (results,)=decode(["(bool,bytes)[]"],bytes.fromhex(r[2:]))
    return results
def allow_cd(o): return "dd62ed3e"+"0"*24+o[2:]+"0"*24+RELAYER[2:]
def bal_cd(o):   return "70a08231"+"0"*24+o[2:]
out={}
for sym,(tok,dec) in TOKENS.items():
    owners=recent_owners(tok,150)
    calls=[]
    for o in owners: calls.append((tok,allow_cd(o))); calls.append((tok,bal_cd(o)))
    vals={}
    CH=40
    for i in range(0,len(calls),CH):
        res=agg3(calls[i:i+CH])
        for j,(ok,rd) in enumerate(res):
            idx=i+j; o=owners[idx//2]
            v=int.from_bytes(rd,'big') if ok and len(rd)>=32 else 0
            vals.setdefault(o,{})["allow" if idx%2==0 else "bal"]=v
    tot=0; nz=0; maxapprove=0
    for o,d in vals.items():
        a=d.get("allow",0); b=d.get("bal",0)
        if a>0: maxapprove+=1
        atr=min(a,b)
        if atr>0: nz+=1
        tot+=atr
    out[sym]={"sampled":len(owners),"live_approval_nonzero":maxapprove,"atrisk_nonzero":nz,
              "atrisk_raw":str(tot),"atrisk_human":tot/10**dec}
    print(f"{sym:5} sampled={len(owners):3} live_allowance>0={maxapprove:3} atrisk_units>0={nz:3}  sum min(allow,bal)={tot/10**dec:,.4f} {sym}")
json.dump(out, open("approval_sum.json","w"), indent=1)
print("DONE")
