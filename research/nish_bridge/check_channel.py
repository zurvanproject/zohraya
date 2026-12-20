"""Loopback only. No external servers, real credentials or paid services."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import socket
import tempfile
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import ExtendedKeyUsageOID as Usage, NameOID

from .bridge import SAMPLES, raw
from .channel import Peer, _consume, candidates, context, pull_once, serve_once
from .seed import CANCEL, SeedBridge, consent


def certificates(root):
    now = datetime.now(timezone.utc)

    def issue(name, ca=None, usage=None):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        issuer, signer = (ca[0].subject, ca[1]) if ca else (subject, key)
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=1))
                   .not_valid_after(now + timedelta(minutes=10))
                   .add_extension(x509.BasicConstraints(ca=not ca, path_length=None), True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                       signer.public_key()), False)
                   .add_extension(x509.KeyUsage(True, False, False, False, False,
                                                not ca, not ca, None, None), True))
        if ca:
            builder = (builder.add_extension(x509.ExtendedKeyUsage([usage]), False)
                       .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), False))
        cert = builder.sign(signer, hashes.SHA256())
        (root / name).write_bytes(cert.public_bytes(ser.Encoding.PEM))
        if ca:
            (root / (name + ".key")).write_bytes(key.private_bytes(
                ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        return cert, key

    ca = issue("test-ca")
    server = issue("localhost", ca, Usage.SERVER_AUTH)[0]
    client = issue("worker.invalid", ca, Usage.CLIENT_AUTH)[0]
    return server.fingerprint(hashes.SHA256()), client.fingerprint(hashes.SHA256())


class Transport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        server_pin, client_pin = certificates(p)
        self.server = context(p/"test-ca", p/"localhost", p/"localhost.key", server=True)
        self.client = context(p/"test-ca", p/"worker.invalid", p/"worker.invalid.key", server=False)
        self.issuer, self.owner, self.node = (ed25519.Ed25519PrivateKey.generate()
                                              for _ in range(3))
        self.bridge = SeedBridge(p/"controller.db", self.issuer)
        self.ledger = p/"worker.db"
        self.host = Peer(server_pin, raw(self.issuer.public_key()), "owned", 0)
        self.worker = Peer(client_pin, raw(self.node.public_key()), "volunteer", 0)

    def prepare(self, sample):
        self.offer = self.bridge.invite(self.owner.public_key(), self.node.public_key(),
                                        sample, requested=True, seconds=100)
        self.approval = consent(self.offer, self.issuer.public_key(), self.owner,
                                self.node.public_key(), agree=True)
        self.ticket = self.bridge.accept(self.offer, self.approval)

    def exchange(self, peer):
        with socket.socket() as listener, ThreadPoolExecutor(1) as pool:
            listener.settimeout(5)
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)

            def controller():
                sock, _ = listener.accept()
                with sock:
                    return serve_once(sock, self.server, peer, self.bridge)

            result = pool.submit(controller)
            with socket.create_connection(listener.getsockname(), timeout=5) as conn:
                try:
                    pull_once(conn, self.client, self.host, hostname="localhost",
                              coordinator=self.issuer.public_key(), owner=self.owner.public_key(),
                              worker=self.node, invitation=self.offer, approval=self.approval,
                              ledger=self.ledger)
                except (OSError, EOFError):
                    result.result()  # expose the controller's rejection reason
                    raise
            return result.result()

    def check_roundtrip(self, sample):
        self.prepare(sample)
        self.assertEqual(candidates(self.bridge, sample, []), [])
        self.assertEqual(candidates(self.bridge, sample, [self.worker]), [(self.ticket, self.worker)])
        self.assertEqual(self.exchange(self.worker), "accepted")
        self.assertEqual(candidates(self.bridge, sample, [self.worker]), [])
        self.assertEqual(self.bridge.credits(self.ticket), 1)
        self.assertEqual(self.bridge.available(sample), [])
        with self.assertRaisesRegex(ValueError, "already used"):
            _consume(self.ledger, self.ticket)
        self.assertEqual(self.bridge.observations(), [])

    def check_admission(self, sample):
        self.prepare(sample)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            candidates(self.bridge, sample, [self.worker, self.worker])
        for cost in (1, -1, None, False):
            with self.assertRaisesRegex(ValueError, "cost"):
                replace(self.worker, api_cost=cost)
        with self.assertRaisesRegex(ValueError, "source"):
            replace(self.worker, source="unknown")
        with self.assertRaisesRegex(ValueError, "unapproved TLS peer"):
            self.exchange(replace(self.worker, cert_sha256=bytes(32)))
        with self.assertRaisesRegex(ValueError, "no eligible offer"):
            self.exchange(replace(self.worker, public_key=self.host.public_key))
        self.assertEqual(self.bridge.available(sample), [self.ticket])
        self.assertFalse(self.ledger.exists())

    def check_withdrawal(self, sample):
        self.prepare(sample)
        self.bridge.withdraw(self.offer, self.owner.sign(CANCEL + self.offer))
        with self.assertRaisesRegex(ValueError, "no eligible offer"):
            self.exchange(self.worker)
        self.assertEqual(candidates(self.bridge, sample, [self.worker]), [])
        self.assertEqual(self.bridge.credits(self.ticket), 0)
        self.assertFalse(self.ledger.exists())


for scenario in ("roundtrip", "admission", "withdrawal"):
    for seed in SAMPLES:
        def run(self, case=scenario, sample=seed):
            getattr(self, "check_" + case)(sample)
        setattr(Transport, f"test_{scenario}_{seed}", run)


if __name__ == "__main__":
    unittest.main(verbosity=2)
