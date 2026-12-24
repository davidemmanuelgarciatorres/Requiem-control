#!/usr/bin/env python3
"""Genera app/src/test/resources/reference.json con bibliotecas ajenas a esta app, para comparar contra ellas.

pip install infrared-protocols androidtvremote2 cryptography
"""
import datetime
import hashlib
import json
from pathlib import Path

from androidtvremote2.polo_pb2 import Options, OuterMessage
from androidtvremote2.remotemessage_pb2 import (RemoteEditInfo, RemoteImeBatchEdit, RemoteImeObject, RemoteMessage)
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from infrared_protocols.commands.kaseikyo import KaseikyoCommand
from infrared_protocols.commands.nec import NECCommand
from infrared_protocols.commands.rc5 import RC5Command
from infrared_protocols.commands.samsung import Samsung32Command
from infrared_protocols.commands.sony import SonyCommand


def panasonic_checksum(d):
    return bytes([d[2] ^ d[3] ^ d[4]])


def ir():
    cases = {
        "NEC:4:8": NECCommand(address=0x04, command=0x08),
        "NECext:C7EA:E817": NECCommand(address=0xC7EA, command=0x17),
        "NECext:BF00:F20D": NECCommand(address=0xBF00, command=0x0D),
        "Samsung32:7:2": Samsung32Command(address=0x07, command=0x02),
        "SIRC:1:15": SonyCommand(address=1, address_bits=5, command=21),
        "SIRC15:97:23": SonyCommand(address=0x97, address_bits=8, command=0x23),
        "RC5:0:C": RC5Command(address=0, command=12),
        "RC5X:0:10": RC5Command(address=0, command=0x50),
        # Encendido Panasonic: 02 20 80 00 3D + verificación
        "Kaseikyo:200280:3D0": KaseikyoCommand(
            address=0x2002, data=bytes([0x80, 0x00, 0x3D]), error_correction=panasonic_checksum),
    }
    return {k: [abs(t) for t in v.get_raw_timings()] for k, v in cases.items()}


def framed(msg):
    data = msg.SerializeToString()
    assert len(data) < 128
    return (bytes([len(data)]) + data).hex()


def polo(**_):
    m = OuterMessage()
    m.protocol_version = 2
    m.status = OuterMessage.Status.STATUS_OK
    return m


def android_tv():
    out = {}
    m = polo(); m.pairing_request.service_name = "atvremote"; m.pairing_request.client_name = "Control TV"
    out["pairing_request"] = framed(m)
    m = polo(); m.pairing_request_ack.server_name = "Sala"
    out["pairing_request_ack"] = framed(m)
    m = polo(); e = m.options.input_encodings.add(); e.type = Options.Encoding.ENCODING_TYPE_HEXADECIMAL
    e.symbol_length = 6; m.options.preferred_role = Options.RoleType.ROLE_TYPE_INPUT
    out["options"] = framed(m)
    m = polo(); m.configuration.encoding.type = Options.Encoding.ENCODING_TYPE_HEXADECIMAL
    m.configuration.encoding.symbol_length = 6; m.configuration.client_role = Options.RoleType.ROLE_TYPE_INPUT
    out["configuration"] = framed(m)
    m = polo(); m.configuration_ack.SetInParent()
    out["configuration_ack"] = framed(m)
    m = polo(); m.secret_ack.secret = b"\x01\x02"
    out["secret_ack"] = framed(m)

    m = RemoteMessage(); m.remote_configure.code1 = 622; m.remote_configure.device_info.model = "BRAVIA"
    out["tv_configure"] = framed(m)
    m = RemoteMessage(); c = m.remote_configure; c.code1 = 622 & 615; c.device_info.unknown1 = 1
    c.device_info.unknown2 = "1"; c.device_info.package_name = "atvremote"; c.device_info.app_version = "1.0.0"
    out["configure"] = framed(m)
    m = RemoteMessage(); m.remote_set_active.active = 622
    out["tv_set_active"] = framed(m)
    m = RemoteMessage(); m.remote_set_active.active = 622 & 615
    out["set_active"] = framed(m)
    m = RemoteMessage(); m.remote_start.started = True
    out["tv_start"] = framed(m)
    m = RemoteMessage(); m.remote_ping_request.val1 = 300
    out["tv_ping"] = framed(m)
    m = RemoteMessage(); m.remote_ping_response.val1 = 300
    out["pong"] = framed(m)
    m = RemoteMessage(); m.remote_ime_key_inject.app_info.counter = 5; m.remote_ime_key_inject.text_field_status.counter_field = 9
    out["tv_ime"] = framed(m)
    m = RemoteMessage(); m.remote_key_inject.key_code = 24; m.remote_key_inject.direction = 3
    out["volume_up"] = framed(m)
    m = RemoteMessage(); m.remote_ime_batch_edit.CopyFrom(RemoteImeBatchEdit(ime_counter=5, field_counter=9, edit_info=[
        RemoteEditInfo(insert=1, text_field_status=RemoteImeObject(start=4, end=4, value="niño"))]))
    out["text"] = framed(m)
    m = RemoteMessage(); m.remote_app_link_launch_request.app_link = "https://www.youtube.com"
    out["youtube"] = framed(m)
    return out


def number(n):
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def pairing():
    certs = []
    for name in ("telefono", "tele"):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        certs.append(x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
                     .serial_number(1000).not_valid_before(datetime.datetime(2020, 1, 1))
                     .not_valid_after(datetime.datetime(2049, 1, 1)).sign(key, hashes.SHA256()))
    h = hashlib.sha256()  # igual que androidtvremote2/pairing.py
    for c in certs:
        n = c.public_key().public_numbers()
        h.update(number(n.n)); h.update(number(n.e))
    h.update(bytes.fromhex("A1B2"))
    secret = h.digest()
    client, server = (c.public_bytes(serialization.Encoding.DER).hex() for c in certs)
    return {"client": client, "server": server, "code": f"{secret[0]:02X}A1B2", "secret": secret.hex()}


out = Path(__file__).resolve().parent.parent / "app/src/test/resources/reference.json"
out.write_text(json.dumps({"ir": ir(), "atv": android_tv(), "pairing": pairing()}, indent=1, ensure_ascii=False) + "\n", "utf-8")
print("ok", out)
