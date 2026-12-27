# UDP Media Packet Format (Symbian S60v3/v5)

Header: 16 bytes, big-endian (`!BBHIIH` or equivalent):
- `magic` (1B): `0x53` ('S')
- `version` (1B): `0x01`
- `flags` (2B): bit 0 = keyframe, bit 1 = end-of-frame
- `stream_id` (4B): 1 = video, 2 = audio
- `seq` (4B): monotonic packet sequence number
- `payload_len` (2B): byte length of payload (<= 1400 to avoid MTU fragmentation)

Payload:
- Video: small JPEG / MJPEG chunk (e.g. QVGA/QCIF for S60v5)
- Audio: PCM / G.711 / AMR frame
