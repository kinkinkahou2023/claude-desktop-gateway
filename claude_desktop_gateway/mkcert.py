"""生成自签证书（带 IP SAN），供 TLS 终结器使用。

为什么需要
----------
Claude Desktop 允许 `https://` 指向任意主机，所以要让客户端直连局域网上的
模型服务，服务端就得提供 TLS。自签证书即可，但客户端机器必须信任它。

生成的 PEM 同时包含证书和私钥（`server.pem`），或者分成两个文件
（`server.crt` + `server.key`）。

用法
----
    # 生成 server.pem（含私钥）和 server.key
    python -m claude_desktop_gateway.mkcert --host 10.0.0.14 --out-dir D:/cdg

    # 也签一个 DNS 名字
    python -m claude_desktop_gateway.mkcert --host 10.0.0.14 --host llm.lan \
        --out-dir D:/cdg --days 825

Windows 上把证书装进「受信任的根证书颁发机构」：

    # 当前用户（不需要管理员）
    Import-Certificate -FilePath server.crt -CertStoreLocation Cert:\\CurrentUser\\Root

Linux:
    sudo cp server.crt /usr/local/share/ca-certificates/claude-gateway.crt
    sudo update-ca-certificates
"""

from __future__ import annotations

import argparse
import datetime
import ipaddress
import os
import sys
from pathlib import Path

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except ImportError:  # pragma: no cover
    print(
        "需要 cryptography：pip install cryptography",
        file=sys.stderr,
    )
    raise SystemExit(1)


def make_cert(
    hosts: list[str],
    days: int = 825,
    key_size: int = 2048,
) -> tuple[bytes, bytes]:
    """返回 (证书 PEM, 私钥 PEM)。"""
    key = rsa.generate_private_key(public_exponent=65537, key_size=key_size)

    alt_names: list[x509.GeneralName] = []
    for h in hosts:
        try:
            alt_names.append(x509.IPAddress(ipaddress.ip_address(h)))
        except ValueError:
            alt_names.append(x509.DNSName(h))

    now = datetime.datetime.now(datetime.timezone.utc)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, hosts[0] if hosts else "localhost"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "claude-desktop-gateway"),
    ])

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(alt_names), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return cert_pem, key_pem


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成自签证书（IP SAN）")
    ap.add_argument("--host", action="append", required=True,
                    help="IP 或域名，可重复")
    ap.add_argument("--out-dir", default=".", help="输出目录")
    ap.add_argument("--days", type=int, default=825, help="有效期（天）")
    ap.add_argument("--name", default="server", help="输出文件名（不含扩展名）")
    args = ap.parse_args(list(argv) if argv is not None else None)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    cert_pem, key_pem = make_cert(args.host, args.days)

    crt = out / f"{args.name}.crt"
    key = out / f"{args.name}.key"
    pem = out / f"{args.name}.pem"

    crt.write_bytes(cert_pem)
    key.write_bytes(key_pem)
    # 合并版，方便 tlsproxy 只吃 --cert 一个参数
    pem.write_bytes(cert_pem + key_pem)

    print(f"证书   : {crt}")
    print(f"私钥   : {key}")
    print(f"合并   : {pem}")
    print()
    print("客户端需要信任这个证书：")
    print("  Windows (当前用户，无需管理员):")
    print(f'    Import-Certificate -FilePath "{crt}" -CertStoreLocation Cert:\\CurrentUser\\Root')
    print("  Windows (全机器，需要管理员):")
    print(f'    Import-Certificate -FilePath "{crt}" -CertStoreLocation Cert:\\LocalMachine\\Root')
    print("  Linux:")
    print(f'    sudo cp "{crt}" /usr/local/share/ca-certificates/claude-gateway.crt')
    print("    sudo update-ca-certificates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
