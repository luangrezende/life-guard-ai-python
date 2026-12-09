from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum


class EventKind(StrEnum):
    ENTERED = "entered"
    LEFT = "left"
    ALARM_ON = "alarm_on"
    ALARM_OFF = "alarm_off"


class ZoneState(StrEnum):
    CLEAR = "clear"
    PENDING = "pending"
    ALARM = "alarm"


@dataclass(frozen=True)
class Observation:
    track_id: int | None
    label: str
    confidence: float
    box: tuple[float, float, float, float]
    in_zone: bool
    near_exit: bool = False


@dataclass(frozen=True)
class Event:
    kind: EventKind
    ts: float
    label: str | None = None
    track_id: int | None = None
    occupants: tuple[str, ...] = ()


@dataclass(frozen=True)
class MonitorSettings:
    """`gap_s`: how long someone may vanish inside the zone without resetting the count. A diver is hidden
    by the splash and under water for a second or two; leaving the pool means crossing the deck in view.

    `hold_after_s`: someone seen in the water at least this long who then vanishes away from the edge,
    without being seen leaving, is presumed still in the pool. Shorter sightings are treated as noise.
    """

    dwell_s: float = 1.5
    gap_s: float = 2.5
    clear_s: float = 5.0
    hold_after_s: float = 1.0


@dataclass
class _Track:
    first_in_zone: float
    last_in_zone: float
    labels: Counter[str] = field(default_factory=Counter)
    entered: bool = False

    @property
    def label(self) -> str:
        return self.labels.most_common(1)[0][0]


@dataclass(frozen=True)
class _Sighting:
    ts: float
    label: str
    near_exit: bool


class PoolMonitor:
    """Turns per-frame observations into pool events.

    The alarm follows zone occupancy, not individual tracks: a splash makes the tracker drop and re-create
    IDs, and the alarm must not blink when that happens. Tracks only feed the per-occupant log.

    Losing sight of someone is not proof they left: a submerged or hidden swimmer produces no detections.
    Each occupant's last sighting in the water is kept until that track is seen out on the deck, clear of the
    edge: with a low camera the waterline is the edge, so a head above it sits on or just past the edge while
    the body is in the water. Once the alarm is on it only clears after everyone was seen leaving that way.
    Before it, vanishing at the edge does not count: a foot dipped from the coping is not someone in the pool.
    """

    def __init__(self, settings: MonitorSettings | None = None) -> None:
        self.settings = settings or MonitorSettings()
        self.state = ZoneState.CLEAR
        self._occupied_since: float | None = None
        self._last_in_zone: float | None = None
        self._tracks: dict[int, _Track] = {}
        self._sightings: dict[int | None, _Sighting] = {}

    def occupied_for(self, ts: float) -> float:
        return 0.0 if self._occupied_since is None else ts - self._occupied_since

    def update(self, ts: float, observations: list[Observation]) -> list[Event]:
        s = self.settings
        events: list[Event] = []
        inside = [o for o in observations if o.in_zone]

        for o in inside:
            if o.track_id is None:
                continue
            track = self._tracks.get(o.track_id)
            if track is None or ts - track.last_in_zone > s.gap_s:
                track = self._tracks[o.track_id] = _Track(first_in_zone=ts, last_in_zone=ts)
            track.last_in_zone = ts
            track.labels[o.label] += 1
            if not track.entered and ts - track.first_in_zone >= s.dwell_s:
                track.entered = True
                events.append(Event(EventKind.ENTERED, ts, track.label, o.track_id))

        for track_id, track in list(self._tracks.items()):
            if ts - track.last_in_zone > s.clear_s:
                if track.entered:
                    events.append(Event(EventKind.LEFT, ts, track.label, track_id))
                del self._tracks[track_id]

        self._update_sightings(ts, observations, inside)
        missing = self._missing(ts, edge_is_exit=self.state is not ZoneState.ALARM)

        if inside:
            if self._occupied_since is None:
                self._occupied_since = ts
            self._last_in_zone = ts
            if self.state is ZoneState.CLEAR:
                self.state = ZoneState.PENDING
        elif self._last_in_zone is not None:
            quiet = ts - self._last_in_zone
            if self.state is ZoneState.ALARM and quiet > s.clear_s and not missing:
                events.append(Event(EventKind.ALARM_OFF, ts))
                self._reset()
            elif self.state is ZoneState.PENDING and quiet > s.gap_s and not missing:
                self._reset()

        present = [o.label for o in inside] or [m.label for m in missing]
        if present and self.state is ZoneState.PENDING and self.occupied_for(ts) >= s.dwell_s:
            self.state = ZoneState.ALARM
            occupants = tuple(sorted(present))
            label = "person" if "person" in occupants else occupants[0]
            events.append(Event(EventKind.ALARM_ON, ts, label, occupants=occupants))

        return events

    def _update_sightings(
        self, ts: float, observations: list[Observation], inside: list[Observation]
    ) -> None:
        for o in observations:
            if not o.in_zone and not o.near_exit and o.track_id is not None:
                self._sightings.pop(o.track_id, None)

        # A track ID first seen in the water while another occupant is unaccounted for is taken as that
        # occupant re-identified after a splash, most recently lost first.
        seen = {o.track_id for o in inside}
        lost = sorted((k for k in self._sightings if k not in seen), key=lambda k: -self._sightings[k].ts)
        for _ in range(min(len(seen - self._sightings.keys()), len(lost))):
            del self._sightings[lost.pop(0)]

        for o in inside:
            self._sightings[o.track_id] = _Sighting(ts, o.label, o.near_exit)

    def _missing(self, ts: float, edge_is_exit: bool) -> list[_Sighting]:
        if self._occupied_since is None or self._last_in_zone is None:
            return []
        if self._last_in_zone - self._occupied_since < self.settings.hold_after_s:
            return []
        return [m for m in self._sightings.values() if m.ts < ts and not (edge_is_exit and m.near_exit)]

    def _reset(self) -> None:
        self.state = ZoneState.CLEAR
        self._occupied_since = None
        self._last_in_zone = None
        self._sightings.clear()
