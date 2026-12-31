# Symbian Media Stream

Protocol prototype and test implementation for peer discovery and UDP media transport for Symbian S60v3/S60v5 devices.

## Components

- `signaling/server.py`: async TCP signaling server on port `8443`
- `signaling/test_client.py`: two-peer signaling test
- `signaling/peer_session.py`: signaling plus UDP media session
- `media/udp_packet.py`: 14-byte UDP media packet format
- `media/frame_meta.py`: frame ID/PTS metadata
- `media/av_sync.py`: lightweight A/V drift handling
- `clients/s60v5/sig_client.py`: minimal blocking TCP signaling client for PyS60
- `clients/s60v5/udp_client_proto.py`: S60v5-compatible packet framing
- `clients/s60v5/video_call_app.py`: Python 2.5/PyS60 signaling login smoke test

## Run the signaling server

```bash
python3 signaling/server.py
```

## Run the Python integration test

```bash
python3 -m unittest discover -s tests -p 'test*.py'
```

Terminal signaling test:

```bash
python3 signaling/server.py
python3 signaling/test_client.py
```

Media session test:

```bash
python3 signaling/server.py
python3 signaling/peer_session.py --peer-id receiver --udp-port 5005 --role receiver --hold 10
python3 signaling/peer_session.py --peer-id sender --udp-port 5006 --role sender --size 4000 --count 5
```

Run both peer-session commands from separate terminals.

## Signaling protocol

Messages are newline-delimited JSON over TCP.

Registration:

```json
{"type":"register","peer_id":"nokia5800","udp_port":5020}
```

Room join:

```json
{"type":"join","room":"lab"}
```

Peer-to-peer call control and SDP/candidate messages:

```json
{"type":"invite","to":"peer-b","room":"lab"}
{"type":"accept","to":"peer-a"}
{"type":"offer","to":"peer-b","sdp":"..."}
{"type":"answer","to":"peer-a","sdp":"..."}
{"type":"candidate","to":"peer-b","candidate":"..."}
{"type":"reject","to":"peer-a","reason":"busy"}
{"type":"hangup","to":"peer-b"}
```

UDP media uses the packet format documented in `notes/udp_protocol.md`.

## Symbian scope

The first phone milestone is signaling only: the PyS60 client logs in and displays `Logged in!`. It intentionally does not yet access the camera or microphone. Run it on a phone with PyS60 installed and a reachable signaling server; the default signaling TCP port is `8443`.

This repository does not currently contain `clients/cpp` or a Symbian C++ SDK build project. A native `.sisx` build requires the Symbian/S60 SDK, toolchain, project files, and device certificates. Neither the PyS60 client nor the transport prototype has been verified on a physical phone. Video, audio, codecs, NAT traversal, and end-to-end call encryption remain future work.
