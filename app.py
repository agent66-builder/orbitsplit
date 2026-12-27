#!/usr/bin/env python3
"""OrbitSplit — split-bill escrow on Stellar testnet.

A group bill is split into equal shares (exact to the stroop). Each payer
sends their share to a dedicated escrow account with a bill memo. Payments
are verified against Horizon; once the bill is fully funded the escrow
releases the total to the merchant in one transaction.

Demo mode: payer/escrow/merchant are throwaway testnet accounts funded by
friendbot, signed server-side so judges can run the whole flow in one click.
Secrets live outside the repo (~/.stellar-full-orbit-keys.json, mode 600).
Never use this signing model with real funds.
"""
import json, os, secrets, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder

HORIZON = "https://horizon-testnet.stellar.org"
KEYS_PATH = Path.home() / ".stellar-full-orbit-keys.json"
STATE_PATH = Path(__file__).parent / "demo_state.json"
ROLES = ["escrow", "merchant", "payer_ani", "payer_budi", "payer_citra"]
server = Server(HORIZON)
lock = threading.Lock()


def split_shares(total_stroops: int, n: int) -> list[int]:
    """Equal split exact to the stroop; remainder goes to first payers."""
    if n <= 0 or total_stroops <= 0:
        raise ValueError("total and n must be positive")
    base, rem = divmod(total_stroops, n)
    return [base + (1 if i < rem else 0) for i in range(n)]


def xlm(stroops: int) -> str:
    return f"{stroops / 10_000_000:.7f}".rstrip("0").rstrip(".")


def load_keys() -> dict:
    if KEYS_PATH.exists():
        return json.loads(KEYS_PATH.read_text())
    keys = {r: Keypair.random().secret for r in ROLES}
    KEYS_PATH.write_text(json.dumps(keys))
    os.chmod(KEYS_PATH, 0o600)
    return keys


def pub(keys, role):
    return Keypair.from_secret(keys[role]).public_key


def friendbot(pubkey: str):
    try:
        urllib.request.urlopen(f"https://friendbot.stellar.org/?addr={pubkey}", timeout=30).read()
    except Exception:
        pass  # already funded


def balance(pubkey: str) -> str:
    try:
        acct = server.accounts().account_id(pubkey).call()
        for b in acct["balances"]:
            if b["asset_type"] == "native":
                return b["balance"]
    except Exception:
        pass
    return "0"


def pay(keys, src_role, dest_pub, stroops, memo):
    kp = Keypair.from_secret(keys[src_role])
    acct = server.load_account(kp.public_key)
    tx = (
        TransactionBuilder(acct, Network.TESTNET_NETWORK_PASSPHRASE, base_fee=100)
        .append_payment_op(dest_pub, Asset.native(), xlm(stroops))
        .add_text_memo(memo[:28])
        .set_timeout(60)
        .build()
    )
    tx.sign(kp)
    return server.submit_transaction(tx)["hash"]


def load_state():
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"bills": []}


def save_state(state):
    STATE_PATH.write_text(json.dumps(state, indent=2))


def verify_payments(bill):
    """Count escrow payments carrying this bill's memo, via Horizon."""
    paid = {}
    try:
        page = server.payments().for_account(bill["escrow"]).limit(50).order(desc=True).call()
        for rec in page["_embedded"]["records"]:
            if rec.get("type") != "payment" or rec.get("to") != bill["escrow"]:
                continue
            tx = server.transactions().transaction(rec["transaction_hash"]).call()
            if tx.get("memo") == bill["memo"]:
                paid[rec["from"]] = paid.get(rec["from"], 0) + round(float(rec["amount"]) * 10_000_000)
    except Exception as e:
        bill["verify_error"] = str(e)[:200]
    return paid


def bill_view(keys, bill):
    paid = verify_payments(bill)
    shares = []
    for i, role in enumerate(bill["payer_roles"]):
        p = pub(keys, role)
        shares.append({
            "role": role, "name": role.replace("payer_", "").title(), "account": p,
            "share_xlm": xlm(bill["shares_stroops"][i]),
            "paid_xlm": xlm(paid.get(p, 0)),
            "done": paid.get(p, 0) >= bill["shares_stroops"][i],
            "tx": bill["pay_txs"].get(role),
        })
    funded = sum(min(paid.get(pub(keys, r), 0), bill["shares_stroops"][i])
                 for i, r in enumerate(bill["payer_roles"]))
    return {**bill, "shares": shares, "funded_xlm": xlm(funded),
            "total_xlm": xlm(bill["total_stroops"]),
            "fully_funded": funded >= bill["total_stroops"]}


