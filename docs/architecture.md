# How PoolGuard decides

```mermaid
flowchart LR
    A[Camera<br/>RTSP / HTTP / UDP / device / file] --> B[Frame source<br/>keeps only the newest frame]
    B --> C[YOLO26 + ByteTrack<br/>person, dog, cat]
    C --> D[Zone test<br/>bottom of the box inside the water polygon]
    D --> E[Occupancy state machine<br/>clear, pending, alarm]
    E --> F[Events<br/>entered, left, alarm_on, alarm_off]
    F --> G[Sinks<br/>console, JSONL, snapshot, sound]
```

| Module | Role |
| --- | --- |
| [`sources.py`](../poolguard/sources.py) | `FileSource` reads a video in media time, so runs are reproducible. `StreamSource` reads a live camera in a background thread, keeps only the newest frame and reconnects after a 5 s open or read timeout. |
| [`detector.py`](../poolguard/detector.py) | Ultralytics YOLO with the ByteTrack tracker, restricted to the COCO classes person, cat and dog. Defaults: `yolo26s.pt`, CPU, input size 960, confidence 0.30. |
| [`zone.py`](../poolguard/zone.py) | Pool polygon in normalized coordinates (0..1), so it survives a resolution change. |
| [`monitor.py`](../poolguard/monitor.py) | Pure logic, no I/O: turns per-frame observations into events. |
| [`alarms.py`](../poolguard/alarms.py) | Event sinks. A Home Assistant webhook is the planned next sink. |
| [`pipeline.py`](../poolguard/pipeline.py) | The loop: detect, update the monitor, draw, dispatch events, record. |

## Who is in the pool

The decision point is the bottom of the detection box, lifted by 5% of the box height (`--lift`), not its center. A person standing on the deck behind the pool has a torso that perspective projects over the water; their feet do not. The small lift tolerates feet on the coping. With the camera at water level the whole pool collapses into a thin band, so a larger lift made people floating far away flicker in and out of the zone; 5% was picked by measuring 0% and 5% on every scenario.

## When the alarm fires

The alarm follows **zone occupancy**, not tracker IDs. A splash makes the tracker drop and re-create IDs, and the alarm must not blink when that happens. Tracks only feed the per-occupant log.

| Setting | Default | Meaning |
| --- | --- | --- |
| `dwell_s` (`--dwell`) | 1.5 s | Someone must be in the water this long before the alarm. |
| `gap_s` | 2.5 s | How long someone may vanish inside the water without resetting the count. |
| `clear_s` (`--clear`) | 5 s | How long the water must look empty, after everyone was seen leaving, before the alarm turns off. |
| `hold_after_s` | 1 s | Someone seen in the water this long who then vanishes away from the edge is presumed still in it. |
| `exit_margin` | 4% of the frame diagonal | How far past the pool edge someone must be seen to count as having left (detector setting). |

`gap_s` comes from a measured failure: a diver is visible over the water for a few frames, then hidden by the splash and under water for about 1.4 s. With a 1 s gap the count restarted when he surfaced and the alarm came about 4 s after the dive. Someone who vanishes inside the water has not left, because leaving means crossing the deck in view; with 2.5 s the alarm fires about 1.7 s after the dive on recorded video and about 2.5 s after it on the live stream. A person who stays under for longer than that should raise a stronger alert, which is not built yet.

**Not seeing anyone is not proof the pool is empty.** A swimmer who goes under, or is hidden behind a float or a
reflection, produces no detection at all. The monitor keeps each occupant's last sighting in the water until that
track is seen out on the deck, clear of the edge, and the alarm turns off only when every occupant was seen
leaving. Sides of the zone that lie on the frame border are not edges, because the water goes on beyond the
picture there. Vanishing at the edge, or a box just past it, does not count as leaving: with the camera at water
level the waterline is the edge, so a head above the water sits on or just outside it while the body is in the
water. Before the alarm the edge does count, so a foot dipped from the coping does not start one, but someone seen
in the water for 1 s who vanishes away from the edge raises the alarm at the dwell time instead of resetting the
count. The cost is that a false detection held for over a second in the
middle of the water keeps the alarm on until the monitor restarts; for a drowning alarm that trade is deliberate.
When a new track ID appears in the water while an occupant is unaccounted for, it is taken as that occupant
re-identified after a splash.

## Live camera

`StreamSource` hands the pipeline only the newest decoded frame. When inference is slower than the camera, the monitor looks at "now" instead of a backlog that grows every second. On the simulated camera the frame-to-decision latency is p50 94 ms and p95 141 ms on a desktop CPU (see [testing.md](testing.md)).

The simulated camera ([`camera_sim.py`](../poolguard/camera_sim.py)) is ffmpeg playing a file in real time as H.264 over MPEG-TS/UDP, so the monitor goes through the same decode and frame-dropping path as an IP camera.
