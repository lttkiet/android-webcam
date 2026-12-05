import json
import socket
import unittest

from src.discovery import DISCOVER_QUERY, DiscoveryService


class TestDiscovery(unittest.TestCase):
    def test_udp_discovery_reply_and_phone_tracking(self):
        svc = DiscoveryService(discovery_port=0, h264_port=9000, control_port=9001, http_port=8080)
        # Bind ephemeral port manually to test without port collisions
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.5)
        svc._sock = sock
        svc._stop_event.clear()
        import threading
        t = threading.Thread(target=svc._serve_loop, daemon=True)
        t.start()
        try:
            port = sock.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(2.0)
                client.sendto(DISCOVER_QUERY + b":Pixel_7", ("127.0.0.1", port))
                data, _ = client.recvfrom(2048)
            reply = json.loads(data.decode("utf-8"))
            self.assertEqual(reply["service"], "android-webcam")
            self.assertEqual(reply["h264_port"], 9000)
            self.assertEqual(reply["control_port"], 9001)
            phones = svc.get_discovered_phones()
            self.assertEqual(len(phones), 1)
            self.assertEqual(phones[0]["name"], "Pixel_7")
        finally:
            svc.stop()
            t.join(timeout=1.0)


if __name__ == "__main__":
    unittest.main()