HTML = """<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>OrbitSplit — split-bill escrow on Stellar</title>
<style>body{font-family:system-ui;background:#0b1020;color:#e8ecf8;margin:0;padding:24px}
.card{background:#151b33;border:1px solid #2a3358;border-radius:16px;padding:20px;max-width:760px;margin:16px auto}
h1{margin:0}.sub{color:#9fb0d8}button{background:#ffd34d;border:0;border-radius:10px;padding:10px 16px;font-weight:700;cursor:pointer}
button:disabled{opacity:.4}input,select{padding:10px;border-radius:10px;border:1px solid #2a3358;background:#0b1020;color:#fff}
.bar{height:14px;background:#232b4d;border-radius:99px;overflow:hidden}.bar i{display:block;height:100%;background:#4ade80}
a{color:#7dd3fc}.row{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid #232b4d;flex-wrap:wrap}
small{color:#9fb0d8;word-break:break-all}</style></head><body>
<div class=card><h1>🛰️ OrbitSplit</h1><p class=sub>Split-bill escrow for groups &amp; small merchants (UMKM), settled on Stellar testnet.
Each payer sends their exact share to escrow with a bill memo; Horizon verifies it; escrow releases to the merchant when fully funded.</p>
<label>Bill title <input id=title value="Nasi Padang lunch — Warung Sederhana"></label>
<label>Total XLM <input id=total type=number value=30 min=1 step=1></label>
<button onclick=createBill()>Create bill (3-way split)</button>
<p><small id=accounts></small></p></div><div id=bills></div>
<script>
const $=id=>document.getElementById(id);
async function api(p,m='GET',b){const r=await fetch(p,{method:m,headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):undefined});return r.json()}
async function createBill(){await api('/api/bills','POST',{title:$('title').value,total_xlm:+$('total').value});load()}
async function act(id,action,role){await api(`/api/bills/${id}/${action}`,'POST',{role});load()}
function txlink(h){return h?`<a target=_blank href="https://stellar.expert/explorer/testnet/tx/${h}">tx ${h.slice(0,10)}…</a>`:''}
async function load(){const d=await api('/api/state');
 $('accounts').textContent='Escrow '+d.accounts.escrow+' · Merchant '+d.accounts.merchant;
 $('bills').innerHTML=d.bills.slice().reverse().map(b=>`<div class=card><h2>${b.title}</h2>
 <p class=sub>Memo <b>${b.memo}</b> · ${b.funded_xlm} / ${b.total_xlm} XLM funded · status <b>${b.status}</b></p>
 <div class=bar><i style="width:${100*b.funded_xlm/b.total_xlm}%"></i></div>
 ${b.shares.map(s=>`<div class=row><span>${s.done?'✅':'⏳'} ${s.name} — ${s.share_xlm} XLM</span>
 <span>${txlink(s.tx)} <button ${s.done||b.status!=='open'?'disabled':''} onclick="act('${b.id}','pay','${s.role}')">Pay share</button></span></div>`).join('')}
 <p><button ${b.fully_funded&&b.status==='open'?'':'disabled'} onclick="act('${b.id}','release')">Release escrow → merchant</button> ${txlink(b.release_tx)}</p>
 </div>`).join('')||'<div class=card>No bills yet — create one above.</div>'}
load();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        keys = load_keys()
        if self.path == "/":
            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/state":
            state = load_state()
            self.send_json({
                "accounts": {r: pub(keys, r) for r in ROLES},
                "balances": {r: balance(pub(keys, r)) for r in ROLES},
                "bills": [bill_view(keys, b) for b in state["bills"]],
            })
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        keys = load_keys()
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        with lock:
            state = load_state()
            try:
                if self.path == "/api/bills":
                    total = round(float(data["total_xlm"]) * 10_000_000)
                    roles = ["payer_ani", "payer_budi", "payer_citra"]
                    bid = secrets.token_hex(4)
                    bill = {
                        "id": bid, "title": str(data.get("title", "Bill"))[:80],
                        "memo": f"ORBIT-{bid}", "total_stroops": total,
                        "shares_stroops": split_shares(total, len(roles)),
                        "payer_roles": roles, "escrow": pub(keys, "escrow"),
                        "merchant": pub(keys, "merchant"), "status": "open",
                        "pay_txs": {}, "release_tx": None,
                    }
                    state["bills"].append(bill)
                    save_state(state)
                    return self.send_json(bill_view(keys, bill))
                parts = self.path.strip("/").split("/")
                if len(parts) == 4 and parts[:2] == ["api", "bills"]:
                    bill = next(b for b in state["bills"] if b["id"] == parts[2])
                    if parts[3] == "pay":
                        role = data["role"]
                        i = bill["payer_roles"].index(role)
                        if role not in bill["pay_txs"]:
                            bill["pay_txs"][role] = pay(keys, role, bill["escrow"],
                                                         bill["shares_stroops"][i], bill["memo"])
                    elif parts[3] == "release":
                        view = bill_view(keys, bill)
                        if not view["fully_funded"]:
                            return self.send_json({"error": "not fully funded"}, 400)
                        if bill["status"] == "open":
                            bill["release_tx"] = pay(keys, "escrow", bill["merchant"],
                                                      bill["total_stroops"], bill["memo"] + "-REL")
                            bill["status"] = "released"
                    save_state(state)
                    return self.send_json(bill_view(keys, bill))
            except Exception as e:
                return self.send_json({"error": str(e)[:300]}, 500)
        self.send_json({"error": "not found"}, 404)


if __name__ == "__main__":
    keys = load_keys()
    for r in ROLES:
        friendbot(pub(keys, r))
    print("OrbitSplit on http://127.0.0.1:8791")
    ThreadingHTTPServer(("127.0.0.1", 8791), Handler).serve_forever()
