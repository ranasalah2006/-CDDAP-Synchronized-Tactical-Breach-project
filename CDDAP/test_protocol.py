import struct
import unittest

from protocol import (
    HEADER_FORMAT,
    HEADER_SIZE,
    MAX_PAYLOAD,
    INIT,
    DATA,
    INIT_ACK,
    DATA_ACK,
    NO_OP,
    TEST_ACTION,
    current_timestamp_us,
    pack_message,
    unpack_message,
)


class ProtocolTests(unittest.TestCase):

    def make_packet(
        self,
        timestamp=10,
        seq_num=1,
        msg_type=DATA,
        action_command=NO_OP,
        payload=b"test",
    ):
        return pack_message(
            timestamp,
            seq_num,
            msg_type,
            action_command,
            payload,
        )

    # Header tests

    def test_header_size(self):
        self.assertEqual(struct.calcsize(HEADER_FORMAT), 16)
        self.assertEqual(HEADER_SIZE, 16)

    def test_max_payload_constant(self):
        self.assertEqual(MAX_PAYLOAD, 256)

    # Valid message tests

    def test_init_round_trip(self):
        packet = self.make_packet(
            timestamp=1_000_000,
            seq_num=1,
            msg_type=INIT,
            action_command=NO_OP,
            payload=b"",
        )

        message = unpack_message(packet)

        self.assertEqual(message["timestamp"], 1_000_000)
        self.assertEqual(message["seq_num"], 1)
        self.assertEqual(message["msg_type"], INIT)
        self.assertEqual(message["action_command"], NO_OP)
        self.assertEqual(message["payload_length"], 0)
        self.assertEqual(message["payload"], b"")

    def test_data_round_trip(self):
        payload = b"Hello CDDAP"

        packet = self.make_packet(
            timestamp=current_timestamp_us(),
            seq_num=7,
            msg_type=DATA,
            action_command=TEST_ACTION,
            payload=payload,
        )

        message = unpack_message(packet)

        self.assertEqual(message["msg_type"], DATA)
        self.assertEqual(message["msg_type_name"], "DATA")
        self.assertEqual(message["seq_num"], 7)
        self.assertEqual(message["action_command"], TEST_ACTION)
        self.assertEqual(message["payload_length"], len(payload))
        self.assertEqual(message["payload"], payload)

    def test_ack_message_types_round_trip(self):
        for msg_type in (INIT_ACK, DATA_ACK):
            with self.subTest(msg_type=msg_type):
                packet = self.make_packet(
                    msg_type=msg_type,
                    payload=b"",
                )

                message = unpack_message(packet)

                self.assertEqual(message["msg_type"], msg_type)

    def test_empty_payload(self):
        message = unpack_message(self.make_packet(payload=b""))

        self.assertEqual(message["payload"], b"")
        self.assertEqual(message["payload_length"], 0)

    def test_maximum_payload_is_accepted(self):
        payload = b"x" * MAX_PAYLOAD
        packet = self.make_packet(payload=payload)
        message = unpack_message(packet)

        self.assertEqual(message["payload_length"], MAX_PAYLOAD)
        self.assertEqual(message["payload"], payload)
        self.assertEqual(len(packet), HEADER_SIZE + MAX_PAYLOAD)

    def test_current_timestamp_is_integer(self):
        timestamp = current_timestamp_us()

        self.assertIsInstance(timestamp, int)
        self.assertGreater(timestamp, 0)

    # Invalid input tests

    def test_payload_over_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            self.make_packet(payload=b"x" * (MAX_PAYLOAD + 1))

    def test_negative_sequence_number_is_rejected(self):
        with self.assertRaises((ValueError, struct.error)):
            self.make_packet(seq_num=-1)

    def test_sequence_number_above_uint32_is_rejected(self):
        with self.assertRaises((ValueError, struct.error)):
            self.make_packet(seq_num=2**32)

    def test_negative_timestamp_is_rejected(self):
        with self.assertRaises((ValueError, struct.error)):
            self.make_packet(timestamp=-1)

    def test_timestamp_above_uint64_is_rejected(self):
        with self.assertRaises((ValueError, struct.error)):
            self.make_packet(timestamp=2**64)

    def test_unknown_message_type_is_rejected_by_unpack(self):
        packet = bytearray(
            self.make_packet(msg_type=DATA, payload=b"")
        )

        packet[12] = 99

        with self.assertRaises(ValueError):
            unpack_message(packet)

    def test_unknown_message_type_is_rejected_by_pack(self):
        with self.assertRaises((ValueError, struct.error)):
            self.make_packet(msg_type=99)

    def test_invalid_action_command_is_rejected(self):
        # This assumes the protocol permits only defined action codes.
        with self.assertRaises((ValueError, struct.error)):
            self.make_packet(action_command=99)

    # Invalid packet tests

    def test_reject_truncated_packet(self):
        with self.assertRaises(ValueError):
            unpack_message(b"short")

    def test_reject_header_one_byte_short(self):
        with self.assertRaises(ValueError):
            unpack_message(b"\x00" * (HEADER_SIZE - 1))

    def test_reject_incorrect_payload_length(self):
        packet = self.make_packet(payload=b"abc")

        with self.assertRaises(ValueError):
            unpack_message(packet[:-1])

    def test_reject_extra_packet_bytes(self):
        packet = self.make_packet(payload=b"abc")

        with self.assertRaises(ValueError):
            unpack_message(packet + b"x")

    def test_reject_payload_length_over_limit(self):
        packet = bytearray(self.make_packet(payload=b""))

        packet[14:16] = struct.pack("!H", MAX_PAYLOAD + 1)

        with self.assertRaises(ValueError):
            unpack_message(packet)


if __name__ == "__main__":
    unittest.main(verbosity=2)
