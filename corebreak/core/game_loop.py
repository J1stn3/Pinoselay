"""Fixed-timestep accumulator. Rendering rate does not change simulation speed."""

from __future__ import annotations

from corebreak.constants import MAX_CATCHUP_STEPS, MAX_FRAME_SECONDS, SIM_HZ


class FixedTimestep:
    def __init__(self, hz: int = SIM_HZ, max_steps: int = MAX_CATCHUP_STEPS) -> None:
        self.dt = 1.0 / hz
        self.max_steps = max_steps
        self.accumulator = 0.0

    def advance(self, frame_seconds: float) -> int:
        frame_seconds = max(0.0, min(frame_seconds, MAX_FRAME_SECONDS))
        self.accumulator += frame_seconds
        steps = 0
        while self.accumulator >= self.dt and steps < self.max_steps:
            self.accumulator -= self.dt
            steps += 1
        if steps >= self.max_steps and self.accumulator > self.dt:
            self.accumulator = 0.0
        return steps

    @property
    def alpha(self) -> float:
        if self.dt <= 0:
            return 1.0
        return max(0.0, min(1.0, self.accumulator / self.dt))
