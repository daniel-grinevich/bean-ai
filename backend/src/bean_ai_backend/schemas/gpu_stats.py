from pydantic import BaseModel


class GpuCard(BaseModel):
    index: int
    name: str
    celsius: float | None
    # 0 to 1.
    load: float | None
    fan: float | None
    memory_used_bytes: float | None
    memory_total_bytes: float | None
    watts: float | None
    watts_limit: float | None


class GpuStats(BaseModel):
    cards: list[GpuCard]
    # How fast the latest replies were written, per reply. None: none in the last few hours.
    tokens_per_second: float | None
