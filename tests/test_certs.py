import tempfile
import unittest
from pathlib import Path

from cryptography import x509

from src.certs import create_ssl_context, ensure_self_signed_cert


class TestCerts(unittest.TestCase):
    def test_generates_cert_with_san_and_reuses_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert_dir = Path(tmp)
            cert_path, key_path = ensure_self_signed_cert(cert_dir, extra_ips=["192.168.1.42", "not-an-ip"])
            self.assertTrue(cert_path.is_file())
            self.assertTrue(key_path.is_file())

            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            ip_strs = [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
            self.assertIn("127.0.0.1", ip_strs)
            self.assertIn("192.168.1.42", ip_strs)

            ctx = create_ssl_context(cert_path, key_path)
            self.assertIsNotNone(ctx)

            mtime_before = cert_path.stat().st_mtime_ns
            ensure_self_signed_cert(cert_dir, extra_ips=["10.0.0.5"])
            self.assertEqual(cert_path.stat().st_mtime_ns, mtime_before)


if __name__ == "__main__":
    unittest.main()
