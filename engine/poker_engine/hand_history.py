from dataclasses import dataclass, field
from typing import List
from .events import Event


@dataclass(slots=True)
class HandHistory:
    hand_id: int
    events: List[Event] = field(default_factory=list)

    def record(self, new_events: List[Event]) -> None:
        self.events.extend(new_events)

    def dump(self) -> None:
        print(f"\n=== HAND #{self.hand_id} ===")
        for e in self.events:
            print(e.type, e.payload)
