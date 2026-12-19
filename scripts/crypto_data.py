#!/usr/bin/env python3
"""Encrypt / decrypt the tracker data for the password-protected static site.

Format of data/tracker.enc.json (all binary fields base64):
  {"v": 1, "alg": "AES-GCM", "kdf": "PBKDF2", "hash": "SHA-256",
   "iterations": 600000, "salt": <16 bytes>, "iv": <12 bytes>, "ct": <ciphertext + GCM tag>}

The plaintext is JSON: {"bills": <bills.json contents>, "news": <news.json contents>}.

The passphrase is read from a passphrase file kept outside the repo
(IOWA_BILLS_PASSPHRASE_FILE overrides the default location). Only a trailing
newline is stripped. The passphrase is never printed or logged.

Plaintext working copies live outside the repo (IOWA_BILLS_PRIVATE_DIR overrides
the default private data directory).

Usage:
  python3 scripts/crypto_data.py encrypt   # private bills.json + news.json -> data/tracker.enc.json
  python3 scripts/crypto_data.py decrypt   # data/tracker.enc.json -> private bills.json + news.json
  python3 scripts/crypto_data.py status    # show whether the private copies match the encrypted file
"""
import argparse
import base64
import hashlib
import json
import os
import secrets
import sys

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENC_PATH = os.path.join(ROOT, "data", "tracker.enc.json")
PRIVATE_DIR = os.environ.get(
    "IOWA_BILLS_PRIVATE_DIR",
    os.path.join(os.path.dirname(ROOT), ".private", os.path.basename(ROOT), "data"),
)
PASS_FILE = os.environ.get(
    "IOWA_BILLS_PASSPHRASE_FILE",
    os.path.join(os.path.dirname(ROOT), ".secrets", "iowa_bills_passphrase"),
)
ITERATIONS = 600000
AAD = b"tracker.enc.json.v1"


def read_passphrase():
    with open(PASS_FILE, "rb") as f:
        raw = f.read()
    if raw.endswith(b"\r\n"):
        raw = raw[:-2]
    elif raw.endswith(b"\n"):
        raw = raw[:-1]
    if not raw:
        raise SystemExit("Passphrase file is empty.")
    return raw


def derive(passphrase, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", passphrase, salt, iterations, dklen=32)


def b64(b):
    return base64.b64encode(b).decode("ascii")


def private_path(name):
    return os.path.join(PRIVATE_DIR, name)


def ensure_private_dir():
    os.makedirs(PRIVATE_DIR, mode=0o700, exist_ok=True)


def write_private(name, obj):
    ensure_private_dir()
    path = private_path(name)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def decrypt_payload(env, passphrase):
    if env.get("alg") != "AES-GCM" or env.get("kdf") != "PBKDF2" or env.get("hash") != "SHA-256":
        raise SystemExit("Unsupported encryption parameters in encrypted file.")
    salt = base64.b64decode(env["salt"])
    iv = base64.b64decode(env["iv"])
    ct = base64.b64decode(env["ct"])
    key = derive(passphrase, salt, int(env["iterations"]))
    try:
        pt = AESGCM(key).decrypt(iv, ct, AAD)
    except InvalidTag:
        raise SystemExit("Decryption failed: wrong passphrase or damaged file.")
    return json.loads(pt.decode("utf-8"))


def load_env():
    with open(ENC_PATH, encoding="utf-8") as f:
        return json.load(f)


def cmd_encrypt(_args):
    bills_p, news_p = private_path("bills.json"), private_path("news.json")
    if not (os.path.exists(bills_p) and os.path.exists(news_p)):
        if os.path.exists(ENC_PATH):
            raise SystemExit("Private plaintext copies are missing. Run 'decrypt' first.")
        raise SystemExit("Private plaintext copies are missing.")
    with open(bills_p, encoding="utf-8") as f:
        bills = json.load(f)
    with open(news_p, encoding="utf-8") as f:
        news = json.load(f)
    payload = json.dumps({"bills": bills, "news": news}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    salt = secrets.token_bytes(16)
    iv = secrets.token_bytes(12)
    key = derive(read_passphrase(), salt, ITERATIONS)
    ct = AESGCM(key).encrypt(iv, payload, AAD)
    env = {"v": 1, "alg": "AES-GCM", "kdf": "PBKDF2", "hash": "SHA-256", "iterations": ITERATIONS,
           "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}
    os.makedirs(os.path.dirname(ENC_PATH), exist_ok=True)
    tmp = ENC_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(env, f, indent=2)
        f.write("\n")
    os.replace(tmp, ENC_PATH)
    # Round-trip check
    back = decrypt_payload(load_env(), read_passphrase())
    if back.get("bills") != bills or back.get("news") != news:
        raise SystemExit("Round-trip check failed.")
    print("Encrypted %d bills and %d news posts -> %s" % (
        len(bills.get("bills", [])), len(news.get("posts", [])), os.path.relpath(ENC_PATH, ROOT)))


def cmd_decrypt(_args):
    data = decrypt_payload(load_env(), read_passphrase())
    write_private("bills.json", data["bills"])
    write_private("news.json", data["news"])
    print("Decrypted %d bills and %d news posts to the private data directory." % (
        len(data["bills"].get("bills", [])), len(data["news"].get("posts", []))))


def cmd_status(_args):
    have_private = all(os.path.exists(private_path(n)) for n in ("bills.json", "news.json"))
    print("encrypted file:", "present" if os.path.exists(ENC_PATH) else "missing")
    print("private plaintext copies:", "present" if have_private else "missing")
    if have_private and os.path.exists(ENC_PATH):
        data = decrypt_payload(load_env(), read_passphrase())
        with open(private_path("bills.json"), encoding="utf-8") as f:
            b = json.load(f)
        with open(private_path("news.json"), encoding="utf-8") as f:
            n = json.load(f)
        print("private copies match encrypted file:", data.get("bills") == b and data.get("news") == n)


def main():
    ap = argparse.ArgumentParser(description="Encrypt or decrypt tracker data.")
    ap.add_argument("command", choices=["encrypt", "decrypt", "status"])
    args = ap.parse_args()
    {"encrypt": cmd_encrypt, "decrypt": cmd_decrypt, "status": cmd_status}[args.command](args)


if __name__ == "__main__":
    main()
