import struct
import unittest

from protocol import (
    PROTOCOL_VERSION,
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
    SYNC_RESP,
    SYNC_REQ,
    EXECUTE_AT,
    ACTION_CONFIRM,
    pack_sync_response,
    unpack_sync_response,
    pack_execute_at,
    unpack_execute_at,
    pack_action_confirm,
    unpack_action_confirm,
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
        self.assertEqual(struct.calcsize(HEADER_FORMAT), 17)
        self.assertEqual(HEADER_SIZE, 17)

    def test_protocol_version_constant(self):
        self.assertEqual(PROTOCOL_VERSION, 1)

    def test_protocol_version_round_trip(self):
        packet = self.make_packet()

        self.assertEqual(packet[0], PROTOCOL_VERSION)

        message = unpack_message(packet)

        self.assertEqual(message["version"], PROTOCOL_VERSION)

    def test_unsupported_protocol_version_is_rejected(self):
        for version in (0, 2, 255):
            with self.subTest(version=version):
                packet = bytearray(self.make_packet())
                packet[0] = version

                with self.assertRaisesRegex(
                    ValueError, "Unsupported protocol version"
                ):
                    unpack_message(packet)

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

        packet[13] = 99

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

        packet[15:17] = struct.pack("!H", MAX_PAYLOAD + 1)

        with self.assertRaises(ValueError):
            unpack_message(packet)

    # Test the complete SYNC_RESP packet.
    def test_full_sync_response(self):
        payload = pack_sync_response(1000, 1050, 1060)

        packet = pack_message(1060, 1, SYNC_RESP, payload=payload)
        message = unpack_message(packet)

        self.assertEqual(message["msg_type"], SYNC_RESP)
        self.assertEqual(
            unpack_sync_response(message["payload"]),
            (1000, 1050, 1060)
        )

    # Test the complete EXECUTE_AT packet.
    def test_full_execute_at(self):
        payload = pack_execute_at(5000000)

        packet = pack_message(1000, 2, EXECUTE_AT, payload=payload)
        message = unpack_message(packet)

        self.assertEqual(message["msg_type"], EXECUTE_AT)
        self.assertEqual(
            unpack_execute_at(message["payload"]),
            5000000
        )

    # Test the complete ACTION_CONFIRM packet.
    def test_full_action_confirm(self):
        payload = pack_action_confirm(2, 5000100)

        packet = pack_message(5000100, 3, ACTION_CONFIRM, payload=payload)
        message = unpack_message(packet)

        self.assertEqual(message["msg_type"], ACTION_CONFIRM)
        self.assertEqual(
            unpack_action_confirm(message["payload"]),
            (2, 5000100)
        )

    # SYNC_RESP must contain exactly three timestamps (24 bytes).
    def test_invalid_sync_response_payload(self):
        with self.assertRaises(ValueError):
            unpack_sync_response(b"123")

    # EXECUTE_AT must contain one execution timestamp (8 bytes).
    def test_invalid_execute_at_payload(self):
        with self.assertRaises(ValueError):
            unpack_execute_at(b"123")

    # ACTION_CONFIRM must contain client ID and execution time (10 bytes).
    def test_invalid_action_confirm_payload(self):
        with self.assertRaises(ValueError):
            unpack_action_confirm(b"123")

    # Reject execution deadlines outside the 64-bit range.
    def test_invalid_execute_at_timestamp(self):
        with self.assertRaises((ValueError, struct.error)):
            pack_execute_at(-1)

        with self.assertRaises((ValueError, struct.error)):
            pack_execute_at(2**64)

    # Reject invalid synchronization timestamps.
    def test_invalid_sync_timestamps(self):
        with self.assertRaises((ValueError, struct.error)):
            pack_sync_response(-1, 100, 200)

        with self.assertRaises((ValueError, struct.error)):
            pack_sync_response(100, 200, 2**64)

    # Reject invalid confirmation fields.
    def test_invalid_action_confirm_values(self):
        with self.assertRaises((ValueError, struct.error)):
            pack_action_confirm(-1, 5000000)

        with self.assertRaises((ValueError, struct.error)):
            pack_action_confirm(2, -1)

    # Reject an EXECUTE_AT packet with an incorrect payload size.
    def test_invalid_full_execute_at(self):
        with self.assertRaises(ValueError):
            pack_message(
                1000,
                1,
                EXECUTE_AT,
                payload=b"123"
            )

    # SYNC_REQ must have an empty payload.
    def test_sync_request_empty_payload(self):
        packet = pack_message(1000, 1, SYNC_REQ)
        message = unpack_message(packet)

        self.assertEqual(message["msg_type"], SYNC_REQ)
        self.assertEqual(message["payload"], b"")


if __name__ == "__main__":
    unittest.main(verbosity=2)